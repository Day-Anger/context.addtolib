# tests/test_progress.py
"""Unit tests for resources/lib/kodi/progress.py (CProgress) and the
shared global-check progress budget.

global_update_check() owns len(shows)*100 points; each show must consume
exactly 100 or the bar stalls below 100% ("% go up, the circle never
fills"). A show with zero sources must not consume 0 - the shared bar
could never complete. Run with: python tests/run_all.py
"""

from __future__ import annotations

import os
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmcgui

from resources.lib.constants import TAG_PAR_TVSPACK_FILE
from resources.lib.kodi.progress import CProgress
from resources.lib.models.ctvsobj import TVS


class TestCProgress(helpers.AddonTestCase):
    def test_bg_uses_dialogprogressbg(self):
        p = CProgress(100, bg=True)
        p.show("Title")
        self.assertIsInstance(p._pbar, xbmcgui.DialogProgressBG)
        self.assertTrue(
            any(c[0] == "DialogProgressBG.create" for c in xbmcgui.dialog_calls)
        )

    def test_fg_uses_dialogprogress(self):
        p = CProgress(100, bg=False)
        p.show("Title")
        self.assertIsInstance(p._pbar, xbmcgui.DialogProgress)
        self.assertTrue(
            any(c[0] == "DialogProgress.create" for c in xbmcgui.dialog_calls)
        )

    def test_step_before_show_is_noop(self):
        p = CProgress(100, bg=True)
        p.step("mes", 10)
        self.assertEqual(p._curnum, 0)

    def test_step_after_show_increments(self):
        p = CProgress(100, bg=True)
        p.show("Title")
        p.step("mes", 10)
        self.assertEqual(p._curnum, 10)

    def test_update_percent(self):
        p = CProgress(100, bg=False)
        p.show("Title")
        p.step("mes", 25)
        self.assertEqual(p._pbar._percent, 25)

    def test_a_window_without_work_is_not_shown(self):
        # nothing to remove - a window with a bar that never moves is
        # worse than no window at all
        p = CProgress(0, bg=True)
        p.show("Title")
        self.assertFalse(p._show)
        self.assertFalse(
            any(c[0] == "DialogProgressBG.create" for c in xbmcgui.dialog_calls))

    def test_the_background_bar_is_not_redrawn_on_every_step(self):
        # the background bar is drawn on the home screen - every update
        # redraws the tiles and the screen flickers for the whole run
        p = CProgress(100, bg=True)
        p.show("Title")
        p.step("a", 1)
        p.step("b", 1)
        p.step("c", 1)
        updates = [c for c in xbmcgui.dialog_calls
                   if c[0] == "DialogProgressBG.update"]
        self.assertLessEqual(len(updates), 2,
                             'the background bar must not be redrawn every step')

    def test_the_background_bar_reaches_the_end(self):
        p = CProgress(100, bg=True)
        p.show("Title")
        p.step("mes", 100)
        self.assertEqual(p._pbar._percent, 100)

    def test_the_modal_bar_is_redrawn_on_every_step(self):
        p = CProgress(100, bg=False)
        p.show("Title")
        p.step("a", 1)
        p.step("b", 1)
        updates = [c for c in xbmcgui.dialog_calls
                   if c[0] == "DialogProgress.update" and c[1] > 0]
        self.assertEqual(len(updates), 2)


def _make_tvs(path):
    os.makedirs(path, exist_ok=True)
    return TVS(TAG_PAR_TVSPACK_FILE, path, False)


class ProgressBudgetCase(helpers.AddonTestCase):
    def test_empty_show_consumes_full_budget(self):
        tvs = _make_tvs(os.path.join(self.profile, "Empty"))
        globp = mock.MagicMock()
        names, links, frc_names, frc_links = tvs.check_new_eps(
            globp=globp, globmsg="Empty")
        self.assertEqual((names, links, frc_names, frc_links), ([], [], [], []))
        globp.step.assert_called_once_with("Empty", 100)

    def test_sourced_show_steps_sum_to_100(self):
        tvs = _make_tvs(os.path.join(self.profile, "Show"))
        tvs.append_source("S1", "plugin://s1")
        tvs.append_source("S2", "plugin://s2")
        globp = mock.MagicMock()
        tvs.check_new_eps(globp=globp, globmsg="Show")
        stepped = sum(call.args[1] for call in globp.step.call_args_list)
        self.assertEqual(len(globp.step.call_args_list), 2)
        self.assertAlmostEqual(stepped, 100.0)

    def test_shared_bar_lands_on_100(self):
        # two shows (one empty, one with 2 sources) share maxnum=200:
        # the BG dialog must see percent 100 at the end
        empty = _make_tvs(os.path.join(self.profile, "Empty"))
        show = _make_tvs(os.path.join(self.profile, "Show"))
        show.append_source("S1", "plugin://s1")
        show.append_source("S2", "plugin://s2")
        progress = CProgress(200, bg=True)
        progress.show("check")
        empty.check_new_eps(globp=progress, globmsg="Empty")
        show.check_new_eps(globp=progress, globmsg="Show")
        percents = [c[1] for c in xbmcgui.dialog_calls
                    if c[0] == "DialogProgressBG.update"]
        self.assertTrue(percents)
        self.assertEqual(percents[-1], 100)
