# tests/test_startup_cooldown.py
"""A Kodi restart must not let the previous session throttle this one.

LAACTT was written at 19:00:12, Kodi restarted at 19:03:09 and
`autosynctime` is 10 minutes, so the emergency-exit cooldown suppressed the
startup sync on all four background actions.  The profile outlives the
process, so a quick restart made the addon look completely idle.
"""
from __future__ import annotations

import time
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.srv as srv


class StartupCooldownCase(helpers.AddonTestCase):
    def _emgr(self):
        return srv.context.EmgrControl()

    def test_previous_session_stamp_does_not_throttle(self):
        emgr = self._emgr()
        emgr.set_laactt(10213)          # stamped now
        # a session that began after that stamp is a different session
        self.assertFalse(emgr.is_emgr_exit(10213, 600, time.time() + 1))

    def test_same_session_stamp_still_throttles(self):
        emgr = self._emgr()
        emgr.set_laactt(10213)
        # session started a minute ago, the action ran inside this session
        self.assertTrue(emgr.is_emgr_exit(10213, 600, time.time() - 60))

    def test_without_a_session_boundary_the_old_contract_holds(self):
        emgr = self._emgr()
        emgr.set_laactt(10213)
        self.assertTrue(emgr.is_emgr_exit(10213, 600))

    def test_startup_action_runs_after_a_quick_restart(self):
        emgr = self._emgr()
        emgr.set_laactt(10213)          # previous session, 3 min ago
        act = srv.CAction(10213, True, lambda: False, lambda: 10, 'sync')
        plg = mock.Mock(last_run=True)
        with mock.patch.object(srv, '_service_started_at', time.time() + 1):
            with mock.patch.object(srv.context, 'PlgMain', plg):
                act()
        plg.assert_called_once_with(10213)

    def test_startup_action_is_still_throttled_within_one_session(self):
        emgr = self._emgr()
        emgr.set_laactt(10213)
        act = srv.CAction(10213, True, lambda: False, lambda: 10, 'sync')
        plg = mock.Mock(last_run=True)
        with mock.patch.object(srv, '_service_started_at', time.time() - 60):
            with mock.patch.object(srv.context, 'PlgMain', plg):
                act()
        plg.assert_not_called()
