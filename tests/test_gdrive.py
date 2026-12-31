# tests/test_gdrive.py
"""Unit tests for resources/lib/services/gdrive.py (thin Google Drive v3
client) and resources/lib/services/gdriveapi.py (GDriveConnect).

The wire is faked at gdrive.urlopen (a plain module-level import, patched
per test) - no network, no Kodi needed. Run with: python tests/run_all.py
"""

from __future__ import annotations

import io
import json
import urllib.parse
from email.message import Message
from unittest import mock
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.gdrive as gdrive
from resources.lib.constants import FRead, TAG_PAR_GDCLIENTID


class _FakeResponse:
    """Minimal urlopen success shape: status + headers + body + context."""

    def __init__(self, body=b'', headers=None, status=200):
        self._body = body
        self._headers = dict(headers or {})
        self.status = status

    def read(self, amt=None):
        return self._body

    def getheaders(self):
        return list(self._headers.items())

    def getheader(self, name, default=None):
        for key, value in self._headers.items():
            if key.lower() == name.lower():
                return value
        return default

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class _Urlopen:
    """Scripted urlopen replacement: records requests, plays responses."""

    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    def __call__(self, req, *args, **kwargs):
        self.calls.append((req, args, kwargs))
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _http_error(code, body=b'', headers=None, url='https://www.googleapis.com/drive/v3/x'):
    hdrs = Message()
    for key, value in (headers or {}).items():
        hdrs.add_header(key, value)
    return HTTPError(url, code, 'reason', hdrs, io.BytesIO(body))


def _req_headers(req):
    try:
        items = req.header_items()
    except AttributeError:
        items = req.headers.items()
    return {str(key).lower(): value for key, value in items}


def _run_client(script):
    fake = _Urlopen(script)
    patcher = mock.patch.object(gdrive, 'urlopen', fake)
    patcher.start()
    return fake, patcher


class BatchGdDeviceCase(helpers.AddonTestCase):
    """OAuth device flow: start_device / poll_token / refresh / revoke."""

    def _client(self):
        return gdrive.GdClient('test-client-id', 'test-client-secret')

    def test_start_device_posts_form_and_parses(self):
        body = json.dumps({
            'device_code': 'dev-1', 'user_code': 'ABC-123',
            'verification_url': 'https://www.google.com/device',
            'expires_in': 1800, 'interval': 5,
        }).encode('utf-8')
        fake, patcher = _run_client([_FakeResponse(body)])
        try:
            result = self._client().start_device()
        finally:
            patcher.stop()
        self.assertEqual(result['device_code'], 'dev-1')
        self.assertEqual(result['user_code'], 'ABC-123')
        (req, args, kwargs), = fake.calls
        self.assertTrue(req.full_url.startswith(gdrive.GD_DEVICE_URL))
        self.assertEqual(req.get_method(), 'POST')
        self.assertEqual(_req_headers(req).get('content-type'), 'application/x-www-form-urlencoded')
        fields = dict(parse_qsl(req.data.decode('ascii')))
        self.assertEqual(fields['client_id'], 'test-client-id')
        self.assertEqual(fields['scope'], gdrive.GD_SCOPE)

    def test_start_device_rejects_missing_code(self):
        fake, patcher = _run_client([_FakeResponse(b'{"user_code": "ABC-123"}')])
        try:
            client = self._client()
            with self.assertRaises(gdrive.GdError):
                client.start_device()
        finally:
            patcher.stop()

    def test_poll_token_posts_device_grant(self):
        token_body = json.dumps({
            'access_token': 'new-access', 'expires_in': 3600,
            'refresh_token': 'new-refresh', 'token_type': 'bearer',
        }).encode('utf-8')
        fake, patcher = _run_client([_FakeResponse(token_body)])
        try:
            result = self._client().poll_token('dev-1')
        finally:
            patcher.stop()
        self.assertEqual(result['access_token'], 'new-access')
        self.assertEqual(result['refresh_token'], 'new-refresh')
        (req, args, kwargs), = fake.calls
        self.assertTrue(req.full_url.startswith(gdrive.GD_TOKEN_URL))
        self.assertEqual(req.get_method(), 'POST')
        fields = dict(parse_qsl(req.data.decode('ascii')))
        self.assertEqual(fields['client_id'], 'test-client-id')
        self.assertEqual(fields['client_secret'], 'test-client-secret')
        self.assertEqual(fields['device_code'], 'dev-1')
        self.assertEqual(fields['grant_type'], gdrive.GD_GRANT_DEVICE)

    def test_poll_token_pending_is_retryable(self):
        body = b'{"error": "authorization_pending", "error_description": "still waiting"}'
        fake, patcher = _run_client([_http_error(400, body, url=gdrive.GD_TOKEN_URL)])
        try:
            client = self._client()
            with self.assertRaises(gdrive.GdError) as ctx:
                client.poll_token('dev-1')
        finally:
            patcher.stop()
        self.assertTrue(ctx.exception.retryable)

    def test_poll_token_slow_down_retry_after(self):
        body = b'{"error": "slow_down", "error_description": "poll too fast"}'
        fake, patcher = _run_client([_http_error(400, body, url=gdrive.GD_TOKEN_URL)])
        try:
            client = self._client()
            with self.assertRaises(gdrive.GdError) as ctx:
                client.poll_token('dev-1')
        finally:
            patcher.stop()
        self.assertTrue(ctx.exception.retryable)
        self.assertEqual(ctx.exception.retry_after, 5.0)

    def test_poll_token_denied_is_auth_error(self):
        body = b'{"error": "access_denied", "error_description": "user said no"}'
        fake, patcher = _run_client([_http_error(400, body, url=gdrive.GD_TOKEN_URL)])
        try:
            client = self._client()
            with self.assertRaises(gdrive.GdAuthError):
                client.poll_token('dev-1')
        finally:
            patcher.stop()

    def test_refresh_posts_grant_and_parses(self):
        token_body = json.dumps({'access_token': 'fresh-access', 'expires_in': 3600}).encode('utf-8')
        fake, patcher = _run_client([_FakeResponse(token_body)])
        try:
            result = self._client().refresh('old-refresh')
        finally:
            patcher.stop()
        self.assertEqual(result['access_token'], 'fresh-access')
        (req, args, kwargs), = fake.calls
        self.assertTrue(req.full_url.startswith(gdrive.GD_TOKEN_URL))
        fields = dict(parse_qsl(req.data.decode('ascii')))
        self.assertEqual(fields['grant_type'], 'refresh_token')
        self.assertEqual(fields['refresh_token'], 'old-refresh')
        self.assertEqual(fields['client_id'], 'test-client-id')
        self.assertEqual(fields['client_secret'], 'test-client-secret')

    def test_revoke_posts_token(self):
        fake, patcher = _run_client([_FakeResponse(b'')])
        try:
            self.assertIsNone(self._client().revoke('tok'))
        finally:
            patcher.stop()
        (req, args, kwargs), = fake.calls
        self.assertTrue(req.full_url.startswith(gdrive.GD_REVOKE_URL))
        self.assertEqual(req.get_method(), 'POST')
        fields = dict(parse_qsl(req.data.decode('ascii')))
        self.assertEqual(fields['token'], 'tok')


class BatchGdApiCase(helpers.AddonTestCase):
    """Drive API v3 wire: about / find_by_name / mkdir / upload / download /
    remove / update / copy / list_folder + error mapping."""

    def _client(self):
        return gdrive.GdClient('test-client-id', 'test-client-secret')

    def test_about(self):
        fake, patcher = _run_client([_FakeResponse(b'{"user": {"displayName": "T"}}')])
        try:
            result = self._client().about('tok')
        finally:
            patcher.stop()
        self.assertEqual(result['user']['displayName'], 'T')
        (req, args, kwargs), = fake.calls
        self.assertTrue(req.full_url.startswith(gdrive.GD_API + '/about'))
        self.assertEqual(_req_headers(req).get('authorization'), 'Bearer tok')

    def test_find_by_name_query(self):
        body = json.dumps({
            'files': [{'id': 'f1', 'name': 'LIB', 'mimeType': 'application/vnd.google-apps.folder'}],
        }).encode('utf-8')
        fake, patcher = _run_client([_FakeResponse(body)])
        try:
            result = self._client().find_by_name('tok', 'root', 'LIB', folder_only=True)
        finally:
            patcher.stop()
        self.assertEqual(result[0]['id'], 'f1')
        (req, args, kwargs), = fake.calls
        self.assertTrue(req.full_url.startswith(gdrive.GD_API + '/files?'))
        q = dict(parse_qsl(urllib.parse.urlsplit(req.full_url).query))['q']
        self.assertIn("'root' in parents", q)
        self.assertIn("name='LIB'", q)
        self.assertIn("mimeType='application/vnd.google-apps.folder'", q)

    def test_mkdir_posts_folder(self):
        body = json.dumps({
            'id': 'f2', 'name': 'Movies', 'mimeType': 'application/vnd.google-apps.folder',
        }).encode('utf-8')
        fake, patcher = _run_client([_FakeResponse(body)])
        try:
            result = self._client().mkdir('tok', 'f1', 'Movies')
        finally:
            patcher.stop()
        self.assertEqual(result['id'], 'f2')
        (req, args, kwargs), = fake.calls
        self.assertTrue(req.full_url.startswith(gdrive.GD_API + '/files'))
        self.assertEqual(req.get_method(), 'POST')
        self.assertEqual(json.loads(req.data.decode('utf-8')),
                         {'name': 'Movies', 'mimeType': 'application/vnd.google-apps.folder', 'parents': ['f1']})

    def test_upload_multipart(self):
        meta = json.dumps({'id': 'f3', 'name': 'a.strm'}).encode('utf-8')
        fake, patcher = _run_client([_FakeResponse(meta)])
        try:
            result = self._client().upload('tok', 'f1', 'a.strm', b'file-bytes')
        finally:
            patcher.stop()
        self.assertEqual(result['id'], 'f3')
        (req, args, kwargs), = fake.calls
        self.assertTrue(req.full_url.startswith(gdrive.GD_UPLOAD + '/files?uploadType=multipart'))
        self.assertEqual(req.get_method(), 'POST')
        headers = _req_headers(req)
        self.assertEqual(headers.get('authorization'), 'Bearer tok')
        self.assertTrue(headers.get('content-type', '').startswith('multipart/related; boundary='))
        self.assertIn(b'{"name": "a.strm", "parents": ["f1"]}', req.data)
        self.assertIn(b'file-bytes', req.data)
        self.assertTrue(req.data.endswith(b'--\r\n'))

    def test_upload_too_large_never_sent(self):
        client = self._client()
        fake, patcher = _run_client([])
        try:
            with mock.patch.object(gdrive, 'GD_UPLOAD_LIMIT', 8):
                with self.assertRaises(gdrive.GdTooLarge):
                    client.upload('tok', 'f1', 'big.bin', b'x' * 10)
        finally:
            patcher.stop()
        self.assertEqual(fake.calls, [])

    def test_download_media_and_metadata(self):
        fake, patcher = _run_client([
            _FakeResponse(b'file-bytes'),
            _FakeResponse(b'{"id": "f3", "name": "a.strm", "mimeType": "application/octet-stream"}'),
        ])
        try:
            got_meta, body = self._client().download('tok', 'f3')
        finally:
            patcher.stop()
        self.assertEqual(body, b'file-bytes')
        self.assertEqual(got_meta['name'], 'a.strm')
        (req1, _, _), (req2, _, _) = fake.calls
        self.assertIn('?alt=media', req1.full_url)
        self.assertIn('/files/f3', req1.full_url)
        self.assertIn('/files/f3', req2.full_url)

    def test_remove(self):
        fake, patcher = _run_client([_FakeResponse(b'')])
        try:
            self.assertIsNone(self._client().remove('tok', 'f3'))
        finally:
            patcher.stop()
        (req, args, kwargs), = fake.calls
        self.assertEqual(req.get_method(), 'DELETE')
        self.assertIn('/files/f3', req.full_url)

    def test_update_rename_and_move(self):
        body = json.dumps({'id': 'f3', 'name': 'new.strm'}).encode('utf-8')
        fake, patcher = _run_client([_FakeResponse(body)])
        try:
            result = self._client().update('tok', 'f3', name='new.strm', add_parents='f9', remove_parents='f1')
        finally:
            patcher.stop()
        self.assertEqual(result['name'], 'new.strm')
        (req, args, kwargs), = fake.calls
        self.assertEqual(req.get_method(), 'PATCH')
        self.assertEqual(json.loads(req.data.decode('utf-8')), {'name': 'new.strm'})
        query = dict(parse_qsl(urllib.parse.urlsplit(req.full_url).query))
        self.assertEqual(query['addParents'], 'f9')
        self.assertEqual(query['removeParents'], 'f1')

    def test_copy(self):
        body = json.dumps({'id': 'f4', 'name': 'copy.strm'}).encode('utf-8')
        fake, patcher = _run_client([_FakeResponse(body)])
        try:
            result = self._client().copy('tok', 'f3', 'f1', 'copy.strm')
        finally:
            patcher.stop()
        self.assertEqual(result['id'], 'f4')
        (req, args, kwargs), = fake.calls
        self.assertIn('/files/f3/copy', req.full_url)
        self.assertEqual(json.loads(req.data.decode('utf-8')),
                         {'name': 'copy.strm', 'parents': ['f1']})

    def test_list_folder_paginates(self):
        page1 = json.dumps({
            'files': [
                {'id': 'd1', 'name': 'Movies', 'mimeType': 'application/vnd.google-apps.folder'},
                {'id': 'f1', 'name': 'a.strm', 'mimeType': 'application/octet-stream'},
            ],
            'nextPageToken': 'tok-1',
        }).encode('utf-8')
        page2 = json.dumps({
            'files': [{'id': 'f2', 'name': 'b.strm', 'mimeType': 'application/octet-stream'}],
        }).encode('utf-8')
        fake, patcher = _run_client([_FakeResponse(page1), _FakeResponse(page2)])
        try:
            dirs, fls = self._client().list_folder('tok', 'f0')
        finally:
            patcher.stop()
        self.assertEqual([d['name'] for d in dirs], ['Movies'])
        self.assertEqual([f['name'] for f in fls], ['a.strm', 'b.strm'])
        self.assertEqual(len(fake.calls), 2)
        (req2, _, _), = [fake.calls[1]]
        query = dict(parse_qsl(urllib.parse.urlsplit(req2.full_url).query))
        self.assertEqual(query['pageToken'], 'tok-1')

    def test_http_401_is_auth_error(self):
        fake, patcher = _run_client([_http_error(401, b'{"error": {"code": 401, "message": "expired"}}')])
        try:
            client = self._client()
            with self.assertRaises(gdrive.GdAuthError):
                client.about('tok')
        finally:
            patcher.stop()

    def test_http_404_is_not_found(self):
        fake, patcher = _run_client([_http_error(404, b'{"error": {"code": 404, "message": "nope"}}')])
        try:
            client = self._client()
            with self.assertRaises(gdrive.GdNotFound):
                client.about('tok')
        finally:
            patcher.stop()

    def test_http_429_retryable_with_retry_after(self):
        fake, patcher = _run_client([_http_error(429, b'{}', {'Retry-After': '7'})])
        try:
            client = self._client()
            with self.assertRaises(gdrive.GdError) as ctx:
                client.about('tok')
        finally:
            patcher.stop()
        self.assertTrue(ctx.exception.retryable)
        self.assertEqual(ctx.exception.retry_after, 7.0)

    def test_http_500_retryable(self):
        fake, patcher = _run_client([_http_error(500, b'')])
        try:
            client = self._client()
            with self.assertRaises(gdrive.GdError) as ctx:
                client.about('tok')
        finally:
            patcher.stop()
        self.assertTrue(ctx.exception.retryable)

    def test_network_error_retryable(self):
        fake, patcher = _run_client([URLError('conn reset')])
        try:
            client = self._client()
            with self.assertRaises(gdrive.GdError) as ctx:
                client.about('tok')
        finally:
            patcher.stop()
        self.assertTrue(ctx.exception.retryable)


class _FakeGd:
    """Hand-rolled GdClient double: explicit wire contract. Paths double
    as ids ('id:' + path) so the ID-based connect layer is exercised."""

    def __init__(self):
        self.calls = []
        self.account_ok = True
        self.tree = {}  # path -> {'kind': 'dir'} | {'kind': 'file', 'data': bytes}
        self.refresh_result = {'access_token': 'access-1', 'expires_in': 3600}
        self.device_result = {
            'device_code': 'dev-1', 'user_code': 'ABC-123',
            'verification_url': 'https://www.google.com/device',
            'expires_in': 1800, 'interval': 5,
        }
        self.poll_result = {'access_token': 'access-1', 'expires_in': 3600, 'refresh_token': 'refresh-1'}
        self.poll_errors = []

    def _record(self, name, *args):
        self.calls.append((name,) + args)

    @staticmethod
    def _id(path):
        return 'id:' + path

    @staticmethod
    def _path(file_id):
        return file_id[3:] if file_id.startswith('id:') else file_id

    @staticmethod
    def _parent_of(parent_id):
        parent = _FakeGd._path(parent_id)
        return '' if parent == 'root' else parent

    def about(self, token):
        self._record('about', token)
        if not self.account_ok:
            raise gdrive.GdAuthError('revoked')
        return {'user': {'displayName': 'Test', 'emailAddress': 't@example.com'}}

    def revoke(self, token):
        self._record('revoke', token)

    def get_metadata(self, token, file_id):
        self._record('get_metadata', token, file_id)
        path = self._path(file_id)
        if path not in self.tree:
            raise gdrive.GdNotFound(file_id)
        return {'id': file_id, 'name': path.split('/')[-1], 'parents': ['root']}

    def find_by_name(self, token, parent_id, name, folder_only=False):
        self._record('find_by_name', token, parent_id, name, folder_only)
        parent = self._parent_of(parent_id)
        prefix = parent + '/' if parent else ''
        out = []
        for path, entry in self.tree.items():
            if not path.startswith(prefix):
                continue
            rest = path[len(prefix):]
            if '/' in rest or rest != name:
                continue
            if folder_only and entry['kind'] != 'dir':
                continue
            out.append({'id': self._id(path), 'name': name,
                        'mimeType': 'application/vnd.google-apps.folder' if entry['kind'] == 'dir' else 'application/octet-stream'})
        return out

    def mkdir(self, token, parent_id, name):
        self._record('mkdir', token, parent_id, name)
        parent = self._parent_of(parent_id)
        path = (parent + '/' if parent else '') + name
        self.tree[path] = {'kind': 'dir'}
        return {'id': self._id(path), 'name': name}

    def upload(self, token, parent_id, name, data):
        self._record('upload', token, parent_id, name, data)
        parent = self._parent_of(parent_id)
        path = (parent + '/' if parent else '') + name
        self.tree[path] = {'kind': 'file', 'data': data}
        return {'id': self._id(path), 'name': name}

    def download(self, token, file_id):
        self._record('download', token, file_id)
        path = self._path(file_id)
        entry = self.tree.get(path)
        if entry is None or entry['kind'] != 'file':
            raise gdrive.GdNotFound(file_id)
        return ({'id': file_id, 'name': path.split('/')[-1]}, entry['data'])

    def remove(self, token, file_id):
        self._record('remove', token, file_id)
        self.tree.pop(self._path(file_id), None)

    def update(self, token, file_id, name=None, add_parents=None, remove_parents=None):
        self._record('update', token, file_id, name, add_parents, remove_parents)
        path = self._path(file_id)
        entry = self.tree.get(path)
        if entry is None:
            raise gdrive.GdNotFound(file_id)
        if name is not None:
            head = path.rsplit('/', 1)[0] if '/' in path else ''
            new_path = (head + '/' if head else '') + name
            self.tree[new_path] = self.tree.pop(path)
        return {'id': file_id, 'name': name or path.split('/')[-1]}

    def copy(self, token, file_id, parent_id, name):
        self._record('copy', token, file_id, parent_id, name)
        path = self._path(file_id)
        entry = self.tree.get(path)
        if entry is None:
            raise gdrive.GdNotFound(file_id)
        parent = self._parent_of(parent_id)
        new_path = (parent + '/' if parent else '') + name
        self.tree[new_path] = dict(entry)
        return {'id': self._id(new_path), 'name': name}

    def list_folder(self, token, folder_id):
        self._record('list_folder', token, folder_id)
        parent = self._parent_of(folder_id)
        prefix = parent + '/' if parent else ''
        dirs, fls = [], []
        for path, entry in self.tree.items():
            if not path.startswith(prefix):
                continue
            rest = path[len(prefix):]
            if '/' in rest:
                continue
            meta = {'id': self._id(path), 'name': rest,
                    'mimeType': 'application/vnd.google-apps.folder' if entry['kind'] == 'dir' else 'application/octet-stream'}
            (dirs if entry['kind'] == 'dir' else fls).append(meta)
        return dirs, fls

    def start_device(self):
        self._record('start_device')
        return dict(self.device_result)

    def poll_token(self, device_code):
        self._record('poll_token', device_code)
        if self.poll_errors:
            raise self.poll_errors.pop(0)
        return dict(self.poll_result)

    def refresh(self, refresh_token):
        self._record('refresh', refresh_token)
        if refresh_token != 'refresh-1':
            raise gdrive.GdAuthError('revoked')
        return dict(self.refresh_result)


class BatchGdConnectCase(helpers.AddonTestCase):
    """GDriveConnect: token lifecycle, authorize_gdrive, path resolution,
    retry semantics (mirrors BatchDbxConnectCase)."""

    def _connect(self, stored=None):
        import resources.lib.services.gdriveapi as gdriveapi
        import resources.lib.repositories.dos as DOS

        store = {}
        if stored is not None:
            store['token'] = stored

        def fake_dos_file(f_name, f_path, f_content='', f_type=None, f_rew=True, full_path=''):
            if f_type == FRead:
                return store.get('token', -1)
            store['token'] = f_content
            return len(f_content)

        file_patcher = mock.patch.object(DOS, 'file', side_effect=fake_dos_file)
        file_patcher.start()
        self.addCleanup(file_patcher.stop)
        obj = gdriveapi.GDriveConnect(0, 2, mock.Mock())
        obj._v2 = _FakeGd()
        return obj, store

    def _connect_with_client(self, stored=None):
        """A connection with the user's own OAuth client (BYOK) - the only
        way Google Drive can be authorized, nothing is compiled in."""
        self.set_setting('GDCLIENTID', 'test-client-id')
        self.set_setting('GDCLIENTSECRET', 'test-client-secret')
        return self._connect(stored)

    def _seed_lib(self, obj):
        obj._v2.tree['LIB'] = {'kind': 'dir'}

    def test_token_roundtrip(self):
        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'client_id': TAG_PAR_GDCLIENTID}))
        self.assertTrue(obj.is_a_token())
        self.assertTrue(obj.Connect())

    def test_wrong_client_id_treated_as_absent(self):
        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'client_id': 'other-app'}))
        self.assertFalse(obj.is_a_token())

    def test_garbage_token_treated_as_absent(self):
        obj, store = self._connect('v1-opaque-token')
        self.assertFalse(obj.is_a_token())
        self.assertFalse(obj.Connect())

    def test_call_refreshes_expired_access_once(self):
        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'client_id': TAG_PAR_GDCLIENTID}))
        obj._access = 'stale-access'
        obj._access_expires_at = 0.0  # long expired
        self.assertFalse(obj.exists('LIB/whatever'))  # not found, but refreshed first
        refreshes = [c for c in obj._v2.calls if c[0] == 'refresh']
        self.assertEqual(len(refreshes), 1)
        self.assertEqual(refreshes[0][1], 'refresh-1')

    def test_call_without_credentials_fails_fast(self):
        obj, store = self._connect()
        with self.assertRaises(gdrive.GdAuthError):
            obj.exists('LIB/x')

    def test_exists_maps_not_found(self):
        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'client_id': TAG_PAR_GDCLIENTID}))
        self._seed_lib(obj)
        obj._v2.tree['LIB/a'] = {'kind': 'file', 'data': b'data'}
        self.assertTrue(obj.exists('LIB/a'))
        self.assertFalse(obj.exists('LIB/missing'))

    def test_send_file_uploads_local_content(self):
        import resources.lib.repositories.dos as DOS
        from resources.lib.constants import TAG_PAR_GDACCESSTOKEN_FILE

        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'client_id': TAG_PAR_GDCLIENTID}))
        real_token = store['token']

        def fake_dos_file(f_name, f_path, f_content='', f_type=None, f_rew=True, full_path=''):
            if f_type == FRead:
                if f_name == TAG_PAR_GDACCESSTOKEN_FILE:
                    return real_token
                return 'link-bytes-plain'
            return len(f_content)

        with mock.patch.object(DOS, 'file', side_effect=fake_dos_file):
            obj.send_file('/local/a.strm', 'LIB/a.strm')
        # str from DOS meets bytes on the wire (utf-8 boundary)
        self.assertEqual(obj._v2.tree['LIB/a.strm']['data'], b'link-bytes-plain')

    def test_get_file_writes_decoded_body(self):
        import resources.lib.repositories.dos as DOS

        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'client_id': TAG_PAR_GDCLIENTID}))
        self._seed_lib(obj)
        obj._v2.tree['LIB/a.strm'] = {'kind': 'file', 'data': 'plain-text-body'.encode('utf-8')}
        written = {}

        def fake_file2(full_path, f_content='', f_type='w', f_rew=True):
            written[full_path] = f_content
            return len(f_content)

        with mock.patch.object(DOS, 'file2', side_effect=fake_file2):
            with mock.patch.object(DOS, 'mkdirs'):
                result = obj.get_file('LIB/a.strm', '/local/b.strm')
        self.assertEqual(result['name'], 'a.strm')
        self.assertEqual(written['/local/b.strm'], 'plain-text-body')

    def test_authorize_success_stores_and_confirms(self):
        import resources.lib.services.gdriveapi as gdriveapi
        inbox = []
        obj, store = self._connect_with_client()
        with mock.patch.object(gdriveapi, 'wait'):
            self.assertTrue(obj.authorize_gdrive(lambda *a: inbox.append(a) or True))
        self.assertEqual(inbox[0][:2], (0, 'https://www.google.com/device'))
        self.assertEqual(inbox[0][2], 'ABC-123')
        self.assertEqual(inbox[-1], (1,))
        self.assertTrue(obj.is_a_token())

    def test_authorize_dropbox_alias(self):
        import resources.lib.services.gdriveapi as gdriveapi
        obj, store = self._connect_with_client()
        with mock.patch.object(gdriveapi, 'wait'):
            self.assertTrue(obj.authorize_dropbox(lambda *a: True))
        self.assertTrue(obj.is_a_token())

    def test_authorize_cancel_returns_false(self):
        import resources.lib.services.gdriveapi as gdriveapi
        obj, store = self._connect_with_client()
        with mock.patch.object(gdriveapi, 'wait'):
            self.assertFalse(obj.authorize_gdrive(lambda *a: None))
        self.assertFalse(obj.is_a_token())
        polls = [c for c in obj._v2.calls if c[0] == 'poll_token']
        self.assertEqual(polls, [])

    def test_authorize_pending_then_success(self):
        import resources.lib.services.gdriveapi as gdriveapi
        obj, store = self._connect_with_client()
        obj._v2.poll_errors = [gdrive.GdError(0, 'pending', 'still waiting', retryable=True)]
        inbox = []
        with mock.patch.object(gdriveapi, 'wait'):
            self.assertTrue(obj.authorize_gdrive(lambda *a: inbox.append(a) or True))
        self.assertTrue(obj.is_a_token())

    def test_authorize_denied_fails(self):
        import resources.lib.services.gdriveapi as gdriveapi
        obj, store = self._connect_with_client()
        obj._v2.poll_errors = [gdrive.GdAuthError('access_denied')]
        inbox = []
        with mock.patch.object(gdriveapi, 'wait'):
            self.assertFalse(obj.authorize_gdrive(lambda *a: inbox.append(a) or True))
        self.assertEqual(inbox[-1], (2,))
        self.assertFalse(obj.is_a_token())

    def test_authorize_no_refresh_token_fails(self):
        import resources.lib.services.gdriveapi as gdriveapi
        obj, store = self._connect_with_client()
        obj._v2.poll_result = {'access_token': 'access-1', 'expires_in': 3600}
        inbox = []
        with mock.patch.object(gdriveapi, 'wait'):
            self.assertFalse(obj.authorize_gdrive(lambda *a: inbox.append(a) or True))
        self.assertEqual(inbox[-1], (2,))
        self.assertFalse(obj.is_a_token())

    def test_authorize_without_a_client_does_not_start_the_flow(self):
        # nothing is compiled into the add-on, so without the user's own
        # OAuth client the device flow cannot even be asked for
        import resources.lib.services.gdriveapi as gdriveapi
        obj, store = self._connect()
        inbox = []
        with mock.patch.object(gdriveapi, 'wait'):
            self.assertFalse(obj.authorize_gdrive(lambda *a: inbox.append(a) or True))
        self.assertEqual(inbox, [], 'the user was shown a dialog for no client')
        self.assertEqual(obj._v2.calls, [], 'the provider was asked with no client')
        self.assertFalse(obj.is_a_token())

    def test_create_dir_makes_implicit_root(self):
        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'client_id': TAG_PAR_GDCLIENTID}))
        obj.create_dir('SYNC_TMP/Movies')
        self.assertIn('SYNC_TMP', obj._v2.tree)
        self.assertIn('SYNC_TMP/Movies', obj._v2.tree)

    def test_listdir_returns_paths(self):
        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'client_id': TAG_PAR_GDCLIENTID}))
        self._seed_lib(obj)
        obj._v2.tree['LIB/Movies'] = {'kind': 'dir'}
        obj._v2.tree['LIB/a.strm'] = {'kind': 'file', 'data': b'x'}
        dirs, fls = obj.listdir('LIB')
        self.assertEqual(dirs, ['LIB/Movies'])
        self.assertEqual(fls, ['LIB/a.strm'])

    def test_walk_files_recursive(self):
        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'client_id': TAG_PAR_GDCLIENTID}))
        self._seed_lib(obj)
        obj._v2.tree['LIB/Movies'] = {'kind': 'dir'}
        obj._v2.tree['LIB/Movies/ep1.strm'] = {'kind': 'file', 'data': b'x'}
        obj._v2.tree['LIB/a.strm'] = {'kind': 'file', 'data': b'x'}
        files = obj.walk_files('LIB')
        self.assertEqual(files, ['LIB/Movies/ep1.strm', 'LIB/a.strm'])

    def test_rename_moves_and_renames(self):
        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'client_id': TAG_PAR_GDCLIENTID}))
        self._seed_lib(obj)
        obj._v2.tree['LIB/old.strm'] = {'kind': 'file', 'data': b'x'}
        obj.rename('LIB/old.strm', 'LIB/new.strm')
        self.assertNotIn('LIB/old.strm', obj._v2.tree)
        self.assertIn('LIB/new.strm', obj._v2.tree)
        updates = [c for c in obj._v2.calls if c[0] == 'update']
        self.assertEqual(updates[0][2], 'id:LIB/old.strm')
        self.assertEqual(updates[0][3], 'new.strm')
        self.assertEqual(updates[0][4], 'id:LIB')
        self.assertEqual(updates[0][5], 'root')

    def test_delete_skips_missing(self):
        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'client_id': TAG_PAR_GDCLIENTID}))
        self._seed_lib(obj)
        obj.delete('LIB/nope')
        removes = [c for c in obj._v2.calls if c[0] == 'remove']
        self.assertEqual(removes, [])

    def test_auth_error_no_backoff_retry(self):
        import resources.lib.services.gdriveapi as gdriveapi

        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'client_id': TAG_PAR_GDCLIENTID}))
        self._seed_lib(obj)
        obj._v2.tree['LIB/x'] = {'kind': 'file', 'data': b'd'}
        calls = []

        def denied(token, file_id):
            calls.append(1)
            raise gdrive.GdAuthError('revoked')

        obj._v2.remove = denied
        with mock.patch.object(gdriveapi, 'wait') as waiter:
            with self.assertRaises(gdrive.GdAuthError):
                obj.delete('LIB/x')
        waiter.assert_not_called()
        obj.raise_report.assert_called_once()
        # exactly the single transparent refresh-retry inside _call, no backoff loop
        self.assertEqual(len(calls), 2)

    def test_transient_error_retried_then_reported(self):
        import resources.lib.services.gdriveapi as gdriveapi

        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'client_id': TAG_PAR_GDCLIENTID}))
        self._seed_lib(obj)
        obj._v2.tree['LIB/x'] = {'kind': 'file', 'data': b'd'}
        attempts = []

        def flaky(token, file_id):
            attempts.append(1)
            raise gdrive.GdError(500, 'transient', 'boom', retryable=True)

        obj._v2.remove = flaky
        with mock.patch.object(gdriveapi, 'wait') as waiter:
            with self.assertRaises(gdrive.GdError):
                obj.delete('LIB/x')
        self.assertEqual(len(attempts), 3)  # initial + limit_count(2) retries
        waiter.assert_called()
        obj.raise_report.assert_called_once()

    def test_refresh_response_keeps_stored_refresh_token(self):
        # refresh answers carry no refresh_token (it stays valid) -
        # clobbering it bricked every later refresh (sync died past first expiry)
        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'client_id': TAG_PAR_GDCLIENTID}))
        obj._refresh_access()
        self.assertEqual(obj._refresh, 'refresh-1')
        self.assertEqual(obj._access, 'access-1')