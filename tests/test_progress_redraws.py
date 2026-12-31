# tests/test_progress_redraws.py
"""A live bar must move, but it must not repaint the window per record.

the watched sync applied 958 records and the user
watched the add-on tiles blink for the whole run.  The apply phase steps the bar
once per record and the write interval is 0.05 s, so a "live" bar - the one the
user started himself - was redrawn 20 times a second.  Every redraw repaints the
window the user is looking at, so the bar was a strobe light, not a progress bar.
Run with: python tests/run_all.py
"""

from __future__ import annotations

from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmcgui
from resources.lib.kodi.progress import CProgress


def _clock(start: float, step: float):
    state = [start]

    def now() -> float:
        value = state[0]
        state[0] += step
        return value

    return now


def _redraws(kind: str) -> list:
    return [c for c in xbmcgui.dialog_calls if c[0] == f'{kind}.update']


class LiveBarCase(helpers.AddonTestCase):
    def test_a_live_bar_is_not_repainted_for_every_record_of_a_long_run(self):
        # The real apply phase: 958 records, 0.05 s of pause after each write.
        p = CProgress(1000, bg=True, live=True)
        with mock.patch('time.time', new=_clock(1000.0, 0.05)):
            p.show('Sync')
            for i in range(1, 959):
                p.step(f'record {i}', 1)
            redraws = len(_redraws('DialogProgressBG'))
        self.assertLess(redraws, 95,
                        f'the live bar repainted {redraws} times for 958 records')
        # and it still moved: the user has to see that the run is alive
        self.assertGreater(redraws, 10,
                           'the live bar stopped moving - it showed nothing')

    def test_the_live_rate_is_one_redraw_a_second_not_one_per_step(self):
        self.assertGreater(CProgress.LIVE_UPDATE_INTERVAL, 0.0,
                           'a live bar with no floor is the strobe again')
        p = CProgress(1000, bg=True, live=True)
        with mock.patch('time.time', new=_clock(1000.0, 1.0)):
            p.show('Sync')
            for i in range(1, 12):
                p.step(f'record {i}', 1)
            redraws = len(_redraws('DialogProgressBG'))
        # one paint per simulated second plus the first one
        self.assertLessEqual(redraws, 13)

    def test_an_update_that_shows_nothing_new_does_not_repaint_the_window(self):
        # The same percent and the same message are not a reason to repaint:
        # a nominal step (blank=True) draws the picture the user already has,
        # and the window is the window he is looking at.
        p = CProgress(100, bg=True, live=True)
        with mock.patch('time.time', new=_clock(1000.0, 2.0)):
            p.show('Sync')
            p.update(30, 'Applying statuses')   # paint
            p.update(30, 'Applying statuses')   # same picture - no repaint
            p.update(31, 'Applying statuses')   # changed - paint
            self.assertEqual(len(_redraws('DialogProgressBG')), 3)

    def test_the_end_of_the_run_always_reaches_the_screen(self):
        p = CProgress(100, bg=True, live=True)
        with mock.patch('time.time', new=_clock(1000.0, 0.01)):
            p.show('Sync')
            p.step('start', 1)     # inside the interval: no repaint
            p.step('end', 99)      # 100% is never throttled
            redraws = _redraws('DialogProgressBG')
            self.assertEqual(len(redraws), 2)
            self.assertEqual(redraws[-1][1], 100)

    def test_an_automatic_run_keeps_the_slower_background_rate(self):
        # Nobody is watching an automatic run, so its bar stays on the
        # couple-of-seconds interval; only the bar the user started moves faster.
        p = CProgress(100, bg=True)
        with mock.patch('time.time', new=_clock(1000.0, 0.5)):
            p.show('Sync')
            for i in range(1, 11):
                p.step(f'file {i}', 1)
            self.assertLessEqual(len(_redraws('DialogProgressBG')), 6)

    def test_a_modal_bar_is_still_limited_to_half_a_second(self):
        p = CProgress(100, bg=False, throttle=True)
        with mock.patch('time.time', new=_clock(1000.0, 0.1)):
            p.show('Delete')
            for i in range(1, 21):
                p.step(f'file {i}', 1)
            self.assertLess(len(_redraws('DialogProgress')), 10,
                            'the modal bar was redrawn for every deleted file')


if __name__ == '__main__':
    import unittest
    unittest.main()
