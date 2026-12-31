# tests/test_set_info_steps_per_show.py
"""The apply phase must step the bar per show, not per record.

The update check is quiet for two reasons: it steps once per show, and it does
not write to the video library, so Kodi does not announce a change for every
item. The apply phase must not step once per record - 792 records would be 792 steps, and every step is a repaint of the window the user
is looking at. Stepping per show makes the bar move in chunks of the same size
and repaints as many times as the run has shows.

The budget must stay the same: the chunks add up to the records, so the bar
still reaches 100% at the end.
Run with: python tests/run_all.py
"""

from __future__ import annotations

from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.sync as sync_mod


def _obj():
    obj = object.__new__(sync_mod.DbxSync)
    steps = []
    obj._progress_step = lambda msg='', blank=False, count=1: steps.append((blank, count))
    obj._calc_progress_steps = mock.Mock()
    obj.prog_msgs = [''] * 20
    obj.cmd_set_mov = 'SetMovieDetails resume %s %s %s'
    obj.cmd_set_movw = 'SetMovieDetails playcount %s %s'
    obj.cmd_set_tvs = 'SetEpisodeDetails resume %s %s %s'
    obj.cmd_set_tvsw = 'SetEpisodeDetails playcount %s %s'
    return obj, steps


def _recs(show, count):
    return [{'file': f'{show}/ep.{i}.strm', 'watched': 1,
             'position': 0, 'total': 0} for i in range(count)]


class StepPerShowCase(helpers.AddonTestCase):

    def _run(self, records):
        obj, steps = _obj()
        with mock.patch.object(sync_mod, '_execute_mutation', return_value=True):
            with mock.patch.object(sync_mod, 'wait'):
                self.assertTrue(obj._set_info(records, is_movie=False,
                                             skip_equal=True, index={}, sem={}))
        return steps

    def test_three_shows_are_three_steps(self):
        records = _recs('the.rookie', 5) + _recs('walker', 4) + _recs('kaos', 3)
        steps = self._run(records)
        # the first step is the phase message (blank), the rest are the shows
        paint = [c for blank, c in steps if not blank]
        self.assertEqual(paint, [5, 4, 3], f'steps: {steps}')
        self.assertEqual(sum(paint), len(records), 'the bar budget changed')

    def test_a_run_of_a_thousand_records_in_seventy_five_shows_repaints_seventy_five_times(self):
        # The measure: the library of the owner box holds 75 shows.
        shows = [f'show.{i}' for i in range(75)]
        records = [r for show in shows for r in _recs(show, 13)]
        steps = self._run(records)
        paint = [c for blank, c in steps if not blank]
        self.assertEqual(len(paint), 75, f'{len(paint)} repaints for 75 shows')
        self.assertEqual(sum(paint), len(records), 'the bar budget changed')

    def test_a_show_split_in_the_order_costs_one_step_per_run(self):
        # The records arrive in the order of the scan; if a show is not a run of
        # neighbours, the bar cannot know the show is the same and the step is
        # paid per run, not per record.
        records = _recs('the.rookie', 2) + _recs('kaos', 1) + _recs('the.rookie', 2)
        paint = [c for blank, c in self._run(records) if not blank]
        self.assertEqual(paint, [2, 1, 2])

    def test_skipped_records_are_still_paid_into_the_bar(self):
        # A record with no row in this box is not applied, but its share of the
        # bar was budgeted for it - the bar must not stop short of 100%.
        records = _recs('the.rookie', 3) + _recs('walker', 2)
        steps = self._run(records)
        paint = [c for blank, c in steps if not blank]
        self.assertEqual(sum(paint), 5, f'steps: {steps}')

    def test_the_phase_message_is_still_the_first_step(self):
        obj, steps = _obj()
        with mock.patch.object(sync_mod, '_execute_mutation', return_value=True):
            with mock.patch.object(sync_mod, 'wait'):
                obj._set_info(_recs('the.rookie', 2), is_movie=False,
                              skip_equal=True, index={}, sem={})
        self.assertTrue(steps[0][0], 'the phase message must be a blank step')


if __name__ == '__main__':
    import unittest
    unittest.main()
