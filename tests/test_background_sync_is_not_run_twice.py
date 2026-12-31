# tests/test_background_sync_is_not_run_twice.py
"""A sync a change runs in a thread must not be run again by the service.

a source added at 00:51:19 started the sync in
the `atl-sync` thread so the addon could give the lock back, and that thread
stamped nothing. The service's sync action fired on its own timer 60-70 seconds
later and ran the same sync a second time, finding nothing to transfer. The
cooldown was consulted for the lost-race case only, so on the normal cadence
there was nothing to compare the stamp against.

The rule that separates the two runs is the stamp this action wrote for itself:
a stamp newer than it is another path's work.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import time as _time
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import context_ex
from resources.lib.constants import TAG_ACT_SYNC
import resources.lib.services.srv as srv


class _InlineThread:
    """Run the thread body inline: the stamp has to be checked in this test."""

    def __init__(self, target=None, name='', **kwargs):
        self._target = target

    def start(self) -> None:
        self._target()


class BackgroundSyncCase(helpers.AddonTestCase):

    def test_the_background_sync_stamps_the_action_it_ran(self):
        obj = object.__new__(context_ex.PlgMain)
        obj.act_sync = mock.Mock()
        obj.flush_scans = mock.Mock()
        with mock.patch.object(context_ex.threading, 'Thread', _InlineThread), \
             mock.patch.object(context_ex, 'EmgrControl') as emgr:
            obj._sync_in_background()
        emgr.return_value.set_laactt.assert_called_once_with(TAG_ACT_SYNC)

    def test_the_stamp_is_written_before_the_scans_are_flushed(self):
        # The stamp is what the service compares against; a flush that happens
        # first is not a problem, but a run that stamped after its scans left the
        # window between the sync and the flush open for the timer to fire.
        order = []
        obj = object.__new__(context_ex.PlgMain)
        obj.act_sync = mock.Mock(side_effect=lambda **kw: order.append('sync'))
        obj.flush_scans = mock.Mock(side_effect=lambda: order.append('flush'))
        emgr = mock.Mock()
        emgr.return_value.set_laactt.side_effect = lambda act: order.append('stamp')
        with mock.patch.object(context_ex.threading, 'Thread', _InlineThread), \
             mock.patch.object(context_ex, 'EmgrControl', emgr):
            obj._sync_in_background()
        self.assertEqual(order, ['sync', 'stamp', 'flush'])


class CadenceRunCase(helpers.AddonTestCase):

    def _action(self):
        act = srv.CAction(TAG_ACT_SYNC, False, lambda: False, lambda: 10, 'sync')
        # the interval has already elapsed: this tick is the normal cadence,
        # not a race retry
        act.timer = 400.0
        return act

    def _tick(self, act, plg, now, session_start=900.0) -> int:
        with mock.patch.object(_time, 'time', return_value=now):
            with mock.patch.object(srv, '_service_started_at', session_start):
                with mock.patch.object(srv.context, 'PlgMain', plg):
                    act()
        return plg.call_count

    def test_the_cadence_run_is_skipped_when_another_path_stamped(self):
        act = self._action()
        plg = mock.Mock(last_run=True)
        self._tick(act, plg, 1000.0)
        self.assertEqual(plg.call_count, 1, 'the action must run on its cadence')

        # the thread a change spawns did the same work after this action's run
        with mock.patch.object(_time, 'time', return_value=1040.0):
            srv.context.EmgrControl().set_laactt(TAG_ACT_SYNC)

        self._tick(act, plg, 1600.0)
        self.assertEqual(plg.call_count, 1, 'the same sync must not run twice')

    def test_the_cadence_run_still_happens_after_the_action_s_own_stamp(self):
        # The stamp the action wrote for itself is its own work, not another
        # path's: without the strict comparison every cadence run would read the
        # previous one as somebody else having done it.
        act = self._action()
        plg = mock.Mock(last_run=True)
        self._tick(act, plg, 1000.0)
        self._tick(act, plg, 1600.0)
        self.assertEqual(plg.call_count, 2, 'the cadence run must still happen')

    def test_an_explicit_run_bypasses_the_check(self):
        act = self._action()
        act.force = True
        plg = mock.Mock(last_run=True)
        self._tick(act, plg, 1000.0)
        with mock.patch.object(_time, 'time', return_value=1040.0):
            srv.context.EmgrControl().set_laactt(TAG_ACT_SYNC)
        self._tick(act, plg, 1600.0)
        self.assertEqual(plg.call_count, 2)
