# tests/test_auth_diagnostics.py
"""The provider-pairing flow must never fail silently.

A failed pairing must not close the dialog with no message and no log line:
the box then looks like "Dropbox just does not connect".  These tests pin the
stage reporting and the visible error page.

Security constraint: tests/test_auth.py forbids xbmc.log/print inside the
credential-bearing functions, so the reporting goes through a helper that
only ever receives a fixed stage name.
"""
from __future__ import annotations

import ast
import os
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmc

import resources.lib.services.dropboxapi as dropboxapi
import resources.lib.services.relay as relay
from resources.lib.constants import FRead


AUTH_URL = 'https://www.dropbox.com/oauth2/authorize?code_challenge=abc'


class _FakeV2:
    def __init__(self) -> None:
        self.calls = []
        self.fail_exchange = False
        self.grant = {'refresh_token': 'refresh-1', 'access_token': 'access-1'}
        self.verify_ok = True

    def start_pkce(self):
        return AUTH_URL, 'verifier-1'

    def finish_pkce(self, verifier, code):
        self.calls.append(('finish_pkce', code))
        if self.fail_exchange:
            raise ValueError('bad code')
        return dict(self.grant)

    def account_info(self, token):
        self.calls.append(('account_info',))
        if not self.verify_ok:
            raise ValueError('verify failed')
        return {'account_id': 'dbid:1'}

    def revoke(self, token):
        pass


class AuthDiagnosticsCase(helpers.AddonTestCase):
    def _obj(self, stored=None):
        store = {}
        if stored is not None:
            store['token'] = stored

        def fake_dos_file(f_name, f_path, f_content='', f_type=None, f_rew=True, full_path=''):
            if f_type == FRead:
                return store.get('token', -1)
            store['token'] = f_content
            return len(f_content)

        patcher = mock.patch.object(
            dropboxapi.DOS, 'file', side_effect=fake_dos_file
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        self.set_setting('DBXAPPKEY', 'test-app-key')
        obj = dropboxapi.DropboxConnect(0, 2, mock.Mock())
        obj._v2 = _FakeV2()
        return obj, store

    def _stages(self, run):
        """Run `run` and return the stage names it reported."""
        names = []
        real = dropboxapi._auth_stage

        def spy(stage, *rest):
            names.append(stage)
            return real(stage, *rest)

        with mock.patch.object(dropboxapi, '_auth_stage', side_effect=spy):
            with mock.patch.object(xbmc, 'log'):
                run()
        return names

    # --- the visible fix -------------------------------------------------
    def test_empty_code_shows_no_failure_page(self):
        # an explicit cancel is not a failure: "check the code correctness"
        # on cancel is nonsense.  The dialog decides; the transport only
        # records the outcome.
        inbox = []
        obj, _store = self._obj()
        self.assertFalse(obj.authorize_dropbox(lambda *a: inbox.append(a) or None))
        self.assertNotIn((2,), inbox)

    def test_empty_code_reports_a_stage(self):
        obj, _store = self._obj()
        stages = self._stages(
            lambda: obj.authorize_dropbox(lambda *a: None)
        )
        self.assertTrue(stages, 'a cancelled/empty code must report a stage')
        self.assertTrue(
            any('code' in name for name in stages),
            'expected a stage naming the missing code, got %r' % (stages,),
        )

    # --- every branch reports -------------------------------------------
    def test_exchange_failure_reports_a_stage(self):
        inbox = []
        obj, _store = self._obj()
        obj._v2.fail_exchange = True
        stages = self._stages(
            lambda: obj.authorize_dropbox(lambda *a: inbox.append(a) or 'code-1')
        )
        self.assertFalse(obj.is_a_token())
        self.assertEqual(inbox[-1], (2,))
        self.assertTrue(stages)

    def test_online_only_grant_reports_a_stage(self):
        inbox = []
        obj, _store = self._obj()
        obj._v2.grant = {'access_token': 'access-1'}
        stages = self._stages(
            lambda: obj.authorize_dropbox(lambda *a: inbox.append(a) or 'code-1')
        )
        self.assertFalse(obj.is_a_token())
        self.assertEqual(inbox[-1], (2,))
        self.assertTrue(
            any('refresh' in name for name in stages),
            'expected a stage naming the missing refresh token, got %r' % (stages,),
        )

    def test_success_reports_a_stage(self):
        inbox = []
        obj, _store = self._obj()
        stages = self._stages(
            lambda: obj.authorize_dropbox(lambda *a: inbox.append(a) or 'code-1')
        )
        self.assertTrue(obj.is_a_token())
        self.assertTrue(stages)

    def test_entry_is_reported_before_the_dialog(self):
        inbox = []
        obj, _store = self._obj()
        stages = self._stages(
            lambda: obj.authorize_dropbox(lambda *a: inbox.append(a) or 'code-1')
        )
        self.assertTrue(stages[0].startswith('dialog'))

    # --- the helper must stay credential-free ---------------------------
    def test_auth_stage_helper_logs_no_credentials(self):
        src = os.path.join(
            helpers.REPO_ROOT, 'resources', 'lib', 'services', 'dropboxapi.py'
        )
        with open(src, encoding='utf-8') as stream:
            tree = ast.parse(stream.read())
        sensitive = {
            'code', 'verifier', 'token_set', 'content', 'token', 'secret',
            'refresh', 'refresh_token', 'access_token', 'authorize_url',
        }
        offenders = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef) or node.name != '_auth_stage':
                continue
            for sub in ast.walk(node):
                if not isinstance(sub, ast.Call):
                    continue
                name = getattr(getattr(sub.func, 'value', None), 'id', '')
                attr = getattr(sub.func, 'attr', '')
                if (name, attr) != ('xbmc', 'log'):
                    continue
                leaked = {n.id for n in ast.walk(sub) if isinstance(n, ast.Name)} & sensitive
                if leaked:
                    offenders.append((sub.lineno, sorted(leaked)))
        self.assertEqual(offenders, [])


class DialogCancelCase(helpers.AddonTestCase):
    """The dialog must tell a deliberate cancel from a dead relay."""

    def _run(self, pages_result):
        import resources.lib.kodi.gui as gui
        stub = mock.Mock()
        stub.start.return_value = 'http://192.168.0.1:8765/'
        with mock.patch.object(gui.RELAY, 'AuthRelay', return_value=stub):
            with mock.patch.object(gui, '_dlg_dropbox_relay', return_value=pages_result):
                with mock.patch.object(gui, 'DlgDropboxX') as dlg:
                    code = gui.dlg_dropbox(0, 'https://provider.test/authorize?x=1')
        return code, dlg

    def test_cancel_opens_no_error_page(self):
        code, dlg = self._run(('', True))
        self.assertEqual(code, '')
        dlg.assert_not_called()

    def test_unreachable_phone_opens_the_error_page(self):
        code, dlg = self._run(('', False))
        self.assertEqual(code, '')
        dlg.assert_called_once_with(4)

    def test_received_code_opens_no_error_page(self):
        code, dlg = self._run(('Abcdef1234', False))
        self.assertEqual(code, 'Abcdef1234')
        dlg.assert_not_called()


class RelayDiagnosticsCase(helpers.AddonTestCase):
    def test_bind_failure_is_reported(self):
        srv = relay.AuthRelay(AUTH_URL, port=0, host='127.0.0.1')
        with mock.patch.object(relay, '_RelayServer', side_effect=OSError('denied')):
            with mock.patch.object(xbmc, 'log') as log:
                self.assertEqual(srv.start(), '')
        self.assertTrue(
            log.called, 'a failed relay bind must be logged, not silent'
        )

    def test_wait_code_timeout_is_reported(self):
        srv = relay.AuthRelay(AUTH_URL, port=0, host='127.0.0.1')
        with mock.patch.object(xbmc, 'log') as log:
            self.assertEqual(srv.wait_code(0.01), '')
        self.assertTrue(
            log.called, 'an empty wait_code must be logged so the phone path is provable'
        )

    def test_wait_code_arrival_is_reported(self):
        srv = relay.AuthRelay(AUTH_URL, port=0, host='127.0.0.1')
        self.addCleanup(srv.stop)
        self.assertTrue(srv.start())
        srv._state.code = 'Abcdef1234-_.~XYZ'
        srv._state.event.set()
        with mock.patch.object(xbmc, 'log') as log:
            self.assertEqual(srv.wait_code(2.0), 'Abcdef1234-_.~XYZ')
        self.assertTrue(log.called)

    def test_default_port_taken_is_reported(self):
        # a squatter on the default port must not stay invisible: the phone
        # has to use the address in the QR, never the hardcoded default
        srv = relay.AuthRelay(AUTH_URL, port=45999, host='127.0.0.1')
        self.addCleanup(srv.stop)
        with mock.patch.object(relay, '_RelayServer') as server_cls:
            server_cls.return_value.server_address = ('', 45123)
            with mock.patch.object(xbmc, 'log') as log:
                self.assertTrue(srv.start())
        warnings = [
            call for call in log.call_args_list
            if call.args and call.args[1] == xbmc.LOGWARNING
        ]
        self.assertTrue(warnings, 'the port fallback must be reported')
        self.assertIn('45999', str(warnings[0]))
