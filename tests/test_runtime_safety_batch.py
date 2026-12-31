# tests/test_runtime_safety_batch.py
"""Regression coverage for background UI and relay resource bounds."""

from __future__ import annotations

import unittest
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.kodi.gui as gui
import resources.lib.services.relay as relay
import resources.lib.services.sync as sync_mod
from resources.lib.services.sync import DbxSync


class BackgroundUiCase(helpers.AddonTestCase):
    def _sync(self, background=False):
        canned = '#'.join('m%d' % index for index in range(24))
        with mock.patch.object(sync_mod, 'tl', return_value=canned):
            return DbxSync(background=background)

    def test_background_conflict_does_not_open_modal_select(self):
        obj = self._sync(background=True)
        with mock.patch.object(sync_mod.xbmcgui.Dialog, 'select') as select:
            self.assertIsNone(obj._resolve_conflicts(['LIB/a.strm']))
        select.assert_not_called()

    def test_background_provider_report_does_not_open_error_dialog(self):
        obj = self._sync(background=True)
        with mock.patch.object(sync_mod.GUI, 'dlg_ok') as dialog:
            obj.raise_report()
        dialog.assert_not_called()


class StartupGuardCase(helpers.AddonTestCase):
    def test_startup_guard_serializes_two_owners_and_releases(self):
        import context_ex
        first = object.__new__(context_ex.PlgMain)
        second = object.__new__(context_ex.PlgMain)
        self.assertTrue(first._acquire_startup_guard())
        self.assertFalse(second._acquire_startup_guard())
        first._release_startup_guard()
        self.assertTrue(second._acquire_startup_guard())
        second._release_startup_guard()


class RelayBoundCase(helpers.AddonTestCase):
    def test_relay_returns_503_when_handler_slots_are_exhausted(self):
        state = relay._RelayState()
        server = relay._RelayServer(
            ('127.0.0.1', 0), 'Dropbox', 'https://example.test', state, '')
        self.addCleanup(server.server_close)
        client = mock.Mock()
        for _ in range(relay.MAX_RELAY_CONNECTIONS):
            self.assertTrue(server._connection_slots.acquire(blocking=False))
        with mock.patch.object(server, 'shutdown_request'):
            server.process_request(client, ('127.0.0.1', 0))
        response = client.sendall.call_args.args[0]
        self.assertIn(b'503 Service Unavailable', response)
        for _ in range(relay.MAX_RELAY_CONNECTIONS):
            server._connection_slots.release()

    def test_candidate_probe_has_a_total_deadline(self):
        obj = relay.AuthRelay('https://example.test', port=0, host='127.0.0.1')
        obj._server = mock.Mock()
        obj._server.server_address = ('127.0.0.1', 8765)
        with mock.patch.object(relay, 'MAX_PROBE_SECONDS', 0.0):
            with mock.patch.object(relay, 'lan_ips', return_value=['10.0.0.1']):
                with mock.patch.object(relay, '_self_check') as check:
                    self.assertEqual(obj._reachable_ips(), [])
        check.assert_not_called()

    def test_relay_stop_clears_previous_code_for_reuse(self):
        obj = relay.AuthRelay('https://example.test', port=0, host='127.0.0.1')
        obj._state.code = 'old-code'
        obj._state.event.set()
        obj.stop()
        self.assertEqual(obj.wait_code(0), '')
        self.assertFalse(obj._state.event.is_set())

    def test_relay_candidate_probe_is_cached_for_dialog_lifetime(self):
        obj = relay.AuthRelay('https://example.test', port=0, host='127.0.0.1')
        obj._server = mock.Mock()
        obj._server.server_address = ('127.0.0.1', 8765)
        with mock.patch.object(relay, 'lan_ips', return_value=['10.0.0.1']) as candidates:
            with mock.patch.object(relay, '_self_check', return_value=True) as check:
                self.assertEqual(obj._reachable_ips(), ['10.0.0.1'])
                self.assertEqual(obj._reachable_ips(), ['10.0.0.1'])
        self.assertGreaterEqual(candidates.call_count, 1)
        check.assert_called_once_with('10.0.0.1', 8765)

    def test_relay_watcher_does_not_consume_code_for_another_dialog(self):
        class _Relay:
            @staticmethod
            def wait_code(timeout):
                return 'code-42'

        dialog = gui.DlgDropboxX.__new__(gui.DlgDropboxX)
        dialog.page = 2
        dialog.relay = _Relay()
        dialog._window_id = 1234
        dialog.result = 0
        dialog.rescode = (0, '')
        dialog._watch_thread = None
        xml = mock.Mock()
        with mock.patch.object(gui.xbmc, 'executebuiltin') as execute, \
             mock.patch.object(gui, 'RELAY_CLOSE_RETRY_SECONDS', 0.0), \
             mock.patch.object(gui.xbmcgui, 'getCurrentWindowDialogId', return_value=9999):
            dialog._start_relay_watch(xml)
            dialog._watch_thread.join(2.0)
        execute.assert_not_called()
        self.assertNotEqual(dialog.result, 4)
        self.assertEqual(dialog._pending_relay_code, 'code-42')

    def test_relay_pending_code_does_not_override_cancel(self):
        dialog = gui.DlgDropboxX.__new__(gui.DlgDropboxX)
        dialog.result = 0
        dialog._pending_relay_code = 'code-42'
        xml = mock.Mock()
        xml.getControl.return_value.getText.return_value = ''
        dialog.onClick(251, xml)
        self.assertEqual(dialog.rescode, (0, ''))
        xml.stop.assert_called_once()

    def test_relay_watcher_uses_kodi_main_loop_close_when_window_id_is_known(self):
        class _Relay:
            @staticmethod
            def wait_code(timeout):
                return 'code-42'

        dialog = gui.DlgDropboxX.__new__(gui.DlgDropboxX)
        dialog.page = 2
        dialog.relay = _Relay()
        dialog._window_id = 1234
        dialog._watch_thread = None
        xml = mock.Mock()
        with mock.patch.object(gui.xbmc, 'executebuiltin') as execute, \
             mock.patch.object(gui.xbmcgui, 'getCurrentWindowDialogId', return_value=1234):
            dialog._start_relay_watch(xml)
            dialog._watch_thread.join(2.0)
        execute.assert_called_once_with('Dialog.Close(1234,true)')
        xml.stop.assert_not_called()


if __name__ == '__main__':
    unittest.main()
