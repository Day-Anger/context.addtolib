# tests/test_dbxv2.py
"""Unit tests for resources/lib/services/dbxv2.py (thin Dropbox v2 client).

The wire is faked at dbxv2.urlopen (a plain module-level import, patched
per test) - no network, no Kodi needed. Run with: python tests/run_all.py
"""

from __future__ import annotations

import io
import http.client
import json
from email.message import Message
from unittest import mock
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.dbxv2 as dbxv2
from resources.lib.constants import FRead, TAG_PAR_DBXAPPKEY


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


def _http_error(code, body=b'', headers=None, url='https://api.dropboxapi.com/2/x'):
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
    patcher = mock.patch.object(dbxv2, 'urlopen', fake)
    patcher.start()
    return fake, patcher


class BatchDbxv2PkceCase(helpers.AddonTestCase):
    def test_challenge_matches_rfc7636_vector(self):
        # RFC 7636 Appendix B: verifier -> challenge must match exactly,
        # otherwise Dropbox rejects the authorize URL outright
        self.assertEqual(
            dbxv2.DbxClient._pkce_challenge('dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk'),
            'E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM',
        )

    def test_start_pkce_shapes_authorize_url(self):
        client = dbxv2.DbxClient('test-app-key')
        url, verifier = client.start_pkce()
        self.assertTrue(url.startswith(dbxv2.DBX_AUTH_URL + '?'))
        self.assertIn('client_id=test-app-key', url)
        self.assertIn('response_type=code', url)
        self.assertIn('token_access_type=offline', url)
        self.assertIn('code_challenge_method=S256', url)
        self.assertIn('code_challenge=', url)
        self.assertIn('scope=', url)
        # verifier is 43 url-safe chars (32 random bytes, no padding)
        self.assertEqual(len(verifier), 43)


class BatchDbxv2PostCase(helpers.AddonTestCase):
    def _client(self):
        return dbxv2.DbxClient('test-app-key')

    def test_rpc_post_shape_and_timeout(self):
        fake, patcher = _run_client([_FakeResponse(b'{"ok": true}')])
        try:
            result = self._client().rpc('tok', '/2/test/route', {'a': 1})
        finally:
            patcher.stop()
        self.assertEqual(result, {'ok': True})
        (req, args, kwargs), = fake.calls
        self.assertTrue(req.full_url.endswith('/2/test/route'))
        self.assertEqual(req.get_method(), 'POST')
        headers = _req_headers(req)
        self.assertEqual(headers.get('authorization'), 'Bearer tok')
        self.assertEqual(headers.get('content-type'), 'application/json')
        self.assertEqual(kwargs.get('timeout'), dbxv2.DBX_TIMEOUT)
        self.assertEqual(json.loads(req.data.decode('utf-8')), {'a': 1})

    def test_rpc_void_arg_posts_null_body(self):
        # NOTE (exception to no-test-edits): was posts_empty_body pinning
        # b'' - against api.dropboxapi.com that a
        # zero-length JSON body 500s get_current_account while b'null'
        # returns 200, so the contract itself was the bug.
        fake, patcher = _run_client([_FakeResponse(b'')])
        try:
            result = self._client().rpc('tok', '/2/users/get_current_account', None)
        finally:
            patcher.stop()
        self.assertIsNone(result)
        (req, args, kwargs), = fake.calls
        self.assertEqual(req.get_method(), 'POST')
        self.assertEqual(req.data, b'null')

    def test_rpc_garbage_body_raises(self):
        fake, patcher = _run_client([_FakeResponse(b'not-json{{{')])
        try:
            client = self._client()
            with self.assertRaises(dbxv2.DbxError):
                client.rpc('tok', '/2/x', None)
        finally:
            patcher.stop()

    def test_http_400_not_retryable(self):
        fake, patcher = _run_client([_http_error(400, b'{"error_summary": "bad arg"}')])
        try:
            client = self._client()
            with self.assertRaises(dbxv2.DbxError) as ctx:
                client.rpc('tok', '/2/x', None)
        finally:
            patcher.stop()
        self.assertFalse(ctx.exception.retryable)

    def test_http_401_is_auth_error(self):
        fake, patcher = _run_client([_http_error(401, b'{"error": "expired"}')])
        try:
            client = self._client()
            with self.assertRaises(dbxv2.DbxAuthError):
                client.rpc('tok', '/2/x', None)
        finally:
            patcher.stop()

    def test_http_404_is_not_found(self):
        fake, patcher = _run_client([_http_error(404, b'{}')])
        try:
            client = self._client()
            with self.assertRaises(dbxv2.DbxNotFound):
                client.rpc('tok', '/2/x', None)
        finally:
            patcher.stop()

    def test_http_409_not_found_tag(self):
        body = b'{"error_summary": "path/not_found/", "error": {".tag": "path"}}'
        fake, patcher = _run_client([_http_error(409, body)])
        try:
            client = self._client()
            with self.assertRaises(dbxv2.DbxNotFound):
                client.rpc('tok', '/2/x', None)
        finally:
            patcher.stop()

    def test_http_409_other_tag_raises(self):
        body = b'{"error_summary": "path/conflict/", "error": {".tag": "path"}}'
        fake, patcher = _run_client([_http_error(409, body)])
        try:
            client = self._client()
            with self.assertRaises(dbxv2.DbxError) as ctx:
                client.rpc('tok', '/2/x', None)
        finally:
            patcher.stop()
        self.assertFalse(ctx.exception.retryable)

    def test_http_429_retryable_with_retry_after(self):
        fake, patcher = _run_client([_http_error(429, b'{}', {'Retry-After': '7'})])
        try:
            client = self._client()
            with self.assertRaises(dbxv2.DbxError) as ctx:
                client.rpc('tok', '/2/x', None)
        finally:
            patcher.stop()
        self.assertTrue(ctx.exception.retryable)
        self.assertEqual(ctx.exception.retry_after, 7.0)

    def test_http_500_retryable(self):
        fake, patcher = _run_client([_http_error(500, b'')])
        try:
            client = self._client()
            with self.assertRaises(dbxv2.DbxError) as ctx:
                client.rpc('tok', '/2/x', None)
        finally:
            patcher.stop()
        self.assertTrue(ctx.exception.retryable)

    def test_network_error_retryable(self):
        fake, patcher = _run_client([URLError('conn reset')])
        try:
            client = self._client()
            with self.assertRaises(dbxv2.DbxError) as ctx:
                client.rpc('tok', '/2/x', None)
        finally:
            patcher.stop()
        self.assertTrue(ctx.exception.retryable)

    def test_truncated_body_is_a_retryable_network_error(self):
        # The server announced a length and closed before it was read.
        # IncompleteRead is an HTTPException, not an OSError, so it escaped _post
        # and killed the whole run instead of costing one more attempt
        #).
        fake, patcher = _run_client([http.client.IncompleteRead(b'partial', 9879)])
        try:
            client = self._client()
            with self.assertRaises(dbxv2.DbxError) as ctx:
                client.rpc('tok', '/2/x', None)
        finally:
            patcher.stop()
        self.assertTrue(ctx.exception.retryable)


class BatchDbxv2TokensCase(helpers.AddonTestCase):
    def _client(self):
        return dbxv2.DbxClient('test-app-key')

    def test_finish_pkce_posts_form_and_parses(self):
        token_body = json.dumps({
            'access_token': 'new-access', 'expires_in': 14400,
            'refresh_token': 'new-refresh', 'token_type': 'bearer',
        }).encode('utf-8')
        fake, patcher = _run_client([_FakeResponse(token_body)])
        try:
            result = self._client().finish_pkce('verifier-abc', 'code-xyz')
        finally:
            patcher.stop()
        self.assertEqual(result['access_token'], 'new-access')
        self.assertEqual(result['refresh_token'], 'new-refresh')
        (req, args, kwargs), = fake.calls
        self.assertTrue(req.full_url.endswith('/oauth2/token'))
        self.assertEqual(req.get_method(), 'POST')
        self.assertEqual(_req_headers(req).get('content-type'), 'application/x-www-form-urlencoded')
        fields = dict(parse_qsl(req.data.decode('ascii')))
        self.assertEqual(fields['code'], 'code-xyz')
        self.assertEqual(fields['code_verifier'], 'verifier-abc')
        self.assertEqual(fields['grant_type'], 'authorization_code')
        self.assertEqual(fields['client_id'], 'test-app-key')

    def test_finish_pkce_rejects_tokenless_response(self):
        fake, patcher = _run_client([_FakeResponse(b'{"token_type": "bearer"}')])
        try:
            client = self._client()
            with self.assertRaises(dbxv2.DbxError):
                client.finish_pkce('verifier-abc', 'code-xyz')
        finally:
            patcher.stop()

    def test_finish_pkce_rejects_garbage(self):
        fake, patcher = _run_client([_FakeResponse(b'<html>nope</html>')])
        try:
            client = self._client()
            with self.assertRaises(dbxv2.DbxError):
                client.finish_pkce('verifier-abc', 'code-xyz')
        finally:
            patcher.stop()

    def test_refresh_posts_grant_and_parses(self):
        token_body = json.dumps({'access_token': 'fresh-access', 'expires_in': 14400}).encode('utf-8')
        fake, patcher = _run_client([_FakeResponse(token_body)])
        try:
            result = self._client().refresh('old-refresh')
        finally:
            patcher.stop()
        self.assertEqual(result['access_token'], 'fresh-access')
        (req, args, kwargs), = fake.calls
        fields = dict(parse_qsl(req.data.decode('ascii')))
        self.assertEqual(fields['grant_type'], 'refresh_token')
        self.assertEqual(fields['refresh_token'], 'old-refresh')
        self.assertEqual(fields['client_id'], 'test-app-key')


class BatchDbxv2ListCase(helpers.AddonTestCase):
    def _client(self):
        return dbxv2.DbxClient('test-app-key')

    def test_norm_paths(self):
        self.assertEqual(dbxv2.DbxClient.norm('lib/file'), '/lib/file')
        self.assertEqual(dbxv2.DbxClient.norm('/lib/file'), '/lib/file')
        self.assertEqual(dbxv2.DbxClient.norm('lib//file'), '/lib/file')
        self.assertEqual(dbxv2.DbxClient.norm(''), '')

    def test_list_folder_splits_and_paginates(self):
        page1 = json.dumps({
            'entries': [
                {'.tag': 'folder', 'name': 'sub', 'path_display': '/lib/sub'},
                {'.tag': 'file', 'name': 'a.strm', 'path_display': '/lib/a.strm'},
            ],
            'cursor': 'cur-1', 'has_more': True,
        }).encode('utf-8')
        page2 = json.dumps({
            'entries': [{'.tag': 'file', 'name': 'b.strm', 'path_display': '/lib/b.strm'}],
            'cursor': 'cur-2', 'has_more': False,
        }).encode('utf-8')
        fake, patcher = _run_client([_FakeResponse(page1), _FakeResponse(page2)])
        try:
            dirs, fls = self._client().list_folder('tok', 'lib')
        finally:
            patcher.stop()
        self.assertEqual(dirs, ['lib/sub'])
        self.assertEqual(fls, ['lib/a.strm', 'lib/b.strm'])
        self.assertEqual(len(fake.calls), 2)
        (req2, _, _), = [fake.calls[1]]
        self.assertTrue(req2.full_url.endswith('/2/files/list_folder/continue'))
        self.assertEqual(json.loads(req2.data.decode('utf-8')), {'cursor': 'cur-1'})

    def test_list_folder_first_arg_normalized(self):
        page = json.dumps({'entries': [], 'cursor': 'c', 'has_more': False}).encode('utf-8')
        fake, patcher = _run_client([_FakeResponse(page)])
        try:
            self._client().list_folder('tok', 'lib')
        finally:
            patcher.stop()
        (req, _, _), = [fake.calls[0]]
        self.assertEqual(json.loads(req.data.decode('utf-8'))['path'], '/lib')

    def test_list_folder_cyrillic_names(self):
        page = json.dumps({
            'entries': [{'.tag': 'file', 'name': 'опасное.место.strm',
                         'path_display': '/lib/опасное.место.strm'}],
            'cursor': 'c', 'has_more': False,
        }).encode('utf-8')
        fake, patcher = _run_client([_FakeResponse(page)])
        try:
            dirs, fls = self._client().list_folder('tok', 'lib')
        finally:
            patcher.stop()
        self.assertEqual(fls, ['lib/опасное.место.strm'])

    def test_list_folder_missing_cursor_raises_loud(self):
        page = json.dumps({'entries': [], 'has_more': True}).encode('utf-8')
        fake, patcher = _run_client([_FakeResponse(page)])
        try:
            client = self._client()
            with self.assertRaises(dbxv2.DbxError):
                client.list_folder('tok', 'lib')
        finally:
            patcher.stop()


class BatchDbxv2TransferCase(helpers.AddonTestCase):
    def _client(self):
        return dbxv2.DbxClient('test-app-key')

    def test_upload_arg_header_and_overwrite(self):
        meta = json.dumps({'name': 'a.strm', 'path_lower': '/lib/a.strm'}).encode('utf-8')
        fake, patcher = _run_client([_FakeResponse(meta)])
        try:
            result = self._client().upload('tok', 'lib/a.strm', b'data-bytes')
        finally:
            patcher.stop()
        self.assertEqual(result['name'], 'a.strm')
        (req, args, kwargs), = fake.calls
        self.assertTrue(req.full_url.endswith('/2/files/upload'))
        self.assertEqual(req.get_method(), 'POST')
        self.assertEqual(req.data, b'data-bytes')
        headers = _req_headers(req)
        self.assertEqual(headers.get('authorization'), 'Bearer tok')
        self.assertEqual(headers.get('content-type'), 'application/octet-stream')
        self.assertEqual(
            json.loads(headers.get('dropbox-api-arg', '{}')),
            {'path': '/lib/a.strm', 'mode': {'.tag': 'overwrite'}},
        )

    def test_upload_too_large_never_sent(self):
        client = self._client()
        fake, patcher = _run_client([])
        try:
            with mock.patch.object(dbxv2, 'DBX_UPLOAD_LIMIT', 8):
                with self.assertRaises(dbxv2.DbxTooLarge):
                    client.upload('tok', 'lib/big.bin', b'x' * 10)
        finally:
            patcher.stop()
        self.assertEqual(fake.calls, [])

    def test_download_result_header_and_body(self):
        meta = {'name': 'a.strm', 'size': 9}
        fake, patcher = _run_client([_FakeResponse(b'file-bytes', {'Dropbox-API-Result': json.dumps(meta)})])
        try:
            got_meta, body = self._client().download('tok', 'lib/a.strm')
        finally:
            patcher.stop()
        self.assertEqual(got_meta, meta)
        self.assertEqual(body, b'file-bytes')
        (req, args, kwargs), = fake.calls
        self.assertTrue(req.full_url.endswith('/2/files/download'))
        self.assertEqual(req.get_method(), 'POST')
        self.assertEqual(req.data, b'')
        self.assertEqual(
            json.loads(_req_headers(req).get('dropbox-api-arg', '{}')),
            {'path': '/lib/a.strm'},
        )


class BatchDbxv2MiscCase(helpers.AddonTestCase):
    def _client(self):
        return dbxv2.DbxClient('test-app-key')

    def _one_call(self, script):
        fake, patcher = _run_client(script)
        return fake, patcher

    def test_account_info(self):
        fake, patcher = self._one_call([_FakeResponse(b'{"account_id": "dbid:1"}')])
        try:
            result = self._client().account_info('tok')
        finally:
            patcher.stop()
        self.assertEqual(result, {'account_id': 'dbid:1'})
        (req, _, _), = fake.calls
        self.assertTrue(req.full_url.endswith('/2/users/get_current_account'))

    def test_revoke(self):
        fake, patcher = self._one_call([_FakeResponse(b'')])
        try:
            self.assertIsNone(self._client().revoke('tok'))
        finally:
            patcher.stop()
        (req, _, _), = fake.calls
        self.assertTrue(req.full_url.endswith('/2/auth/token/revoke'))

    def test_mkdir(self):
        fake, patcher = self._one_call([_FakeResponse(b'{"metadata": {}}')])
        try:
            self.assertIsNone(self._client().mkdir('tok', 'lib/sub'))
        finally:
            patcher.stop()
        (req, _, _), = fake.calls
        self.assertTrue(req.full_url.endswith('/2/files/create_folder_v2'))
        self.assertEqual(json.loads(req.data.decode('utf-8'))['path'], '/lib/sub')

    def test_remove(self):
        fake, patcher = self._one_call([_FakeResponse(b'{"metadata": {}}')])
        try:
            self.assertIsNone(self._client().remove('tok', 'lib/old'))
        finally:
            patcher.stop()
        (req, _, _), = fake.calls
        self.assertTrue(req.full_url.endswith('/2/files/delete_v2'))

    def test_copy(self):
        fake, patcher = self._one_call([_FakeResponse(b'{"metadata": {}}')])
        try:
            self.assertIsNone(self._client().copy('tok', 'lib/a', 'lib/b'))
        finally:
            patcher.stop()
        (req, _, _), = fake.calls
        self.assertTrue(req.full_url.endswith('/2/files/copy_v2'))
        self.assertEqual(
            json.loads(req.data.decode('utf-8')),
            {'from_path': '/lib/a', 'to_path': '/lib/b'},
        )

    def test_move(self):
        fake, patcher = self._one_call([_FakeResponse(b'{"metadata": {}}')])
        try:
            self.assertIsNone(self._client().move('tok', 'lib/a', 'lib/b'))
        finally:
            patcher.stop()
        (req, _, _), = fake.calls
        self.assertTrue(req.full_url.endswith('/2/files/move_v2'))

    def test_get_metadata(self):
        body = json.dumps({'.tag': 'file', 'name': 'a.strm', 'path_lower': '/lib/a.strm'}).encode('utf-8')
        fake, patcher = self._one_call([_FakeResponse(body)])
        try:
            result = self._client().get_metadata('tok', 'lib/a.strm')
        finally:
            patcher.stop()
        self.assertEqual(result['name'], 'a.strm')
        (req, _, _), = fake.calls
        self.assertTrue(req.full_url.endswith('/2/files/get_metadata'))


class _FakeV2:
    """Hand-rolled DbxClient double: explicit wire contract."""

    def __init__(self):
        self.calls = []
        self.account_ok = True
        self.files = {}
        self.refresh_result = {'access_token': 'access-1', 'expires_in': 14400}

    def _record(self, name, *args):
        self.calls.append((name,) + args)

    def account_info(self, token):
        self._record('account_info', token)
        if not self.account_ok:
            raise dbxv2.DbxAuthError('revoked')
        return {'account_id': 'dbid:1'}

    def revoke(self, token):
        self._record('revoke', token)

    def get_metadata(self, token, path):
        self._record('get_metadata', token, path)
        if path not in self.files:
            raise dbxv2.DbxNotFound(path)
        return {'.tag': 'file', 'name': path.split('/')[-1]}

    def upload(self, token, path, data):
        self._record('upload', token, path, data)
        self.files[path] = data
        return {'name': path.split('/')[-1]}

    def download(self, token, path):
        self._record('download', token, path)
        if path not in self.files:
            raise dbxv2.DbxNotFound(path)
        return ({'name': path.split('/')[-1]}, self.files[path])

    def list_folder(self, token, path, recursive=False):
        self._record('list_folder', token, path)
        return [], []

    def mkdir(self, token, path):
        self._record('mkdir', token, path)

    def remove(self, token, path):
        self._record('remove', token, path)
        self.files.pop(path, None)

    def copy(self, token, from_path, to_path):
        self._record('copy', token, from_path, to_path)

    def move(self, token, from_path, to_path):
        self._record('move', token, from_path, to_path)

    def start_pkce(self):
        return 'https://www.dropbox.com/oauth2/authorize?test', 'verifier-1'

    def finish_pkce(self, verifier, code):
        self._record('finish_pkce', verifier, code)
        if code != 'good-code':
            raise dbxv2.DbxError(400, 'endpoint', 'bad code')
        return {'access_token': 'access-1', 'expires_in': 14400, 'refresh_token': 'refresh-1'}

    def refresh(self, refresh_token):
        self._record('refresh', refresh_token)
        if refresh_token != 'refresh-1':
            raise dbxv2.DbxAuthError('revoked')
        return dict(self.refresh_result)


class BatchDbxConnectCase(helpers.AddonTestCase):
    def _connect(self, stored=None):
        import resources.lib.services.dropboxapi as dropboxapi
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
        obj = dropboxapi.DropboxConnect(0, 2, mock.Mock())
        obj._v2 = _FakeV2()
        return obj, store

    def test_token_roundtrip(self):
        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'app_key': TAG_PAR_DBXAPPKEY}))
        self.assertTrue(obj.is_a_token())
        self.assertTrue(obj.Connect())

    def test_raw_v1_token_treated_as_absent(self):
        obj, store = self._connect('v1-opaque-token')
        self.assertFalse(obj.is_a_token())
        self.assertFalse(obj.Connect())

    def test_wrong_app_key_treated_as_absent(self):
        # a client set in the settings rejects a token of another client
        self.set_setting('DBXAPPKEY', 'my-app')
        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'app_key': 'other-app'}))
        self.assertFalse(obj.is_a_token())

    def test_a_token_with_no_key_in_settings_reads_its_own_client(self):
        # no key is set or compiled: the stored token names its client
        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'app_key': 'earlier-key'}))
        self.assertEqual(obj.app_key, 'earlier-key')
        self.assertTrue(obj.is_a_token())

    def test_call_refreshes_expired_access_once(self):
        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'app_key': TAG_PAR_DBXAPPKEY}))
        obj._access = 'stale-access'
        obj._access_expires_at = 0.0  # long expired
        self.assertFalse(obj.exists('/lib/whatever'))  # not found, but refreshed first
        refreshes = [c for c in obj._v2.calls if c[0] == 'refresh']
        self.assertEqual(len(refreshes), 1)
        self.assertEqual(refreshes[0][1], 'refresh-1')

    def test_call_without_credentials_fails_fast(self):
        obj, store = self._connect()
        with self.assertRaises(dbxv2.DbxAuthError):
            obj.exists('/lib/x')

    def test_exists_maps_not_found(self):
        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'app_key': TAG_PAR_DBXAPPKEY}))
        obj._v2.files['/lib/a'] = b'data'
        self.assertTrue(obj.exists('/lib/a'))
        self.assertFalse(obj.exists('/lib/missing'))

    def test_send_file_uploads_local_content(self):
        import resources.lib.repositories.dos as DOS
        from resources.lib.constants import TAG_PAR_DBXACCESSTOKEN_FILE

        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'app_key': TAG_PAR_DBXAPPKEY}))
        real_token = store['token']

        def fake_dos_file(f_name, f_path, f_content='', f_type=None, f_rew=True, full_path=''):
            if f_type == FRead:
                if f_name == TAG_PAR_DBXACCESSTOKEN_FILE:
                    return real_token
                return 'link-bytes-plain'
            return len(f_content)

        with mock.patch.object(DOS, 'file', side_effect=fake_dos_file):
            obj.send_file('/local/a.strm', '/lib/a.strm')
        # str from DOS meets bytes on the wire (utf-8 boundary)
        self.assertEqual(obj._v2.files['/lib/a.strm'], b'link-bytes-plain')

    def test_get_file_writes_decoded_body(self):
        import resources.lib.repositories.dos as DOS

        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'app_key': TAG_PAR_DBXAPPKEY}))
        obj._v2.files['/lib/a.strm'] = 'plain-text-body'.encode('utf-8')
        written = {}

        def fake_file2(full_path, f_content='', f_type='w', f_rew=True):
            written[full_path] = f_content
            return len(f_content)

        with mock.patch.object(DOS, 'file2', side_effect=fake_file2):
            with mock.patch.object(DOS, 'mkdirs'):
                result = obj.get_file('/lib/a.strm', '/local/b.strm')
        self.assertEqual(result, {'name': 'a.strm'})
        self.assertEqual(written['/local/b.strm'], 'plain-text-body')

    def test_authorize_success_stores_and_confirms(self):
        inbox = []
        self.set_setting('DBXAPPKEY', 'test-app-key')
        obj, store = self._connect()
        self.assertTrue(obj.authorize_dropbox(lambda *a: inbox.append(a) or 'good-code'))
        self.assertEqual(inbox[0][:2], (0, 'https://www.dropbox.com/oauth2/authorize?test'))
        self.assertEqual(inbox[-1], (1,))
        self.assertTrue(obj.is_a_token())

    def test_authorize_cancel_returns_false(self):
        self.set_setting('DBXAPPKEY', 'test-app-key')
        obj, store = self._connect()
        self.assertFalse(obj.authorize_dropbox(lambda *a: None))
        self.assertFalse(obj.is_a_token())

    def test_authorize_bad_code_reports_error(self):
        inbox = []
        self.set_setting('DBXAPPKEY', 'test-app-key')
        self.set_setting('DBXAPPKEY', 'test-app-key')
        obj, store = self._connect()
        self.assertFalse(obj.authorize_dropbox(lambda *a: inbox.append(a) or 'bad-code'))
        self.assertEqual(inbox[-1], (2,))
        self.assertFalse(obj.is_a_token())

    def test_authorize_retries_transient_first_verify(self):
        # Dropbox occasionally 500s the account_info right after issuing
        # tokens: one short retry must save the auth instead of failing it
        import resources.lib.services.dropboxapi as dropboxapi

        inbox = []
        self.set_setting('DBXAPPKEY', 'test-app-key')
        obj, store = self._connect()
        orig_info = obj._v2.account_info
        calls = []

        def flaky(token):
            calls.append(1)
            if len(calls) == 1:
                raise dbxv2.DbxError(500, 'transient', 'boom', retryable=True)
            return orig_info(token)

        obj._v2.account_info = flaky
        with mock.patch.object(dropboxapi, 'wait') as waiter:
            self.assertTrue(obj.authorize_dropbox(lambda *a: inbox.append(a) or 'good-code'))
        waiter.assert_called_once()
        self.assertEqual(len(calls), 2)
        self.assertEqual(inbox[-1], (1,))
        self.assertTrue(obj.is_a_token())

    def test_authorize_persists_grant_despite_failed_verify(self):
        # accepted grant outlives a failed check: error page shows, but the
        # tokens are stored (the check, not the grant, failed)
        import resources.lib.services.dropboxapi as dropboxapi

        inbox = []
        self.set_setting('DBXAPPKEY', 'test-app-key')
        obj, store = self._connect()

        def down(token):
            raise dbxv2.DbxError(500, 'transient', 'boom', retryable=True)

        obj._v2.account_info = down
        with mock.patch.object(dropboxapi, 'wait'):
            self.assertFalse(obj.authorize_dropbox(lambda *a: inbox.append(a) or 'good-code'))
        self.assertEqual(inbox[-1], (2,))
        self.assertTrue(obj.is_a_token())

    def test_create_dir_tolerates_existing_folder_conflict(self):
        # concurrent full uploads (service sync + watchsync threads sharing
        # a tick) mkdir the same tmp path: path/conflict/folder is the
        # desired end state (files are overwritten), anything else raises
        import resources.lib.services.dropboxapi as dropboxapi

        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'app_key': TAG_PAR_DBXAPPKEY}))

        def conflict(token, path):
            raise dbxv2.DbxError(409, 'endpoint', 'path/conflict/folder/')

        obj._v2.mkdir = conflict
        with mock.patch.object(dropboxapi, 'wait'):
            self.assertIsNone(obj.create_dir('/tmp/sub'))

        def fatal(token, path):
            raise dbxv2.DbxError(500, 'transient', 'boom', retryable=True)

        obj._v2.mkdir = fatal
        with mock.patch.object(dropboxapi, 'wait'):
            with self.assertRaises(dbxv2.DbxError):
                obj.create_dir('/tmp/sub')

    def test_send_files_list_creates_missing_parents(self):
        # incremental upload of new shows: remote parents must exist before
        # the files (Dropbox upload 409s into a missing dir) - deduped,
        # shallow first since mkdir creates one level only
        import resources.lib.repositories.dos as DOS
        import resources.lib.services.dropboxapi as dropboxapi

        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'app_key': TAG_PAR_DBXAPPKEY}))
        obj.prog_msgs = ['m0', 'm1', 'm2']  # progress_setmsgdecorator(2) needs it
        created = []
        uploaded = []

        def mkdir(token, path):
            created.append(path)

        def upload(token, path, data):
            uploaded.append(path)
            return {}

        obj._v2.mkdir = mkdir
        obj._v2.upload = upload
        files = ['/local/LIB/TV Shows/old/x.strm',
                 '/local/LIB/TV Shows/newshow/a.strm',
                 '/local/LIB/TV Shows/newshow/season2/e01.strm']
        with mock.patch.object(DOS, 'file2', return_value='link-bytes'):
            with mock.patch.object(dropboxapi, 'wait'):
                obj.send_files_list(files, '/local/LIB', '/LIB')
        self.assertEqual(created, ['/LIB/TV Shows/old',
                                   '/LIB/TV Shows/newshow',
                                   '/LIB/TV Shows/newshow/season2'])
        # uploads complete concurrently - order-insensitive by design
        # (NOTE: weakened from assertEqual with the r54 worker pool; the
        # multiset is still exact, only completion order is free)
        self.assertCountEqual(uploaded, ['/LIB/TV Shows/old/x.strm',
                                         '/LIB/TV Shows/newshow/a.strm',
                                         '/LIB/TV Shows/newshow/season2/e01.strm'])

    def test_parallel_map_gathers_in_submission_order(self):
        import resources.lib.services.dropboxapi as dropboxapi

        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'app_key': TAG_PAR_DBXAPPKEY}))
        with mock.patch.object(dropboxapi, 'wait'):
            out = obj._parallel_map(lambda i: i * 10, list(range(20)))
        self.assertEqual(out, [i * 10 for i in range(20)])

    def test_parallel_map_reports_once_and_raises_first_submitted(self):
        import resources.lib.services.dropboxapi as dropboxapi

        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'app_key': TAG_PAR_DBXAPPKEY}))

        def flaky(item):
            if item == 1:
                raise dbxv2.DbxError(500, 'transient', 'boom', retryable=True)
            return item

        with mock.patch.object(dropboxapi, 'wait'):
            with self.assertRaises(dbxv2.DbxError):
                obj._parallel_map(flaky, [0, 1, 2, 3])
        obj.raise_report.assert_called_once()

    def test_parallel_map_steps_progress_sparsely(self):
        import resources.lib.services.dropboxapi as dropboxapi

        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'app_key': TAG_PAR_DBXAPPKEY}))
        obj.progmsg = 'm'
        steps = []
        obj.progstepfnc = lambda *a: steps.append(1)
        with mock.patch.object(dropboxapi, 'wait'):
            obj._parallel_map(lambda i: i, list(range(30)), step=True)
        self.assertEqual(len(steps), 2)  # 25th + final 30th

    def test_send_dir_creates_parents_first_then_uploads(self):
        import resources.lib.repositories.dos as DOS
        import resources.lib.services.dropboxapi as dropboxapi

        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'app_key': TAG_PAR_DBXAPPKEY}))
        obj._refresh = 'refresh-1'
        obj._access = 'access-1'
        obj._access_expires_at = 9999999999.0
        obj.prog_msgs = ['m%d' % i for i in range(6)]  # setmsgdecorator(4)
        seq = []
        obj._v2.mkdir = lambda token, path: seq.append(('mkdir', path))
        obj._v2.upload = lambda token, path, data: seq.append(('up', path))
        k1 = DOS.join('/L', 'sub')
        listing = {'/L': (['sub'], ['r.strm']), k1: ([], ['f.strm'])}
        with mock.patch.object(DOS, 'listdir', side_effect=lambda p: listing[p]):
            with mock.patch.object(DOS, 'file2', return_value='x'):
                with mock.patch.object(DOS, 'delf') as delf:
                    with mock.patch.object(DOS, 'rmdir') as rmdir:
                        with mock.patch.object(dropboxapi, 'wait'):
                            obj.send_dir('/L', '/LIB')
        delf.assert_not_called()
        rmdir.assert_not_called()
        # mkdir phase completes before any upload starts (phases sequential)
        kinds = [k for k, _p in seq]
        self.assertEqual(kinds, ['mkdir', 'up', 'up'])
        self.assertEqual([p for k, p in seq if k == 'mkdir'], ['/LIB/sub'])
        self.assertCountEqual([p for k, p in seq if k == 'up'],
                              ['/LIB/r.strm', '/LIB/sub/f.strm'])

    def test_send_dir_move_cleans_up_after_success(self):
        import resources.lib.repositories.dos as DOS
        import resources.lib.services.dropboxapi as dropboxapi

        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'app_key': TAG_PAR_DBXAPPKEY}))
        obj._refresh = 'refresh-1'
        obj._access = 'access-1'
        obj._access_expires_at = 9999999999.0
        obj.prog_msgs = ['m%d' % i for i in range(6)]  # setmsgdecorator(4)
        obj._v2.mkdir = lambda token, path: None
        obj._v2.upload = lambda token, path, data: None
        k1 = DOS.join('/L', 'sub')
        listing = {'/L': (['sub'], ['r.strm']), k1: ([], ['f.strm'])}
        with mock.patch.object(DOS, 'listdir', side_effect=lambda p: listing[p]):
            with mock.patch.object(DOS, 'file2', return_value='x'):
                with mock.patch.object(DOS, 'delf') as delf:
                    with mock.patch.object(DOS, 'rmdir') as rmdir:
                        with mock.patch.object(dropboxapi, 'wait'):
                            obj.send_dir('/L', '/LIB', move=True)
        self.assertCountEqual([c.args[0] for c in delf.call_args_list],
                              [DOS.join('/L', 'r.strm'), DOS.join(k1, 'f.strm')])
        # deepest first, the top dir itself last
        self.assertEqual([c.args[0] for c in rmdir.call_args_list], [k1, '/L'])

    def test_send_staged_uploads_large_list_in_chunks(self):
        # 250 files span several BULK_READ_CHUNK batches; every file goes
        # up exactly once regardless of chunking or thread scheduling
        import resources.lib.repositories.dos as DOS
        import resources.lib.services.dropboxapi as dropboxapi

        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'app_key': TAG_PAR_DBXAPPKEY}))
        obj._refresh = 'refresh-1'
        obj._access = 'access-1'
        obj._access_expires_at = 9999999999.0
        obj.prog_msgs = ['m%d' % i for i in range(6)]
        uploaded = []
        obj._v2.upload = lambda token, path, data: uploaded.append(path) or {}
        staged = [('/L/f%04d.strm' % i, '/LIB/f%04d.strm' % i) for i in range(250)]
        with mock.patch.object(DOS, 'file2', return_value='x'):
            with mock.patch.object(dropboxapi, 'wait'):
                obj._send_staged(staged)
        self.assertCountEqual(uploaded, ['/LIB/f%04d.strm' % i for i in range(250)])

    def test_bulk_abort_flag_skips_work(self):
        import threading
        import resources.lib.services.dropboxapi as dropboxapi

        stop = threading.Event()
        stop.set()
        ran = []
        with self.assertRaises(dropboxapi._BulkAborted):
            dropboxapi._guarded_call(stop, lambda i: ran.append(i) or i, 0)
        self.assertEqual(ran, [])

    def test_parallel_map_avoids_newer_concurrent_apis(self):
        # some embedded interpreters (Kodi) lack cancel_futures: no call
        # in the transport module may pass it (AST-level, so comments
        # mentioning it do not trip the guard)
        import ast
        import inspect
        import resources.lib.services.dropboxapi as dropboxapi

        tree = ast.parse(inspect.getsource(dropboxapi))
        keywords = [kw.arg for node in ast.walk(tree)
                    if isinstance(node, ast.Call) for kw in node.keywords]
        self.assertNotIn('cancel_futures', keywords)

    def test_walk_files_single_recursive_call(self):
        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'app_key': TAG_PAR_DBXAPPKEY}))
        obj._refresh = 'refresh-1'
        obj._access = 'access-1'
        obj._access_expires_at = 9999999999.0
        obj._v2 = dbxv2.DbxClient('test-app-key')
        page1 = json.dumps({
            'entries': [
                {'.tag': 'folder', 'name': 'sub', 'path_display': '/lib/sub'},
                {'.tag': 'file', 'name': 'a.strm', 'path_display': '/lib/a.strm'},
            ],
            'cursor': 'cur-1', 'has_more': True,
        }).encode('utf-8')
        page2 = json.dumps({
            'entries': [{'.tag': 'file', 'name': 'b.log', 'path_display': '/lib/sub/b.log'}],
            'cursor': 'cur-2', 'has_more': False,
        }).encode('utf-8')
        fake = _Urlopen([_FakeResponse(page1), _FakeResponse(page2)])
        with mock.patch.object(dbxv2, 'urlopen', fake):
            fls = obj.walk_files('/lib', ('.strm',))
        self.assertEqual(fls, ['lib/a.strm'])  # folder ignored, b.log filtered
        self.assertEqual(len(fake.calls), 2)  # initial + continue, no per-dir walk
        (req, _args, _kwargs), _second = fake.calls
        payload = json.loads(req.data.decode('utf-8'))
        self.assertTrue(payload['recursive'])

    def test_auth_error_no_backoff_retry(self):
        import resources.lib.services.dropboxapi as dropboxapi

        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'app_key': TAG_PAR_DBXAPPKEY}))
        obj._v2.files['/lib/x'] = b'd'
        calls = []

        def denied(token, path):
            calls.append(1)
            raise dbxv2.DbxAuthError('revoked')

        obj._v2.remove = denied
        with mock.patch.object(dropboxapi, 'wait') as waiter:
            with self.assertRaises(dbxv2.DbxAuthError):
                obj.delete('/lib/x')
        waiter.assert_not_called()
        obj.raise_report.assert_called_once()
        # exactly the single transparent refresh-retry inside _call, no backoff loop
        self.assertEqual(len(calls), 2)

    def test_transient_error_retried_then_reported(self):
        import resources.lib.services.dropboxapi as dropboxapi

        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'app_key': TAG_PAR_DBXAPPKEY}))
        obj._v2.files['/lib/x'] = b'd'
        attempts = []

        def flaky(token, path):
            attempts.append(1)
            raise dbxv2.DbxError(500, 'transient', 'boom', retryable=True)

        obj._v2.remove = flaky
        with mock.patch.object(dropboxapi, 'wait') as waiter:
            with self.assertRaises(dbxv2.DbxError):
                obj.delete('/lib/x')
        self.assertEqual(len(attempts), 3)  # initial + limit_count(2) retries
        waiter.assert_called()
        obj.raise_report.assert_called_once()

    def test_failed_call_is_logged_for_kodi_log_promise(self):
        # the raise_report dialog sends the user to kodi.log - the wire
        # error must actually be there, otherwise the dialog lies
        import xbmc
        import resources.lib.services.dropboxapi as dropboxapi

        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'app_key': TAG_PAR_DBXAPPKEY}))
        obj._v2.files['/lib/x'] = b'd'

        def down(token, path):
            raise dbxv2.DbxError(500, 'transient', 'boom', retryable=True)

        obj._v2.remove = down
        xbmc.log_calls.clear()
        with mock.patch.object(dropboxapi, 'wait'):
            with self.assertRaises(dbxv2.DbxError):
                obj.delete('/lib/x')
        logged = ' '.join(msg for msg, _level in xbmc.log_calls)
        self.assertIn('call failed', logged)
        self.assertIn('boom', logged)

    def test_refresh_response_keeps_stored_refresh_token(self):
        # refresh answers carry no refresh_token (it stays valid) -
        # clobbering it bricked every later refresh (sync died past first expiry)
        obj, store = self._connect(json.dumps({'refresh_token': 'refresh-1', 'app_key': TAG_PAR_DBXAPPKEY}))
        obj._refresh_access()
        self.assertEqual(obj._refresh, 'refresh-1')
        self.assertEqual(obj._access, 'access-1')
