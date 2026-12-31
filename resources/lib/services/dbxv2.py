# resources/lib/services/dbxv2.py
from __future__ import annotations
#
#     Copyright (C) 2026 Day-Anger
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
########## Thin Dropbox API v2 client (stdlib only, no SDK, no urllib3):

### Import modules ...
import base64
import hashlib
import http.client
import json
import secrets
import urllib.error
import urllib.parse
from typing import Any
from urllib.request import Request, urlopen

### Wire constants ...
DBX_TIMEOUT = 30.0  # every call carries an explicit timeout: sync runs in
                    # Kodi worker threads that must never hang forever
DBX_UPLOAD_LIMIT = 150 * 1024 * 1024  # simple-upload cap of API v2
DBX_AUTH_URL = 'https://www.dropbox.com/oauth2/authorize'
DBX_TOKEN_URL = 'https://api.dropboxapi.com/oauth2/token'
DBX_API = 'https://api.dropboxapi.com'
DBX_CONTENT = 'https://content.dropboxapi.com'
DBX_SCOPES = 'files.metadata.read files.content.read files.content.write account_info.read'


class DbxError(Exception):
    """Typed wire error. retryable=True: timeouts, 429, 5xx (safe to back off
    and repeat). Everything else (400/401/409, local guards) fails fast."""

    def __init__(self, status: int, tag: str, summary: str,
                 retry_after: float = 0.0, retryable: bool = False) -> None:
        super().__init__(summary)
        self.status = status
        self.tag = tag
        self.summary = summary
        self.retry_after = retry_after
        self.retryable = retryable


class DbxNotFound(DbxError):
    """Missing remote path (404 or path/not_found). exists() maps it to False."""

    def __init__(self, detail: str = '') -> None:
        super().__init__(404, 'path/not_found', 'not found: %s' % detail)


class DbxAuthError(DbxError):
    """Bad/expired/revoked credentials. Never retried: refresh happens once
    in the caller (DropboxConnect), then this surfaces to re-auth UI."""

    def __init__(self, summary: str = 'bad or revoked token') -> None:
        super().__init__(401, 'auth', summary)


class DbxTooLarge(DbxError):
    """Local guard: payload over the simple-upload cap (never sent)."""

    def __init__(self, path: str, size: int, limit: int = DBX_UPLOAD_LIMIT) -> None:
        super().__init__(0, 'too_large', 'upload too large: %s (%d > %d)' % (path, size, limit))
        self.path = path
        self.size = size
        self.limit = limit


# A response body is read to memory, so it is bounded: a broken or hostile
# remote must not be able to make a 512 MB box allocate what it announces
# (registry N-263).  Every payload this client moves is a few KB - a pack is
# tens of KB - so the cap is far above anything the sync sends or expects.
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
        raise DbxError(0, 'body_too_large',
                       'the response announces %d bytes (limit %d)'
                       % (announced, MAX_BODY_BYTES))
    try:
        data = resp.read(MAX_BODY_BYTES + 1)
    except TypeError:
        # a response without read(amt) - the cap then cannot be enforced
        data = resp.read()
    if len(data) > MAX_BODY_BYTES:
        raise DbxError(0, 'body_too_large',
                       'the response is over the limit (%d bytes)' % MAX_BODY_BYTES)
    return data


class DbxClient:
    """Stateless Dropbox API v2 over stdlib. No shared connections (safe
    across Kodi worker threads), no state besides app_key/timeout."""

    def __init__(self, app_key: str, timeout: float = DBX_TIMEOUT) -> None:
        self.app_key = app_key
        self.timeout = timeout

    @staticmethod
    def _pkce_challenge(verifier: str) -> str:
        digest = hashlib.sha256(verifier.encode('ascii')).digest()
        return base64.urlsafe_b64encode(digest).rstrip(b'=').decode('ascii')

    @staticmethod
    def _pkce_pair() -> tuple[str, str]:
        verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b'=').decode('ascii')
        return verifier, DbxClient._pkce_challenge(verifier)

    def start_pkce(self) -> tuple[str, str]:
        """Authorize URL (user opens it anywhere) + verifier (kept in memory
        for finish_pkce). PKCE: no client secret exists or is needed."""
        verifier, challenge = self._pkce_pair()
        query = urllib.parse.urlencode({
            'client_id': self.app_key,
            'response_type': 'code',
            'token_access_type': 'offline',
            'code_challenge': challenge,
            'code_challenge_method': 'S256',
            'scope': DBX_SCOPES,
        })
        return '%s?%s' % (DBX_AUTH_URL, query), verifier

    def _auth_headers(self, token: str) -> dict[str, str]:
        return {'Authorization': 'Bearer ' + token}

    @staticmethod
    def _error(status: int, headers: dict[str, str], body: bytes) -> DbxError:
        try:
            data = json.loads(body.decode('utf-8')) if body.strip() else {}
        except ValueError:
            data = {}
        summary = data.get('error_summary') if isinstance(data, dict) else None
        if not isinstance(summary, str) or not summary:
            summary = 'http %d' % status
        if status == 401:
            return DbxAuthError(summary)
        if status == 404 or (status == 409 and b'not_found' in body):
            return DbxNotFound(summary)
        try:
            retry_after = float(headers.get('retry-after', 0) or 0)
        except (TypeError, ValueError):
            retry_after = 0.0
        if status == 429 or status >= 500:
            return DbxError(status, 'transient', summary, retry_after, retryable=True)
        return DbxError(status, 'endpoint', summary)

    def _post(self, url: str, data: bytes, headers: dict[str, str]) -> tuple[int, dict[str, str], bytes]:
        req = Request(url, data=data, headers=headers, method='POST')
        try:
            with urlopen(req, timeout=self.timeout) as resp:
                return resp.status, {k.lower(): v for k, v in resp.getheaders()}, _read_body(resp)
        except urllib.error.HTTPError as err:
            raise self._error(err.code, {k.lower(): v for k, v in err.headers.items()}, _read_body(err))
        except OSError as err:
            raise DbxError(0, 'network', 'network error: %s' % err, retryable=True)
        except http.client.HTTPException as err:
            # A truncated body is not an OSError: the server announced a length
            # and closed before it was read (IncompleteRead).  The retry engine
            # retries only DbxError, so a transient read costs the whole run
            # instead of one more attempt unless it is wrapped here.
            raise DbxError(0, 'network', 'network error: %s' % err, retryable=True)

    def rpc(self, token: str, route: str, arg: Any = None) -> Any:
        # Void routes go out as POST with a JSON null body (NOT empty:
        # api.dropboxapi.com answers 500 to a zero-length JSON body) -
        # urlopen would downgrade data=None to GET.
        body = json.dumps(arg).encode('utf-8') if arg is not None else b'null'
        headers = self._auth_headers(token)
        headers['Content-Type'] = 'application/json'
        status, _, rbody = self._post(DBX_API + route, body, headers)
        if not rbody.strip():
            return None
        try:
            return json.loads(rbody.decode('utf-8'))
        except ValueError:
            raise DbxError(status, 'bad_response', 'unparseable response')

    @staticmethod
    def _token_set(body: bytes) -> dict:
        try:
            data = json.loads(body.decode('utf-8')) if body.strip() else {}
        except ValueError:
            data = {}
        if not isinstance(data, dict) or not data.get('access_token'):
            raise DbxError(0, 'bad_token_response', 'token response lacks access_token')
        return data

    def _token_post(self, fields: dict[str, str]) -> dict:
        data = urllib.parse.urlencode(fields).encode('ascii')
        _, _, body = self._post(DBX_TOKEN_URL, data, {'Content-Type': 'application/x-www-form-urlencoded'})
        return self._token_set(body)

    def finish_pkce(self, verifier: str, code: str) -> dict:
        """Exchange a user-pasted code for the token set (access_token
        + refresh_token on first exchange). Raises DbxError on any denial."""
        return self._token_post({
            'code': code,
            'grant_type': 'authorization_code',
            'client_id': self.app_key,
            'code_verifier': verifier,
        })

    def refresh(self, refresh_token: str) -> dict:
        """Trade a refresh token for a fresh token set."""
        return self._token_post({
            'grant_type': 'refresh_token',
            'refresh_token': refresh_token,
            'client_id': self.app_key,
        })

    @staticmethod
    def norm(path: str) -> str:
        """Wire shape for remote paths: leading '/', no doubles. Output
        paths come back stripped (our join-built shape has none)."""
        path = (path or '').replace('\\', '/')
        while '//' in path:
            path = path.replace('//', '/')
        if path and not path.startswith('/'):
            path = '/' + path
        return path

    @staticmethod
    def _clean(entry_path: str) -> str:
        return entry_path.lstrip('/')

    @staticmethod
    def _collect_entries(result: Any, dirs: list, fls: list) -> None:
        for entry in result.get('entries', []):
            if not isinstance(entry, dict):
                continue
            entry_path = entry.get('path_display') or entry.get('name') or ''
            if entry.get('.tag') == 'folder':
                dirs.append(DbxClient._clean(entry_path))
            elif entry.get('.tag') == 'file':
                fls.append(DbxClient._clean(entry_path))
            # unknown tags ignored (forward-compat with new entry kinds)

    def list_folder(self, token: str, path: str, recursive: bool = False) -> tuple[list, list]:
        dirs: list = []
        fls: list = []
        result = self.rpc(token, '/2/files/list_folder', {'path': self.norm(path), 'recursive': recursive})
        while True:
            if not isinstance(result, dict):
                raise DbxError(0, 'bad_list_response', 'list_folder is not an object')
            self._collect_entries(result, dirs, fls)
            if not result.get('has_more'):
                break
            cursor = result.get('cursor')
            if not cursor:
                raise DbxError(0, 'bad_list_response', 'has_more without cursor')
            result = self.rpc(token, '/2/files/list_folder/continue', {'cursor': cursor})
        return dirs, fls

    def list_folder_entries(self, token: str, path: str) -> list:
        """Raw file entries (dicts) of a recursive walk: path/size/mtime
        for merge change detection. list_folder() keeps returning plain
        paths - its shape is pinned by existing callers and tests."""
        entries: list = []
        result = self.rpc(token, '/2/files/list_folder', {'path': self.norm(path), 'recursive': True})
        while True:
            if not isinstance(result, dict):
                raise DbxError(0, 'bad_list_response', 'list_folder is not an object')
            for entry in result.get('entries', []):
                if isinstance(entry, dict) and entry.get('.tag') == 'file':
                    entries.append(entry)
            if not result.get('has_more'):
                break
            cursor = result.get('cursor')
            if not cursor:
                raise DbxError(0, 'bad_list_response', 'has_more without cursor')
            result = self.rpc(token, '/2/files/list_folder/continue', {'cursor': cursor})
        return entries

    def _content_headers(self, token: str, api_arg: dict) -> dict[str, str]:
        headers = self._auth_headers(token)
        headers['Dropbox-API-Arg'] = json.dumps(api_arg)
        return headers

    def upload(self, token: str, path: str, data: bytes, overwrite: bool = True) -> dict:
        """Simple upload (whole body at once). Over the v2 cap: loud
        DbxTooLarge instead of a doomed request (upload sessions are
        out of scope - our payloads are KBs)."""
        if len(data) > DBX_UPLOAD_LIMIT:
            raise DbxTooLarge(path, len(data))
        mode = {'.tag': 'overwrite' if overwrite else 'add'}
        headers = self._content_headers(token, {'path': self.norm(path), 'mode': mode})
        headers['Content-Type'] = 'application/octet-stream'
        _, _, body = self._post(DBX_CONTENT + '/2/files/upload', data, headers)
        try:
            meta = json.loads(body.decode('utf-8')) if body.strip() else {}
        except ValueError:
            meta = {}
        if not isinstance(meta, dict) or not meta.get('name'):
            raise DbxError(0, 'bad_upload_response', 'upload metadata missing')
        return meta

    def download(self, token: str, path: str) -> tuple[dict, bytes]:
        """Download: metadata arrives in the Dropbox-API-Result header,
        the file in the body."""
        headers = self._content_headers(token, {'path': self.norm(path)})
        _, resp_headers, body = self._post(DBX_CONTENT + '/2/files/download', b'', headers)
        raw_meta = resp_headers.get('dropbox-api-result', '')
        try:
            meta = json.loads(raw_meta) if raw_meta.strip() else {}
        except ValueError:
            meta = {}
        if not isinstance(meta, dict):
            raise DbxError(0, 'bad_download_response', 'download metadata missing')
        return meta, body

    def account_info(self, token: str) -> dict:
        result = self.rpc(token, '/2/users/get_current_account', None)
        if not isinstance(result, dict):
            raise DbxError(0, 'bad_account_response', 'account info missing')
        return result

    def revoke(self, token: str) -> None:
        self.rpc(token, '/2/auth/token/revoke', None)

    def get_metadata(self, token: str, path: str) -> dict:
        result = self.rpc(token, '/2/files/get_metadata', {'path': self.norm(path)})
        if not isinstance(result, dict):
            raise DbxError(0, 'bad_metadata_response', 'metadata missing')
        return result

    def mkdir(self, token: str, path: str) -> None:
        # strict like before: send_dir only ever targets fresh trees
        # (vdb_upload_full deletes first), so conflict = real problem
        self.rpc(token, '/2/files/create_folder_v2', {'path': self.norm(path), 'autorename': False})

    def remove(self, token: str, path: str) -> None:
        self.rpc(token, '/2/files/delete_v2', {'path': self.norm(path)})

    def copy(self, token: str, from_path: str, to_path: str) -> None:
        self.rpc(token, '/2/files/copy_v2', {'from_path': self.norm(from_path), 'to_path': self.norm(to_path)})

    def move(self, token: str, from_path: str, to_path: str) -> None:
        self.rpc(token, '/2/files/move_v2', {'from_path': self.norm(from_path), 'to_path': self.norm(to_path)})
