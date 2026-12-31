# tests/test_srv.py
"""Unit tests for resources/lib/services/srv.py (background service loop).

Covers:

- ``CAction`` — timer/startup gating, the ``999`` sentinel (on startup it
  breaks the args loop so later args are ignored, on a timer tick it is
  skipped and later args are checked), the STRARTF skip file, the
  emergency-exit (LAACTT) check, and the error path (remover + error
  notification + ``_errors_`` log + re-raise).
- ``skip()`` / ``remover()`` — STRARTF detection and service-file cleanup.
- ``service()`` — status flags (``srvstatusv``/``srvstatus``), start/stop
  notifications, SEC files (``nos``, ``stopsrv``, ``bckupex``, ``nocln``),
  and the background-process pool (backup → sync → watchsync → shadowupd).

``gui.Thrd`` (a real ``threading.Thread``) is replaced with a synchronous
fake so the process pool is deterministic; ``context.wait`` (a real
``time.sleep``) is neutralised; ``context.PlgMain`` is mocked.

Run with:  python tests/run_all.py
"""

from __future__ import annotations

import os
import unittest
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmc
import xbmcaddon
import xbmcgui
from resources.lib.constants import TAG_PAR_LAACTT, TAG_TTL_NM  # noqa: E402

# srv.py / lfm_service.py compute ``adnname`` at import time via
# ``tl(TAG_TTL_NM) % addon.name`` — the localized string must contain a
# %s placeholder (the mock returns the numeric tag otherwise).
xbmcaddon._set_localized({TAG_TTL_NM: "Add to %s"})

import lfm_service  # noqa: E402
import context_ex as context  # noqa: E402
import resources.lib.services.srv as srv  # noqa: E402


class _SyncThrd:
    """Runs the target synchronously; ``is_alive()`` is False afterwards.

    Replaces ``gui.Thrd`` (a real ``threading.Thread``) so ``service()``
    executes each background process inline and is fully deterministic.
    """

    def __init__(self, t, *args):
        self._alive = True
        try:
            t(*args)
        finally:
            self._alive = False

    def is_alive(self):
        return self._alive


class TestCAction(helpers.AddonTestCase):
    """CAction: gating, 999 sentinel, skip file, error path."""

    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(context, "PlgMain")
        self.addCleanup(patcher.stop)
        self.plgmain_mock = patcher.start()
        # the real PlgMain sets last_run=True once it actually
        # starts; emulate that for the success path
        self.plgmain_mock.last_run = True

    def _act(self, startup=False, event_min=0, args=(), skip_fn=None):
        return srv.CAction(
            10209, startup, skip_fn or srv.skip, lambda: event_min, "msg", *args
        )

    def test_startup_999_skips_args_after_sentinel(self):
        # On startup the 999 sentinel breaks the args loop: args AFTER it
        # are ignored, but the action itself still runs.
        def bad_fn():
            raise AssertionError("args after 999 must be ignored on startup")

        act = self._act(startup=True, args=(999, bad_fn))
        act()
        context.PlgMain.assert_called_once_with(10209)
        self.assertFalse(act.startup)

    def test_timer_not_elapsed_skips(self):
        act = self._act(startup=False, event_min=100, args=(999, lambda: True))
        act()
        context.PlgMain.assert_not_called()

    def test_skip_file_returns_early(self):
        with open(os.path.join(self.profile, context.TAG_PAR_STRARTF), "w") as f:
            f.write("x")
        act = self._act(startup=True, args=(999, lambda: True))
        act()
        context.PlgMain.assert_not_called()

    def test_arg_false_returns_early(self):
        act = self._act(startup=False, event_min=0, args=(999, lambda: False))
        act()
        context.PlgMain.assert_not_called()

    def test_runs_plgmain_and_marks_laactt(self):
        act = self._act(startup=False, event_min=0, args=(999, lambda: True))
        act()
        context.PlgMain.assert_called_once_with(10209)
        self.assertFalse(act.startup)
        # emergency-exit record written for the action
        self.assertTrue(os.path.exists(os.path.join(self.profile, TAG_PAR_LAACTT)))

    def test_exception_removes_lock_only_and_reraises(self):
        # the error path must delete ONLY the lock - the old
        # remover() also destroyed a pending stopsrv command and a li_dump
        for name in (context.TAG_PAR_STRARTF, lfm_service.ITD_FILE, "stopsrv"):
            with open(os.path.join(self.profile, name), "w") as f:
                f.write("x")
        # skip_fn=lambda: False — srv.skip would see the STRARTF file we
        # created for the lock-deletion assertion and return early.
        act = self._act(startup=False, event_min=0, args=(999, lambda: True), skip_fn=lambda: False)
        with mock.patch.object(
            context.PlgMain, "side_effect", RuntimeError("boom")
        ):
            with self.assertRaises(RuntimeError):
                act()
        # lock removed; stopsrv and li_dump survive
        self.assertFalse(os.path.exists(os.path.join(self.profile, context.TAG_PAR_STRARTF)))
        self.assertTrue(os.path.exists(os.path.join(self.profile, "stopsrv")))
        self.assertTrue(os.path.exists(os.path.join(self.profile, lfm_service.ITD_FILE)))
        # error notification + _errors_ log written
        self.assertTrue(any(
            c[0] == "Dialog.notification" and c[3] == xbmcgui.NOTIFICATION_ERROR
            for c in xbmcgui.dialog_calls
        ))
        self.assertTrue(os.path.exists(os.path.join(self.profile, lfm_service.error_file)))

    def test_plgmain_not_run_keeps_timer(self):
        # when PlgMain returns early (lock taken / lib missing),
        # the action must NOT reset its timer - the work is retried on the
        # next pass instead of being lost for a full period
        import time as _time
        # side_effect order: CAction.__init__ timer, __call__ due-check,
        # (PlgMain did not run -> no timer reset), post-run assertions
        with mock.patch.object(context.PlgMain, "last_run", False):
            with mock.patch.object(_time, "time", side_effect=[1000.0, 1000.0, 2000.0, 3000.0]):
                act = self._act(startup=False, event_min=0, args=(999, lambda: True))
                act()
        context.PlgMain.assert_called_once_with(10209)
        # timer NOT reset to the post-run time (2000.0): still the init value
        self.assertEqual(act.timer, 1000.0)
        # no LAACTT record either
        self.assertFalse(os.path.exists(os.path.join(self.profile, TAG_PAR_LAACTT)))


class TestSkipRemover(helpers.AddonTestCase):
    """skip() / remover(): STRARTF detection and service-file cleanup."""

    def test_skip_false_without_file(self):
        self.assertFalse(srv.skip())

    def test_skip_true_with_strartf(self):
        with open(os.path.join(self.profile, context.TAG_PAR_STRARTF), "w") as f:
            f.write("x")
        self.assertTrue(srv.skip())

    def test_remover_deletes_service_files(self):
        for name in (context.TAG_PAR_STRARTF, lfm_service.ITD_FILE, "stopsrv"):
            with open(os.path.join(self.profile, name), "w") as f:
                f.write("x")
        srv.remover()
        for name in (context.TAG_PAR_STRARTF, lfm_service.ITD_FILE, "stopsrv"):
            self.assertFalse(os.path.exists(os.path.join(self.profile, name)))


class TestService(helpers.AddonTestCase):
    """service(): status flags, notifications, SEC files, process pool."""

    def setUp(self):
        super().setUp()
        for target, attr, new in (
            (context, "PlgMain", mock.Mock()),
            (context, "wait", lambda t: None),
            (context.GUI, "Thrd", _SyncThrd),
        ):
            patcher = mock.patch.object(target, attr, new)
            self.addCleanup(patcher.stop)
            patcher.start()
        xbmc.Monitor._abort_after = 2

    def tearDown(self):
        xbmc.Monitor._reset()
        super().tearDown()

    def _notifications(self):
        return [c for c in xbmcgui.dialog_calls if c[0] == "Dialog.notification"]

    def test_service_defaults_stop_cleanly(self):
        srv.service(report=True)
        # status flags flipped to 'stopped'
        self.assertEqual(xbmcaddon._settings.get("srvstatusv"), "false")
        self.assertEqual(
            xbmcaddon._settings.get("srvstatus"),
            context.addon.tlraw(srv.TAG_SET_STOP),
        )
        # start notification present; the END toast is suppressed when the
        # loop exits via monitor abort - Kodi shutdown case
        texts = [c[2] for c in self._notifications()]
        self.assertIn(srv.MSG_START, texts)
        self.assertNotIn(srv.MSG_END, texts)
        # backup runs on startup (BKUPSTARTUP default True); shadowupd also
        # starts (STARTUPSHAD default True) - per-action threads run every
        # due action in the first iteration; sync/watchsync are gated by
        # their timers/args, and the queue action skips itself while the
        # queue is empty (no guard, no lock write)
        ids = [c.args[0] for c in context.PlgMain.call_args_list]
        self.assertEqual(ids, [10209, 10201])

    def test_the_queue_action_runs_only_when_there_is_work(self):
        from resources.lib.services import pending_tasks
        pending_tasks.enqueue({'kind': 'update', 'path': ''})

        srv.service(report=True)

        ids = [c.args[0] for c in context.PlgMain.call_args_list]
        self.assertIn(10218, ids)

    def test_service_stuck_lfm_shutdown_bounded(self):
        # Regression: a worker stuck on a dialog/stalled player
        # must not block service exit forever; now the wait is bounded.
        class _StuckThrd:
            def __init__(self, t, *args):
                self._alive = True
            def is_alive(self):
                return True  # never finishes

        self.set_setting("uselfm", True)
        with mock.patch.object(context.GUI, "Thrd", _StuckThrd):
            waits = {"n": 0}
            def count_wait(t):
                waits["n"] += 1
            with mock.patch.object(context, "wait", count_wait):
                srv.service(report=False)  # must terminate, not hang
        # bounded: LFM wait <= 31 + each due action-thread wait <= 61
        # (backup + shadowupd are due on startup with default settings)
        self.assertLessEqual(waits["n"], 31 + 2 * 61)
        # status still cleared
        self.assertEqual(xbmcaddon._settings.get("srvstatusv"), "false")

    def test_service_runs_all_processes(self):
        # per-action threads - every due action runs in the
        # FIRST loop iteration (the old single-slot pool rotated one per
        # ~10s pass); with zero timers they re-run on every pass
        self.set_setting("bkupstartup", False)
        self.set_setting("bkuptime", 0)
        self.set_setting("acsstkn", True)
        self.set_setting("autosynctime", 0)
        self.set_setting("autosync", True)
        self.set_setting("autows", True)
        self.set_setting("startupshad", False)
        self.set_setting("autime", 0)
        with mock.patch.object(xbmc.Monitor, "_abort_after", 4):
            srv.service(report=False)
        ids = [c.args[0] for c in context.PlgMain.call_args_list]
        # the due actions run - and re-run on subsequent passes (timers=0).
        # The statuses are the second half of the library sync, so the service
        # does not start a status action of its own.
        for act_id in (10209, 10213, 10201):
            self.assertIn(act_id, ids, f'action {act_id} never ran')
        self.assertNotIn(10214, ids,
                         'the statuses run inside the library sync, not beside it')
        self.assertGreaterEqual(len(ids), 8)  # at least two passes each

    def test_service_disabled_by_setting(self):
        self.set_setting("usesrv", False)
        srv.service(report=True)
        # early exits must clear a stale srvstatusv='true'
        # (a hard service death must not brick the Start/Stop settings buttons)
        self.assertEqual(xbmcaddon._settings.get("srvstatusv"), "false")
        self.assertEqual(self._notifications(), [])
        context.PlgMain.assert_not_called()

    def test_service_nos_file_disables(self):
        with open(os.path.join(self.profile, "nos"), "w") as f:
            f.write("x")
        srv.service(report=True)
        self.assertEqual(self._notifications(), [])
        context.PlgMain.assert_not_called()

    def test_service_stopsrv_file_terminates(self):
        # a stopsrv created BEFORE the service start is now
        # honoured (the old startup remover() silently ate it); here it is
        # created while the loop runs - the backup process creates it.
        def create_stopsrv(act_id):
            with open(os.path.join(self.profile, "stopsrv"), "w") as f:
                f.write("x")

        with mock.patch.object(context.PlgMain, "side_effect", create_stopsrv):
            srv.service(report=True)
        # stopsrv consumed and deleted
        self.assertFalse(os.path.exists(os.path.join(self.profile, "stopsrv")))
        # backup ran, then the loop terminated on the stopsrv file
        self.assertTrue(any(c.args == (10209,) for c in context.PlgMain.call_args_list))
        # end status + notification still emitted
        self.assertEqual(xbmcaddon._settings.get("srvstatusv"), "false")
        texts = [c[2] for c in self._notifications()]
        self.assertIn(srv.MSG_END, texts)

    def test_service_stopsrv_before_start_not_eaten(self):
        # Regression: "create stopsrv, restart Kodi" must work -
        # the old remover() at service start deleted the file and the
        # service started anyway.
        with open(os.path.join(self.profile, "stopsrv"), "w") as f:
            f.write("x")
        srv.service(report=True)
        context.PlgMain.assert_not_called()
        self.assertFalse(os.path.exists(os.path.join(self.profile, "stopsrv")))
        self.assertEqual(xbmcaddon._settings.get("srvstatusv"), "false")

    def test_service_bckupex_backup_and_exit(self):
        with open(os.path.join(self.profile, "bckupex"), "w") as f:
            f.write("x")
        srv.service(report=True)
        # bckupex consumed
        self.assertFalse(os.path.exists(os.path.join(self.profile, "bckupex")))
        # backup runs on startup (BKUPSTARTUP forced True), then _terminate
        # breaks the loop after the first iteration
        context.PlgMain.assert_called_once_with(10209)
        self.assertEqual(xbmcaddon._settings.get("srvstatusv"), "false")

    def test_service_nocln_skips_remover(self):
        strartf = os.path.join(self.profile, context.TAG_PAR_STRARTF)
        with open(strartf, "w") as f:
            f.write("x")
        with open(os.path.join(self.profile, "nocln"), "w") as f:
            f.write("x")
        srv.service(report=True)
        # nocln consumed; STRARTF survives (remover skipped)
        self.assertFalse(os.path.exists(os.path.join(self.profile, "nocln")))
        self.assertTrue(os.path.exists(strartf))

    def test_service_removes_strartf_by_default(self):
        strartf = os.path.join(self.profile, context.TAG_PAR_STRARTF)
        with open(strartf, "w") as f:
            f.write("x")
        srv.service(report=True)
        self.assertFalse(os.path.exists(strartf))


if __name__ == "__main__":
    unittest.main()