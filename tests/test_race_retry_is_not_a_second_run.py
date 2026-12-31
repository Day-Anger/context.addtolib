# tests/test_race_retry_is_not_a_second_run.py
"""A guard-race retry must not redo the work the winner already did.

the service's sync action lost the
startup guard to the backup at 12:48:10.546 and scheduled the short retry. A
manual sync ran 12:48:34-12:48:46 and stamped this action, and the retry landed
at the next tick (12:48:50.548) - four seconds after the work was already done -
and ran the same sync a second time, finding nothing to transfer. The cooldown
was consulted on the startup branch only, so a loser had nothing to check
against: `startup` was already disarmed by the loss.

The rule that separates the two cases is the moment of the loss: a stamp newer
than it means somebody else did this action's work while the guard was held.
"""
from __future__ import annotations

import time as _time
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.srv as srv


class RaceRetryCase(helpers.AddonTestCase):
    def _action(self):
        act = srv.CAction(10213, True, lambda: False, lambda: 10, 'sync')
        # timer stays in the past on purpose: the retry must be owed by the race
        # rule, not by an interval that has already elapsed
        act.timer = 500.0
        return act

    def _tick(self, act, plg, now, session_start=900.0):
        with mock.patch.object(_time, 'time', return_value=now):
            with mock.patch.object(srv, '_service_started_at', session_start):
                with mock.patch.object(srv.context, 'PlgMain', plg):
                    act()
        return plg.call_count

    def _lost_race(self, act, plg):
        self._tick(act, plg, 1000.0)
        self.assertEqual(plg.call_count, 1, 'the startup run must be attempted')
        self.assertAlmostEqual(act.race_due_at - act.race_lost_at,
                               act.RACE_RETRY_SEC, places=3)
        return act.race_lost_at

    def test_retry_after_the_work_was_done_is_skipped(self):
        act = self._action()
        plg = mock.Mock(last_run=False)
        self._lost_race(act, plg)
        # the run that held the guard (or a manual run) did this action's work
        with mock.patch.object(_time, 'time', return_value=1015.0):
            srv.context.EmgrControl().set_laactt(10213)
        self._tick(act, plg, 1000.0 + act.RACE_RETRY_SEC)
        self.assertEqual(plg.call_count, 1, 'the retry must not redo the run')
        self.assertEqual(act.race_due_at, 0.0,
                         'a skipped retry must not be re-checked every tick')

    def test_retry_still_runs_when_the_work_was_not_done(self):
        act = self._action()
        plg = mock.Mock(last_run=False)
        self._lost_race(act, plg)
        # a stamp older than the loss is the PREVIOUS run, not this action's work:
        # the run the guard refused is still owed
        with mock.patch.object(_time, 'time', return_value=990.0):
            srv.context.EmgrControl().set_laactt(10213)
        self._tick(act, plg, 1000.0 + act.RACE_RETRY_SEC)
        self.assertEqual(plg.call_count, 2, 'the owed run must still happen')

    def test_a_stamp_of_a_previous_session_does_not_suppress_the_retry(self):
        act = self._action()
        plg = mock.Mock(last_run=False)
        self._lost_race(act, plg)
        with mock.patch.object(_time, 'time', return_value=1015.0):
            srv.context.EmgrControl().set_laactt(10213)
        # the service began after that stamp, so it is not this session's work
        self._tick(act, plg, 1030.0, session_start=1020.0)
        self.assertEqual(plg.call_count, 2)

    def test_an_explicit_run_bypasses_the_check(self):
        act = self._action()
        act.force = True
        plg = mock.Mock(last_run=False)
        self._lost_race(act, plg)
        with mock.patch.object(_time, 'time', return_value=1015.0):
            srv.context.EmgrControl().set_laactt(10213)
        self._tick(act, plg, 1000.0 + act.RACE_RETRY_SEC)
        self.assertEqual(plg.call_count, 2)

    def test_a_completed_run_forgets_the_moment_of_the_loss(self):
        act = self._action()
        plg = mock.Mock(last_run=True)
        self._tick(act, plg, 1000.0)
        self.assertEqual(act.race_lost_at, 0.0,
                         'a run that happened is not a lost race')
