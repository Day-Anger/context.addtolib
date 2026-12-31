# resources/lib/services/gdrive.py
from __future__ import annotations
#
#     Copyright (C) 2026 Day-Anger
#     (adapted from dbxv2.py - thin Dropbox API v2 client)
#
#    This program is free software: you can redistribute it and/or modify
#    it under the terms of the GNU General Public License as published by
#    the Free Software Foundation, either version 3 of the License, or
#    (at your option) any later version.
#
#    This program is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU General Public License for more details.
#
#    You should have received a copy of the GNU General Public License
#    along with this program. If not, see <http://www.gnu.org/licenses/>.
#
########## Thin Google Drive API v3 client (stdlib only, no SDK):

### Import modules ...
import json
import secrets
import urllib.error
import urllib.parse
from typing import Any
from urllib.request import Request, urlopen

### Wire constants ...
GD_TIMEOUT = 30.0  # every call carries an explicit timeout: sync runs in
                   # Kodi worker threads that must never hang forever
GD_UPLOAD_LIMIT = 5 * 1024 * 1024  # multipart-upload cap of Drive API v3
GD_SCOPE = 'https://www.googleapis.com/auth/drive.file'
GD_DEVICE_URL = 'https://oauth2.googleapis.com/device/code'
GD_TOKEN_URL = 'https://oauth2.googleapis.com/token'
GD_REVOKE_URL = 'https://oauth2.googleapis.com/revoke'
GD_API = 'https://www.googleapis.com/drive/v3'
GD_UPLOAD = 'https://www.googleapis.com/upload/drive/v3'
GD_VERIFY_URL = 'https://www.google.com/device'
GD_FOLDER_MIME = 'application/vnd.google-apps.folder'
GD_GRANT_DEVICE = 'urn:ietf:params:oauth:grant-type:device_code'


class GdError(Exception):
    """Typed wire error. retryable=True: timeouts, 429, 5xx, OAuth
    authorization_pending/slow_down (safe to back off and repeat).
    Everything else (400/401/404, local guards) fails fast."""

    def __init__(self, status: int, tag: str, summary: str,
                 retry_after: float = 0.0, retryable: bool = False) -> None:
        super().__init__(summary)
        self.status = status
        self.tag = tag
        self.summary = summary
        self.retry_after = retry_after
        self.retryable = retryable


class GdNotFound(GdError):
    """Missing remote file/folder (404). exists() maps it to False."""

    def __init__(self, detail: str = '') -> None:
        super().__init__(404, 'not_found', 'not found: %s' % detail)


class GdAuthError(GdError):
    """Bad/expired/revoked credentials or a denied OAuth grant. Never
    retried: refresh happens once in the caller (GDriveConnect), then
    this surfaces to re-auth UI."""

    def __init__(self, summary: str = 'bad or revoked token') -> None:
        super().__init__(401, 'auth', summary)


class GdTooLarge(GdError):
    """Local guard: payload over the multipart-upload cap (never sent)."""

    def __init__(self, path: str, size: int, limit: int = GD_UPLOAD_LIMIT) -> None:
        super().__init__(0, 'too_large', 'upload too large: %s (%d > %d)' % (path, size, limit))
        self.path = path
        self.size = size
        self.limit = limit


# A response body is read to memory, so it is bounded: a broken or hostile
# remote must not be able to make a 512 MB box allocate what it announces
# (registry N-263).  The sync moves KB-sized documents; the cap is far above.
MAX_BODY_BYTES = 64 * 1024 * 1024


def _read_body(resp) -> bytes:
    """Read a response body, bounded by `MAX_BODY_BYTES`."""
    announced = 0
    headers = getattr(resp, 'headers', None)
    if headers is not None:
        try:
            announced = int(headers.get('content-length') or 0)
        except (TypeError, ValueError):
            announced = 0
    if announced > MAX_BODY_BYTES:
        raise GdError(0, 'body_too_large',
                      'the response announces %d bytes (limit %d)'
                      % (announced, MAX_BODY_BYTES))
    try:
        data = resp.read(MAX_BODY_BYTES + 1)
    except TypeError:
        # a response without read(amt) - the cap then cannot be enforced
        data = resp.read()
    if len(data) > MAX_BODY_BYTES:
        raise GdError(0, 'body_too_large',
                      'the response is over the limit (%d bytes)' % MAX_BODY_BYTES)
    return data


class GdClient:
    """Stateless Google Drive API v3 over stdlib. No shared connections
    (safe across Kodi worker threads), no state besides
    client_id/client_secret/timeout."""

    def __init__(self, client_id: str, client_secret: str, timeout: float = GD_TIMEOUT) -> None:
        self.client_id = client_id
        self.client_secret = client_secret
        self.timeout = timeout

    @staticmethod
    def _auth_headers(token: str) -> dict[str, str]:
        return {'Authorization': 'Bearer ' + token}

    @staticmethod
    def _error(status: int, headers: dict[str, str], body: bytes) -> GdError:
        try:
            data = json.loads(body.decode('utf-8')) if body.strip() else {}
        except ValueError:
            data = {}
        err = data.get('error') if isinstance(data, dict) else None
        if isinstance(err, dict):
            message = err.get('message') or 'http %d' % status
            code = err.get('code', status)
        else:
            message = 'http %d' % status
            code = status
        if code == 401:
            return GdAuthError(message)
        if code == 404:
            return GdNotFound(message)
        try:
            retry_after = float(headers.get('retry-after', 0) or 0)
        except (TypeError, ValueError):
            retry_after = 0.0
        if code == 429 or code >= 500:
            return GdError(code, 'transient', message, retry_after, retryable=True)
        return GdError(code, 'endpoint', message)

    @staticmethod
    def _token_error(body: bytes, status: int = 400,
                     headers: dict[str, str] | None = None) -> GdError:
        """OAuth endpoint errors, preserving HTTP retryability."""
        try:
            data = json.loads(body.decode('utf-8')) if body.strip() else {}
        except ValueError:
            data = {}
        err = data.get('error') if isinstance(data, dict) else ''
        desc = data.get('error_description') if isinstance(data, dict) else ''
        summary = desc or err or 'token endpoint error'
        if err in ('authorization_pending', 'slow_down'):
            # device-flow polling states: keep polling (slow_down wants a
            # longer interval - Google suggests +5s)
            retry_after = 5.0 if err == 'slow_down' else 0.0
            return GdError(status, 'pending', summary, retry_after, retryable=True)
        try:
            retry_after = float((headers or {}).get('retry-after', 0) or 0)
        except (TypeError, ValueError):
            retry_after = 0.0
        if status == 429 or status >= 500:
            return GdError(status, 'transient', summary, retry_after, retryable=True)
        if status in (401, 403) or err in ('access_denied', 'invalid_grant'):
            return GdAuthError(summary)
        return GdError(status, 'oauth', summary)

    def _request(self, method: str, url: str, data: bytes | None = None,
                 headers: dict[str, str] | None = None) -> tuple[int, dict[str, str], bytes]:
        req = Request(url, data=data, headers=headers or {}, method=method)
        try:
            with urlopen(req, timeout=self.timeout) as resp:
                return resp.status, {k.lower(): v for k, v in resp.getheaders()}, _read_body(resp)
        except urllib.error.HTTPError as err:
            raise self._error(err.code, {k.lower(): v for k, v in err.headers.items()}, _read_body(err))
        except OSError as err:
            raise GdError(0, 'network', 'network error: %s' % err, retryable=True)

    def _post_form(self, url: str, fields: dict[str, str]) -> tuple[int, bytes]:
        data = urllib.parse.urlencode(fields).encode('ascii')
        req = Request(url, data=data,
                      headers={'Content-Type': 'application/x-www-form-urlencoded'}, method='POST')
        try:
            with urlopen(req, timeout=self.timeout) as resp:
                return resp.status, _read_body(resp)
        except urllib.error.HTTPError as err:
            headers = {k.lower(): v for k, v in err.headers.items()}
            raise self._token_error(_read_body(err), err.code, headers)
        except OSError as err:
            raise GdError(0, 'network', 'network error: %s' % err, retryable=True)

    @staticmethod
    def _json(status: int, body: bytes) -> Any:
        if not body.strip():
            return None
        try:
            return json.loads(body.decode('utf-8'))
        except ValueError:
            raise GdError(status, 'bad_response', 'unparseable response')

    def _get(self, token: str, path: str, params: dict[str, str]) -> Any:
        url = GD_API + path
        if params:
            url += '?' + urllib.parse.urlencode(params)
        status, _, body = self._request('GET', url, headers=self._auth_headers(token))
        return self._json(status, body)

    def _post_json(self, token: str, path: str, body: dict) -> Any:
        headers = self._auth_headers(token)
        headers['Content-Type'] = 'application/json'
        status, _, rbody = self._request('POST', GD_API + path, json.dumps(body).encode('utf-8'), headers)
        return self._json(status, rbody)

    def _patch(self, token: str, path: str, body: dict, params: dict[str, str] | None = None) -> Any:
        headers = self._auth_headers(token)
        headers['Content-Type'] = 'application/json'
        url = GD_API + path
        if params:
            url += '?' + urllib.parse.urlencode(params)
        status, _, rbody = self._request('PATCH', url, json.dumps(body).encode('utf-8'), headers)
        return self._json(status, rbody)

    def _delete(self, token: str, path: str) -> None:
        self._request('DELETE', GD_API + path, headers=self._auth_headers(token))

    def _post_bytes(self, token: str, url: str, data: bytes, headers: dict[str, str]) -> Any:
        headers = dict(headers)
        headers.update(self._auth_headers(token))
        status, _, rbody = self._request('POST', url, data, headers)
        return self._json(status, rbody)

    ### OAuth device flow ...

    def start_device(self) -> dict:
        """Device-flow kickoff: returns the dict with device_code,
        user_code, verification_url, expires_in, interval."""
        _, body = self._post_form(GD_DEVICE_URL, {'client_id': self.client_id, 'scope': GD_SCOPE})
        try:
            data = json.loads(body.decode('utf-8')) if body.strip() else {}
        except ValueError:
            data = {}
        if not isinstance(data, dict) or not data.get('device_code'):
            raise GdError(0, 'bad_device_response', 'device code missing')
        return data

    def poll_token(self, device_code: str) -> dict:
        """One device-flow poll. authorization_pending/slow_down surface
        as retryable GdError - the caller keeps polling until the user
        approves (or the device code expires)."""
        _, body = self._post_form(GD_TOKEN_URL, {
            'client_id': self.client_id,
            'client_secret': self.client_secret,
            'device_code': device_code,
            'grant_type': GD_GRANT_DEVICE,
        })
        return self._token_set(body)

    def refresh(self, refresh_token: str) -> dict:
        """Trade a refresh token for a fresh token set."""
        _, body = self._post_form(GD_TOKEN_URL, {
            'client_id': self.client_id,
            'client_secret': self.client_secret,
            'refresh_token': refresh_token,
            'grant_type': 'refresh_token',
        })
        return self._token_set(body)

    def revoke(self, token: str) -> None:
        self._post_form(GD_REVOKE_URL, {'token': token})

    @staticmethod
    def _token_set(body: bytes) -> dict:
        try:
            data = json.loads(body.decode('utf-8')) if body.strip() else {}
        except ValueError:
            data = {}
        if not isinstance(data, dict) or not data.get('access_token'):
            raise GdError(0, 'bad_token_response', 'token response lacks access_token')
        return data

    ### Drive API v3 ...

    def about(self, token: str) -> dict:
        result = self._get(token, '/about', {'fields': 'user(displayName,emailAddress)'})
        if not isinstance(result, dict):
            raise GdError(0, 'bad_about_response', 'about info missing')
        return result

    def get_metadata(self, token: str, file_id: str) -> dict:
        result = self._get(token, '/files/' + urllib.parse.quote(file_id, safe=''),
                           {'fields': 'id,name,mimeType,size,parents'})
        if not isinstance(result, dict):
            raise GdError(0, 'bad_metadata_response', 'metadata missing')
        return result

    def find_by_name(self, token: str, parent_id: str, name: str, folder_only: bool = False) -> list:
        """Children of a folder matching a name. Drive allows duplicate
        names, so this returns a list; folder_only narrows to folders
        (disambiguates a folder from a same-named file)."""
        q = "'%s' in parents and name='%s' and trashed=false" % (parent_id, name.replace("'", "\\'"))
        if folder_only:
            q += " and mimeType='%s'" % GD_FOLDER_MIME
        result = self._get(token, '/files', {'q': q, 'fields': 'files(id,name,mimeType,size)', 'pageSize': '1000'})
        if not isinstance(result, dict):
            raise GdError(0, 'bad_list_response', 'find_by_name is not an object')
        return result.get('files', [])

    def mkdir(self, token: str, parent_id: str, name: str) -> dict:
        body = {'name': name, 'mimeType': GD_FOLDER_MIME, 'parents': [parent_id]}
        result = self._post_json(token, '/files', body)
        if not isinstance(result, dict) or not result.get('id'):
            raise GdError(0, 'bad_mkdir_response', 'folder metadata missing')
        return result

    def upload(self, token: str, parent_id: str, name: str, data: bytes) -> dict:
        """Multipart upload (metadata + media in one call). Over the
        multipart cap: loud GdTooLarge instead of a doomed request
        (resumable sessions are out of scope - our payloads are KBs)."""
        if len(data) > GD_UPLOAD_LIMIT:
            raise GdTooLarge(name, len(data))
        boundary = ('----GdBoundary' + secrets.token_hex(8)).encode('ascii')
        meta = json.dumps({'name': name, 'parents': [parent_id]}).encode('utf-8')
        body = (b'--' + boundary + b'\r\n'
                b'Content-Type: application/json; charset=UTF-8\r\n\r\n' + meta + b'\r\n'
                b'--' + boundary + b'\r\n'
                b'Content-Type: application/octet-stream\r\n\r\n' + data + b'\r\n'
                b'--' + boundary + b'--\r\n')
        headers = {'Content-Type': 'multipart/related; boundary=' + boundary.decode('ascii')}
        result = self._post_bytes(token, GD_UPLOAD + '/files?uploadType=multipart', body, headers)
        if not isinstance(result, dict) or not result.get('id'):
            raise GdError(0, 'bad_upload_response', 'upload metadata missing')
        return result

    def update_content(self, token: str, file_id: str, data: bytes) -> dict:
        """Replace an existing Drive file's media without creating a duplicate."""
        if len(data) > GD_UPLOAD_LIMIT:
            raise GdTooLarge(file_id, len(data))
        headers = self._auth_headers(token)
        headers['Content-Type'] = 'application/octet-stream'
        url = (GD_UPLOAD + '/files/' + urllib.parse.quote(file_id, safe='')
               + '?uploadType=media')
        status, _, body = self._request('PATCH', url, data, headers)
        result = self._json(status, body)
        if not isinstance(result, dict) or not result.get('id'):
            raise GdError(0, 'bad_update_response', 'update metadata missing')
        return result

    def download(self, token: str, file_id: str) -> tuple[dict, bytes]:
        """Download: metadata via a separate get_metadata call, the file
        in the body (alt=media)."""
        _, _, body = self._request('GET', GD_API + '/files/' + urllib.parse.quote(file_id, safe='') + '?alt=media',
                                   headers=self._auth_headers(token))
        meta = self.get_metadata(token, file_id)
        return meta, body

    def remove(self, token: str, file_id: str) -> None:
        self._delete(token, '/files/' + urllib.parse.quote(file_id, safe=''))

    def update(self, token: str, file_id: str, name: str | None = None,
               add_parents: str | None = None, remove_parents: str | None = None) -> dict:
        """PATCH: rename (name) and/or move (addParents/removeParents,
        comma-separated ids)."""
        body: dict = {}
        if name is not None:
            body['name'] = name
        params: dict[str, str] = {}
        if add_parents:
            params['addParents'] = add_parents
        if remove_parents:
            params['removeParents'] = remove_parents
        result = self._patch(token, '/files/' + urllib.parse.quote(file_id, safe=''), body, params)
        if not isinstance(result, dict) or not result.get('id'):
            raise GdError(0, 'bad_update_response', 'update metadata missing')
        return result

    def copy(self, token: str, file_id: str, parent_id: str, name: str) -> dict:
        body = {'name': name, 'parents': [parent_id]}
        result = self._post_json(token, '/files/' + urllib.parse.quote(file_id, safe='') + '/copy', body)
        if not isinstance(result, dict) or not result.get('id'):
            raise GdError(0, 'bad_copy_response', 'copy metadata missing')
        return result

    def list_folder(self, token: str, folder_id: str) -> tuple[list, list]:
        """Children of a folder: (dirs, files) as metadata dicts,
        paginated via nextPageToken."""
        dirs: list = []
        fls: list = []
        page_token: str | None = None
        while True:
            params = {
                'q': "'%s' in parents and trashed=false" % folder_id,
                'fields': 'nextPageToken,files(id,name,mimeType,size,modifiedTime)',
                'pageSize': '1000',
            }
            if page_token:
                params['pageToken'] = page_token
            result = self._get(token, '/files', params)
            if not isinstance(result, dict):
                raise GdError(0, 'bad_list_response', 'list_folder is not an object')
            for entry in result.get('files', []):
                if not isinstance(entry, dict):
                    continue
                if entry.get('mimeType') == GD_FOLDER_MIME:
                    dirs.append(entry)
                else:
                    fls.append(entry)
            page_token = result.get('nextPageToken')
            if not page_token:
                break
        return dirs, fls