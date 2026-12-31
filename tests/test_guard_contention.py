# tests/test_guard_contention.py
"""Startup-guard contention must not degrade into a 10s thrash.

the service starts four background actions
at once, one wins the guard, the losers logged "PlgMain did not run" and - with
`startup` still armed - were respawned on every service tick (10s), spamming
the log and stealing the guard back from manual menu actions, which then failed
with "Зафиксирован процесс синхронизации".
"""
from __future__ import annotations

import os
import time as _time
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import context_ex
import resources.lib.services.srv as srv
from resources.lib.constants import TAG_PAR_LAACTT


class GuardContentionCase(helpers.AddonTestCase):
    def _holder(self):
        holder = object.__new__(context_ex.PlgMain)
        self.assertTrue(holder._acquire_startup_guard())
        self.addCleanup(holder._release_startup_guard)
        return holder

    def _waiter(self, background):
        waiter = object.__new__(context_ex.PlgMain)
        waiter.lock_owner_token = ''
        waiter.background = background
        return waiter

    def test_manual_action_waits_out_a_busy_guard(self):
        holder = self._holder()
        waiter = self._waiter(background=False)
        calls = []

        def fake_wait(_seconds):
            calls.append(_seconds)
            if len(calls) == 2:
                # the background action finishes mid-wait
                holder._release_startup_guard()

        with mock.patch.object(context_ex, 'wait', fake_wait):
            with mock.patch.object(context_ex, 'errord') as error:
                result = waiter.started()
        self.assertTrue(result, 'manual action must get the guard after waiting')
        error.assert_not_called()
        self.assertEqual(calls, [context_ex.GUARD_WAIT_STEP] * 2)

    def test_background_action_refuses_without_waiting(self):
        self._holder()
        waiter = self._waiter(background=True)
        with mock.patch.object(context_ex, 'wait') as waiter_sleep:
            with mock.patch.object(context_ex, 'errord'):
                result = waiter.started()
        self.assertFalse(result)
        waiter_sleep.assert_not_called()

    def test_manual_action_opens_read_only_on_a_stuck_guard(self):
        # the report is tied to a real lock holder, so plant the lock files
        for name, body in ((context_ex.TAG_PAR_STRARTF, '0'),
                           (context_ex.TAG_PAR_STRARTF_OWNER, 'owner')):
            with open(os.path.join(self.profile, name), 'w',
                      encoding='utf-8') as stream:
                stream.write(body)
        self._holder()
        waiter = self._waiter(background=False)
        with mock.patch.object(context_ex, 'wait'):
            with mock.patch.object(context_ex, 'errord') as error:
                result = waiter.started()
        self.assertTrue(result, 'the menu must open while the library is busy')
        self.assertTrue(waiter.read_only)
        error.assert_not_called()

    def test_a_tagged_action_still_refuses_a_stuck_guard(self):
        # only the interactive menu opens read-only: a tagged action was
        # asked to do work and cannot do it without the guard
        for name, body in ((context_ex.TAG_PAR_STRARTF, '0'),
                           (context_ex.TAG_PAR_STRARTF_OWNER, 'owner')):
            with open(os.path.join(self.profile, name), 'w',
                      encoding='utf-8') as stream:
                stream.write(body)
        self._holder()
        waiter = self._waiter(background=False)
        with mock.patch.object(context_ex, 'wait'):
            with mock.patch.object(context_ex, 'errord') as error:
                result = waiter.started(action=context_ex.TAG_ACT_SYNC)
        self.assertFalse(result)
        self.assertFalse(getattr(waiter, 'read_only', False))
        error.assert_called_once_with(context_ex.TAG_ERR_LOCK, context_ex.Empty)


class StartupThrashCase(helpers.AddonTestCase):
    """A lost startup-guard race must retry soon, but not forever."""

    def _losing_action(self, event_min=10):
        act = srv.CAction(10213, True, lambda: False, lambda: event_min, 'sync')
        # last_run must be set on the stand-in itself: patching the real
        # class is shadowed once PlgMain is replaced in srv.context
        plg = mock.Mock(last_run=False)
        # the service loop is what calls an action; drive it directly
        act.timer = 0.0
        return act, plg

    def _tick(self, act, plg, now):
        """One service-loop tick at wall-clock `now`."""
        with mock.patch.object(_time, 'time', return_value=now):
            with mock.patch.object(srv.context, 'PlgMain', plg):
                act()
        return plg.call_count

    def _due_in(self, act, now):
        return act.race_due_at - now

    def test_lost_race_disarms_startup_so_it_does_not_retry_every_tick(self):
        act, plg = self._losing_action()
        self.assertTrue(act.startup)
        self._tick(act, plg, 1000.0)
        self.assertEqual(plg.call_count, 1)
        self.assertFalse(act.startup,
                         'a lost guard race must not stay armed for the '
                         'next 10s tick')
        # and the loss is not recorded as work done
        self.assertFalse(os.path.exists(os.path.join(self.profile,
                                                     TAG_PAR_LAACTT)))

    def test_lost_race_does_not_disturb_the_action_cadence(self):
        # `timer` is the action's own interval and the did-not-run contract
        # requires it to stay untouched: the retry is tracked separately
        act, plg = self._losing_action(event_min=10)
        act.timer = 500.0
        self._tick(act, plg, 1000.0)
        self.assertEqual(act.timer, 500.0)
        self.assertAlmostEqual(self._due_in(act, 1000.0), act.RACE_RETRY_SEC,
                               places=3)

    def test_race_retries_are_bounded(self):
        act, plg = self._losing_action(event_min=10)
        interval = act.event_time() * 60
        now = 1000.0
        for expected in range(1, act.MAX_RACE_LOSSES + 1):
            now += act.RACE_RETRY_SEC
            self._tick(act, plg, now)
            self.assertEqual(act.race_losses, expected)
            self.assertAlmostEqual(self._due_in(act, now), act.RACE_RETRY_SEC,
                                   places=3)
        # past the cap the short retry stops being scheduled: the action is
        # simply due again and stays on its plain interval
        now += interval
        self._tick(act, plg, now)
        self.assertEqual(act.race_losses, act.MAX_RACE_LOSSES + 1)
        self.assertFalse(act.startup)

    def test_a_completed_run_clears_the_race_counter(self):
        act, plg = self._losing_action()
        self._tick(act, plg, 1000.0)
        self.assertEqual(act.race_losses, 1)
        plg.last_run = True
        self._tick(act, plg, 1000.0 + act.RACE_RETRY_SEC)
        self.assertEqual(act.race_losses, 0)
