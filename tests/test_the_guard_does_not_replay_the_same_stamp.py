# tests/test_the_guard_does_not_replay_the_same_stamp.py
"""Another path's work is acknowledged once, not on every tick.

a source added at 19:22:52 ran the sync
in a thread, that thread stamped action 10213 at 19:24:28, and the service
acknowledged it at 19:29:14 - correctly.  The same stamp was then read as fresh
work at 19:39:14, 19:49:15 and 19:59:15 with nothing done in between, because the
guard moved only `timer` and left `stamped_at` where it was.  The sync action was
skipped forever.

The acknowledgement has to consume the stamp: the next tick is owed only when
somebody stamps after the acknowledgement.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import time as _time
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib.constants import TAG_ACT_SYNC
import resources.lib.services.srv as srv


class ReplayCase(helpers.AddonTestCase):

    def _action(self):
        act = srv.CAction(TAG_ACT_SYNC, False, lambda: False, lambda: 10, 'sync')
        # the interval has already elapsed: this tick is the normal cadence
        act.timer = 400.0
        return act

    def _tick(self, act, plg, now, session_start=900.0) -> int:
        with mock.patch.object(_time, 'time', return_value=now):
            with mock.patch.object(srv, '_service_started_at', session_start):
                with mock.patch.object(srv.context, 'PlgMain', plg):
                    act()
        return plg.call_count

    def test_the_same_stamp_is_acknowledged_once(self):
        act = self._action()
        plg = mock.Mock(last_run=True)
        self._tick(act, plg, 1000.0)
        self.assertEqual(plg.call_count, 1, 'the action must run on its cadence')

        # another path did this action's work after its own run
        with mock.patch.object(_time, 'time', return_value=1040.0):
            srv.context.EmgrControl().set_laactt(TAG_ACT_SYNC)

        self._tick(act, plg, 1600.0)
        self.assertEqual(plg.call_count, 1, 'the work done by another path is skipped')

        # nothing happened since: the acknowledged stamp is not work owed again
        self._tick(act, plg, 2200.0)
        self.assertEqual(plg.call_count, 2, 'the action must come back on its cadence')

    def test_a_new_stamp_is_still_acknowledged(self):
        # consuming the stamp must not weaken the rule: fresh work by another
        # path is still a run this action does not owe
        act = self._action()
        plg = mock.Mock(last_run=True)
        self._tick(act, plg, 1000.0)

        with mock.patch.object(_time, 'time', return_value=1040.0):
            srv.context.EmgrControl().set_laactt(TAG_ACT_SYNC)
        self._tick(act, plg, 1600.0)
        self.assertEqual(plg.call_count, 1)

        with mock.patch.object(_time, 'time', return_value=1900.0):
            srv.context.EmgrControl().set_laactt(TAG_ACT_SYNC)
        self._tick(act, plg, 2200.0)
        self.assertEqual(plg.call_count, 1, 'the second run by another path is skipped too')

        # and after that fresh work is consumed, the cadence run comes back
        self._tick(act, plg, 3100.0)
        self.assertEqual(plg.call_count, 2)
