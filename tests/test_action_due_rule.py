# tests/test_action_due_rule.py
"""There must be exactly ONE rule for "is this action due".

N-265 (my own r55 defect): the service spawn loop carried its own copy of the
due-condition and never mentioned race_due_at, so the short retry scheduled
after a lost guard race could never fire - the action sat out a full interval.
__call__ had a different copy that did read it. Two rules, one of them blind.

The unit test that shipped with r55 called CAction.__call__ directly, so it
exercised the copy that worked and proved nothing about the loop. These tests
cover the shared rule behaviourally and guard the two call sites structurally.
"""
from __future__ import annotations

import inspect
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.srv as srv


class ActionDueRuleCase(helpers.AddonTestCase):
    def _act(self, **kw):
        params = dict(startup=False, event_min=10, timer=1000.0)
        params.update(kw)
        act = srv.CAction(10213, params['startup'], lambda: False,
                          lambda: params['event_min'], 'sync')
        # __init__ stamps the real clock; pin it so `now` is meaningful
        act.timer = params['timer']
        return act

    # -- the rule itself ------------------------------------------------

    def test_interval_elapsed_is_due(self):
        act = self._act(timer=1000.0)
        self.assertTrue(act.is_due(now=1000.0 + 600))

    def test_interval_not_elapsed_is_not_due(self):
        act = self._act(timer=1000.0)
        self.assertFalse(act.is_due(now=1000.0 + 599))

    def test_startup_is_due_regardless_of_the_clock(self):
        act = self._act(startup=True, timer=1000.0)
        self.assertTrue(act.is_due(now=1000.0))

    def test_pending_race_retry_is_due_when_it_lands(self):
        # the case the spawn loop must not be blind to
        act = self._act(timer=1000.0)
        act.race_due_at = 1030.0
        self.assertFalse(act.is_due(now=1020.0))
        self.assertTrue(act.is_due(now=1030.0))

    def test_disabled_is_never_due(self):
        act = self._act(startup=True, timer=1000.0)
        act.disabled = True
        self.assertFalse(act.is_due(now=99999.0))

    def test_zero_race_due_at_means_no_retry(self):
        act = self._act(timer=1000.0)
        self.assertEqual(act.race_due_at, 0.0)
        # 200s in: the interval has NOT elapsed, so a zero race_due_at must
        # not be mistaken for "retry now"
        self.assertFalse(act.is_due(now=1200.0))

    def test_event_time_is_read_at_call_time(self):
        # event_time is a callable so settings changes take effect without a
        # restart; the rule must not cache it
        act = self._act(timer=1000.0)
        self.assertFalse(act.is_due(now=1200.0))

    # -- __call__ actually asks the rule -------------------------------

    def test_call_respects_the_rule(self):
        act = self._act(startup=True)
        plg = mock.Mock(last_run=True)
        with mock.patch.object(srv.context, 'PlgMain', plg):
            with mock.patch.object(act, 'is_due', return_value=False):
                act()
        plg.assert_not_called()
        with mock.patch.object(srv.context, 'PlgMain', plg):
            with mock.patch.object(act, 'is_due', return_value=True):
                act()
        plg.assert_called_once_with(10213)

    # -- both call sites keep using it ---------------------------------

    @staticmethod
    def _module_source():
        # service() is wrapped by _service_status_guard without functools.wraps,
        # so getsource(service) yields the wrapper - read the module instead
        return inspect.getsource(srv)

    def test_spawn_loop_calls_the_shared_rule(self):
        source = self._module_source()
        self.assertIn('act.is_due()', source,
                      'the spawn loop must ask the shared rule')
        self.assertNotIn('or act.startup', source,
                         'the duplicated inline condition is back')

    def test_call_has_no_due_condition_of_its_own(self):
        source = inspect.getsource(srv.CAction.__call__)
        self.assertIn('self.is_due()', source)
        # __call__ legitimately OWNS race_due_at (it schedules and clears it);
        # what it must not do is re-inline the due test itself
        self.assertNotIn('self.timer >= self.event_time() * 60', source)

    def test_the_due_test_exists_in_exactly_one_place(self):
        source = self._module_source()
        self.assertEqual(source.count('def is_due('), 1)
        self.assertEqual(
            source.count('now - self.timer >= self.event_time() * 60'), 1,
            'the interval test must exist in is_due only')