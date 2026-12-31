# tests/test_auth.py
"""Unit tests for the Phase 1 auth foundation: BYOK key precedence, token-file
migration LIB.lib -> profile, backup template without credentials, and the
no-credential-logging guard for the authorize paths.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import ast
import json
import os
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib.constants import (
    TAG_PAR_DBXAPPKEY, TAG_PAR_DBXACCESSTOKEN_FILE,
    TAG_PAR_GDACCESSTOKEN_FILE, TAG_PAR_GDCLIENTID, TAG_PAR_GDCLIENTSECRET,
    TAG_PAR_SYSFLSTMPL,
)


class ByokPrecedenceCase(helpers.AddonTestCase):
    def _construct(self, cls, settings=None):
        import resources.lib.repositories.dos as DOS
        for key, value in (settings or {}).items():
            self.set_setting(key, value)
        with mock.patch.object(DOS, 'file', return_value=-1):
            return cls(0, 2, mock.Mock())

    def test_dropbox_has_no_compiled_key(self):
        # the Dropbox app key is the user's own (BYOK): nothing is compiled
        import resources.lib.services.dropboxapi as dropboxapi
        from resources.lib.kodi.un import addon
        obj = self._construct(dropboxapi.DropboxConnect)
        self.assertEqual(TAG_PAR_DBXAPPKEY, '')
        self.assertEqual(obj.app_key, '')
        self.assertEqual(obj.token_path, addon.profile)

    def test_dropbox_byok_overrides_and_strips(self):
        import resources.lib.services.dropboxapi as dropboxapi
        obj = self._construct(dropboxapi.DropboxConnect, {'DBXAPPKEY': '  custom-key  '})
        self.assertEqual(obj.app_key, 'custom-key')

    def test_a_linked_box_keeps_the_key_its_token_was_issued_to(self):
        # no key in settings and none compiled: the stored token names the
        # client it belongs to, so the link survives the move to BYOK
        import resources.lib.repositories.dos as DOS
        import resources.lib.services.dropboxapi as dropboxapi
        payload = json.dumps({'refresh_token': 'refresh-1', 'app_key': 'earlier-key'})
        with mock.patch.object(DOS, 'file', return_value=payload):
            obj = dropboxapi.DropboxConnect(0, 2, mock.Mock())
        self.assertEqual(obj.app_key, 'earlier-key')
        self.assertTrue(obj.is_a_token())

    def test_dropbox_authorize_without_a_key_does_not_start(self):
        import resources.lib.services.dropboxapi as dropboxapi
        obj = self._construct(dropboxapi.DropboxConnect)
        obj._v2 = mock.Mock()
        inbox = []
        self.assertFalse(obj.authorize_dropbox(lambda *a: inbox.append(a) or 'code'))
        self.assertEqual(inbox, [], 'a dialog was shown with no client')
        obj._v2.start_pkce.assert_not_called()

    def test_gdrive_has_no_compiled_oauth_client(self):
        # the Google client is the user's own: nothing is compiled into the
        # add-on, so no secret can travel with the source
        import resources.lib.services.gdriveapi as gdriveapi
        from resources.lib.kodi.un import addon
        obj = self._construct(gdriveapi.GDriveConnect)
        self.assertEqual(TAG_PAR_GDCLIENTID, '')
        self.assertEqual(TAG_PAR_GDCLIENTSECRET, '')
        self.assertEqual(obj.client_id, '')
        self.assertEqual(obj.client_secret, '')
        self.assertEqual(obj.token_path, addon.profile)

    def test_gdrive_byok_overrides(self):
        import resources.lib.services.gdriveapi as gdriveapi
        obj = self._construct(gdriveapi.GDriveConnect,
                              {'GDCLIENTID': 'cid', 'GDCLIENTSECRET': 'csec'})
        self.assertEqual(obj.client_id, 'cid')
        self.assertEqual(obj.client_secret, 'csec')

    def test_byok_change_invalidates_stored_token(self):
        # a token bound to the old client must read as absent under the new one
        import resources.lib.repositories.dos as DOS
        import resources.lib.services.dropboxapi as dropboxapi
        payload = json.dumps({'refresh_token': 'refresh-1', 'app_key': 'earlier-key'})
        with mock.patch.object(DOS, 'file', return_value=payload):
            obj = dropboxapi.DropboxConnect(0, 2, mock.Mock())
            self.assertTrue(obj.is_a_token())
        self.set_setting('DBXAPPKEY', 'other-app')
        with mock.patch.object(DOS, 'file', return_value=payload):
            obj = dropboxapi.DropboxConnect(0, 2, mock.Mock())
            self.assertFalse(obj.is_a_token())


class TokenMigrationCase(helpers.AddonTestCase):
    def _seed_legacy(self, dirname, filename, content):
        import resources.lib.repositories.dos as DOS
        DOS.mkdirs(dirname)
        with open(DOS.join(dirname, filename), 'w', encoding='utf-8') as f:
            f.write(content)

    def test_dropbox_migrates_legacy_token(self):
        import resources.lib.services.dropboxapi as dropboxapi
        from resources.lib.kodi.un import LIB, addon
        payload = json.dumps({'refresh_token': 'refresh-1', 'app_key': TAG_PAR_DBXAPPKEY})
        self._seed_legacy(LIB.lib, TAG_PAR_DBXACCESSTOKEN_FILE, payload)
        obj = dropboxapi.DropboxConnect(0, 2, mock.Mock())
        self.assertTrue(obj.is_a_token())
        self.assertFalse(os.path.exists(os.path.join(LIB.lib, TAG_PAR_DBXACCESSTOKEN_FILE)))
        with open(os.path.join(addon.profile, TAG_PAR_DBXACCESSTOKEN_FILE),
                  encoding='utf-8') as f:
            self.assertEqual(f.read(), payload)

    def test_gdrive_migrates_legacy_token(self):
        import resources.lib.services.gdriveapi as gdriveapi
        from resources.lib.kodi.un import LIB, addon
        payload = json.dumps({'refresh_token': 'refresh-1', 'client_id': TAG_PAR_GDCLIENTID})
        self._seed_legacy(LIB.lib, TAG_PAR_GDACCESSTOKEN_FILE, payload)
        obj = gdriveapi.GDriveConnect(0, 2, mock.Mock())
        self.assertTrue(obj.is_a_token())
        self.assertFalse(os.path.exists(os.path.join(LIB.lib, TAG_PAR_GDACCESSTOKEN_FILE)))
        with open(os.path.join(addon.profile, TAG_PAR_GDACCESSTOKEN_FILE),
                  encoding='utf-8') as f:
            self.assertEqual(f.read(), payload)

    def test_existing_profile_token_wins_legacy_left_alone(self):
        import resources.lib.services.dropboxapi as dropboxapi
        from resources.lib.kodi.un import LIB, addon
        new_payload = json.dumps({'refresh_token': 'new-1', 'app_key': TAG_PAR_DBXAPPKEY})
        old_payload = json.dumps({'refresh_token': 'old-1', 'app_key': TAG_PAR_DBXAPPKEY})
        self._seed_legacy(addon.profile, TAG_PAR_DBXACCESSTOKEN_FILE, new_payload)
        self._seed_legacy(LIB.lib, TAG_PAR_DBXACCESSTOKEN_FILE, old_payload)
        obj = dropboxapi.DropboxConnect(0, 2, mock.Mock())
        self.assertEqual(obj._refresh, 'new-1')
        # conservative: the legacy file is left in place, never merged
        self.assertTrue(os.path.exists(os.path.join(LIB.lib, TAG_PAR_DBXACCESSTOKEN_FILE)))

    def test_garbage_legacy_token_no_crash_no_token(self):
        import resources.lib.services.dropboxapi as dropboxapi
        from resources.lib.kodi.un import LIB
        self._seed_legacy(LIB.lib, TAG_PAR_DBXACCESSTOKEN_FILE, 'not-json{{{')
        obj = dropboxapi.DropboxConnect(0, 2, mock.Mock())
        self.assertFalse(obj.is_a_token())

    def test_no_legacy_file_no_crash(self):
        import resources.lib.services.dropboxapi as dropboxapi
        import resources.lib.services.gdriveapi as gdriveapi
        self.assertFalse(dropboxapi.DropboxConnect(0, 2, mock.Mock()).is_a_token())
        self.assertFalse(gdriveapi.GDriveConnect(0, 2, mock.Mock()).is_a_token())


class BackupTemplateCase(helpers.AddonTestCase):
    def test_no_credential_files_in_backup_template(self):
        self.assertNotIn(TAG_PAR_DBXACCESSTOKEN_FILE, TAG_PAR_SYSFLSTMPL)
        self.assertNotIn(TAG_PAR_GDACCESSTOKEN_FILE, TAG_PAR_SYSFLSTMPL)

    def test_template_still_covers_library(self):
        self.assertIn('.strm', TAG_PAR_SYSFLSTMPL)


class NoCredentialLoggingCase(helpers.AddonTestCase):
    """Guard: the authorize/token paths must never log credentials.

    authorize_*/_store_refresh/_refresh_access/_auth_token handle codes and
    tokens - no xbmc.log/print calls there at all. _migrate_token_file keeps
    its single diagnostic log, but that call must not reference any
    credential-holding variable (paths only).
    """

    SOURCES = (
        os.path.join(helpers.REPO_ROOT, 'resources', 'lib', 'services', 'dropboxapi.py'),
        os.path.join(helpers.REPO_ROOT, 'resources', 'lib', 'services', 'gdriveapi.py'),
    )
    QUIET_FUNCS = ('authorize_dropbox', 'authorize_gdrive', '_store_refresh',
                   '_refresh_access', '_auth_token')
    SENSITIVE = {'content', 'token_set', 'code', 'verifier', 'refresh',
                 'refresh_token', 'access_token', 'token', 'secret'}

    @staticmethod
    def _call_name(func):
        if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
            return func.value.id + '.' + func.attr
        if isinstance(func, ast.Name):
            return func.id
        return ''

    def _log_calls(self, tree, func_name):
        calls = []
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == func_name:
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Call) and self._call_name(sub.func) in ('xbmc.log', 'print'):
                        calls.append(sub)
        return calls

    def test_no_logging_in_auth_paths(self):
        offenders = []
        for src in self.SOURCES:
            with open(src, encoding='utf-8') as f:
                tree = ast.parse(f.read())
            for name in self.QUIET_FUNCS:
                for call in self._log_calls(tree, name):
                    offenders.append('%s:%s:%s' % (os.path.basename(src), name, call.lineno))
        self.assertEqual(offenders, [])

    def test_migrate_log_carries_no_credentials(self):
        offenders = []
        for src in self.SOURCES:
            with open(src, encoding='utf-8') as f:
                tree = ast.parse(f.read())
            for call in self._log_calls(tree, '_migrate_token_file'):
                leaked = {n.id for n in ast.walk(call)
                          if isinstance(n, ast.Name)} & self.SENSITIVE
                if leaked:
                    offenders.append('%s:%s: leaks %s' % (
                        os.path.basename(src), call.lineno, sorted(leaked)))
        self.assertEqual(offenders, [])
