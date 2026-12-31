# tests/test_batch_b.py
"""Regression tests for Batch-B (service Piers risks).

- ``act_startsrv`` claims ``srvstatusv`` synchronously before
  spawning the thread (double-click safe) and rolls it back if the
  thread fails to start.
- ``CAction`` disables itself after 3 consecutive ``PlgMain``
  failures instead of restart-spamming every tick.
- service shutdown joins use abortable ``monitor.waitForAbort(1)``
  instead of bare ``time.sleep``.

Run with:  python tests/run_all.py
"""

from __future__ import annotations

import unittest
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmc
import xbmcaddon

from resources.lib.constants import TAG_MNU_CANCEL, TAG_TTL_NM

# srv.py computes ``adnname`` at import time via tl() — the format needs
# a %s placeholder (the mock returns the numeric tag otherwise).
xbmcaddon._set_localized({TAG_TTL_NM: "Add to %s"})

import context_ex  # noqa: E402
import resources.lib.services.srv as srv  # noqa: E402


def _make_plgmain():
    return context_ex.PlgMain.__new__(context_ex.PlgMain)


class BatchBStartSrvCase(helpers.AddonTestCase):
    def test_claims_flag_synchronously(self):
        self.set_setting("srvstatusv", False)
        obj = _make_plgmain()
        with mock.patch("context_ex.GUI") as m_gui:
            result = obj.act_startsrv()
        self.assertEqual(result, TAG_MNU_CANCEL)
        m_gui.Thrd.assert_called_once_with(srv.service, True)
        self.assertIn(("srvstatusv", "true"), xbmcaddon.set_setting_calls)

    def test_rolls_back_flag_when_thread_fails(self):
        self.set_setting("srvstatusv", False)
        obj = _make_plgmain()
        with mock.patch("context_ex.GUI") as m_gui:
            m_gui.Thrd.side_effect = RuntimeError("boom")
            with self.assertRaises(RuntimeError):
                obj.act_startsrv()
        self.assertIn(("srvstatusv", "false"), xbmcaddon.set_setting_calls)


class BatchBCActionCase(helpers.AddonTestCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(context_ex, "PlgMain")
        self.addCleanup(patcher.stop)
        self.plgmain_mock = patcher.start()
        self.plgmain_mock.last_run = True

    def _act(self):
        return srv.CAction(
            10209, False, srv.skip, lambda: 0, "msg", 999, lambda: True)

    def test_disables_after_3_consecutive_failures(self):
        with mock.patch.object(
            context_ex.PlgMain, "side_effect", RuntimeError("boom")
        ):
            act = self._act()
            for _ in range(3):
                with self.assertRaises(RuntimeError):
                    act()
            self.assertTrue(act.disabled)
            # 4th tick: no work attempted, no exception surfaces
            act()
            self.assertEqual(context_ex.PlgMain.call_count, 3)

    def test_failures_reset_on_success(self):
        with mock.patch.object(
            context_ex.PlgMain, "side_effect", [RuntimeError("x1"), None]
        ):
            act = self._act()
            with self.assertRaises(RuntimeError):
                act()
            self.assertEqual(act.failures, 1)
            self.assertFalse(act.disabled)
            act()
            self.assertEqual(act.failures, 0)
            self.assertFalse(act.disabled)


class BatchBShutdownCase(helpers.AddonTestCase):
    def test_shutdown_join_uses_abortable_wait(self):
        # A stuck worker must be joined via monitor.waitForAbort(1),
        # not bare time.sleep: record the timeouts the shutdown path uses.
        seen = []
        orig = xbmc.Monitor.waitForAbort

        def spy(self, timeout=0.0):
            seen.append(timeout)
            return orig(self, timeout)

        class _StuckThrd:
            def __init__(self, t, *args):
                self._alive = True

            def is_alive(self):
                return True

        orig_wait = context_ex.wait
        context_ex.wait = lambda t: None  # speed up: no real sleeping
        self.set_setting("uselfm", True)
        xbmc.Monitor._abort_after = 2
        try:
            with mock.patch.object(xbmc.Monitor, "waitForAbort", spy):
                with mock.patch("context_ex.GUI.Thrd", _StuckThrd):
                    srv.service(report=False)
        finally:
            context_ex.wait = orig_wait
            xbmc.Monitor._reset()
        self.assertIn(1, seen)


if __name__ == "__main__":
    unittest.main()
