# tests/test_sync_request_debounce.py
"""A library change is a sync REQUEST, answered once after a quiet window.

Adding a series season by season must not start a sync per season: ten seasons
would be ten runs, each took the cloud lock and wrote the index, and the next add
kept meeting the lock of the previous run.  The completed action now leaves a
marker in the profile; the service's sync action runs when the marker has been
sitting for the quiet window, and the request is answered only by a run that
FINISHED - a run refused the cloud lock must leave the change pending.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import time
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.repositories.dos as DOS
import resources.lib.services.srv as srv
from resources.lib.constants import (TAG_PAR_SYNCDONE_FILE,
                                     TAG_PAR_SYNCREQ_FILE)
from resources.lib.kodi.un import addon


def _write(path_name: str, value: float) -> None:
    DOS.file(path_name, addon.profile, str(value), f_rew=True)


def _write_request(age: float) -> None:
    """The marker as a completed action leaves it, `age` seconds old."""
    _write(TAG_PAR_SYNCREQ_FILE, time.time() - age)


def _finish_run(age: float = 0.0) -> None:
    """What a run that reached its end leaves (see DbxSync._mark_sync_done)."""
    _write(TAG_PAR_SYNCDONE_FILE, time.time() - age)


class SyncRequestCase(helpers.AddonTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.set_setting('autosync', True)
        patcher = mock.patch.object(srv, 'provider_authorized', return_value=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_no_request_is_not_a_request(self):
        self.assertFalse(srv.sync_requested())

    def test_a_fresh_request_waits_for_the_quiet_window(self):
        _write_request(srv.SYNC_REQUEST_QUIET_SEC / 2)
        self.assertFalse(srv.sync_requested())

    def test_a_quiet_request_asks_for_the_run(self):
        _write_request(srv.SYNC_REQUEST_QUIET_SEC + 5)
        self.assertTrue(srv.sync_requested())

    def test_a_finished_run_serves_the_request(self):
        _write_request(srv.SYNC_REQUEST_QUIET_SEC + 50)
        _finish_run()
        self.assertFalse(srv.sync_requested())

    def test_a_refused_run_leaves_the_request_pending(self):
        # the run started (the action stamps itself as run) but the cloud lock
        # was held: nothing was sent, so the change is still waiting
        _write_request(srv.SYNC_REQUEST_QUIET_SEC + 5)
        self.assertTrue(srv.sync_requested())

    def test_a_request_after_a_finished_run_asks_again(self):
        _finish_run(age=100)
        _write_request(srv.SYNC_REQUEST_QUIET_SEC + 5)
        self.assertTrue(srv.sync_requested())

    def test_a_corrupt_marker_does_not_run_the_sync_forever(self):
        DOS.file(TAG_PAR_SYNCREQ_FILE, addon.profile, 'not a time', f_rew=True)
        self.assertFalse(srv.sync_requested())

    def test_a_corrupt_finish_stamp_is_not_a_finished_run(self):
        _write_request(srv.SYNC_REQUEST_QUIET_SEC + 5)
        DOS.file(TAG_PAR_SYNCDONE_FILE, addon.profile, 'garbage', f_rew=True)
        self.assertTrue(srv.sync_requested())

    def test_autosync_off_is_not_a_request(self):
        _write_request(srv.SYNC_REQUEST_QUIET_SEC + 5)
        self.set_setting('autosync', False)
        self.assertFalse(srv.sync_requested())

    def test_no_provider_means_no_request(self):
        _write_request(srv.SYNC_REQUEST_QUIET_SEC + 5)
        with mock.patch.object(srv, 'provider_authorized', return_value=False):
            self.assertFalse(srv.sync_requested())


class SyncDoneStampCase(helpers.AddonTestCase):
    """`sync()` writes the finish stamp only when the run reached its end."""

    def setUp(self) -> None:
        super().setUp()
        self.set_setting('autosync', True)
        patcher = mock.patch.object(srv, 'provider_authorized', return_value=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _sync(self):
        import resources.lib.services.sync as sync_mod
        canned = '#'.join('m%d' % i for i in range(24))
        with mock.patch.object(sync_mod, 'tl', return_value=canned):
            obj = sync_mod.DbxSync.__new__(sync_mod.DbxSync)
        obj.progress = None
        obj.progress_show_always = False
        obj._set_progress = mock.Mock()
        obj.dbx = mock.Mock()
        return obj, sync_mod

    def _done(self):
        raw = DOS.file(TAG_PAR_SYNCDONE_FILE, addon.profile, f_type='r')
        return float(raw) if isinstance(raw, str) else 0.0

    def test_a_connect_failure_writes_nothing(self):
        obj, sync_mod = self._sync()
        obj._connect = mock.Mock(return_value=False)
        obj._cleanup_transport = mock.Mock()
        self.assertEqual(obj.sync(), -1)
        self.assertEqual(self._done(), 0.0)

    def test_a_refused_run_replays_the_request_one_window_later(self):
        # nothing was sent, so the change is still waiting; the marker moves
        # forward so the next attempt is one quiet window away, not every tick
        _write_request(120)
        before = DOS.file(TAG_PAR_SYNCREQ_FILE, addon.profile, f_type='r')
        obj, sync_mod = self._sync()
        obj._connect = mock.Mock(return_value=True)
        obj._sync_lock = mock.Mock(return_value=False)
        obj._disconnect = mock.Mock()
        self.assertEqual(obj.sync(), -2)
        after = DOS.file(TAG_PAR_SYNCREQ_FILE, addon.profile, f_type='r')
        self.assertGreater(float(after), float(before))
        self.assertFalse(srv.sync_requested())          # the window restarted
        self.assertTrue(srv.sync_requested(now=time.time() + 61))

    def test_a_timer_run_without_a_request_writes_no_marker(self):
        obj, sync_mod = self._sync()
        obj._connect = mock.Mock(return_value=False)
        obj._cleanup_transport = mock.Mock()
        self.assertEqual(obj.sync(), -1)
        self.assertFalse(isinstance(
            DOS.file(TAG_PAR_SYNCREQ_FILE, addon.profile, f_type='r'), str))

    def test_a_refused_cloud_lock_writes_nothing(self):
        obj, sync_mod = self._sync()
        obj._connect = mock.Mock(return_value=True)
        obj._sync_lock = mock.Mock(return_value=False)
        obj._disconnect = mock.Mock()
        self.assertEqual(obj.sync(), -2)
        self.assertEqual(self._done(), 0.0)

    def test_a_completed_run_writes_the_stamp(self):
        obj, sync_mod = self._sync()
        obj._connect = mock.Mock(return_value=True)
        obj._sync_lock = mock.Mock(return_value=True)
        obj._recover_local_tree = mock.Mock()
        obj._recover_remote_tree = mock.Mock()
        obj._reconcile_files = mock.Mock(return_value=0)
        obj._nosync_progress_steps = mock.Mock()
        obj._disconnect = mock.Mock()
        self.assertEqual(obj.sync(), 0)
        self.assertGreater(self._done(), 0.0)


class PendingActionCase(helpers.AddonTestCase):
    """CAction runs as soon as a request is pending, not on the cadence."""

    def _action(self, pending):
        action = srv.CAction(
            10213, False, lambda: False, lambda: 10, 'probe',
            pending=pending,
        )
        action.timer = time.time()  # the ten-minute cadence is not due
        return action

    def test_a_pending_request_makes_the_action_due(self):
        self.assertTrue(self._action(lambda: True).is_due())

    def test_no_pending_request_keeps_the_cadence(self):
        self.assertFalse(self._action(lambda: False).is_due())

    def test_an_action_without_the_hook_keeps_the_cadence(self):
        action = srv.CAction(10213, False, lambda: False, lambda: 10, 'probe')
        action.timer = time.time()
        self.assertFalse(action.is_due())

    def test_a_disabled_action_never_runs(self):
        action = self._action(lambda: True)
        action.disabled = True
        self.assertFalse(action.is_due())

    def test_a_scheduled_retry_is_not_polled_every_tick(self):
        action = self._action(lambda: True)
        action.race_due_at = time.time() + 20  # a lost guard race
        self.assertFalse(action.is_due())
        self.assertTrue(action.is_due(now=time.time() + 21))

    def test_the_cadence_still_wins_when_due(self):
        action = self._action(lambda: False)
        action.timer = time.time() - 11 * 60
        self.assertTrue(action.is_due())
