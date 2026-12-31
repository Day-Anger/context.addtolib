# tests/test_batch_n.py
"""Regression tests for Batch-N.

Regex hoisting is behavior-identical by construction (same
compiled patterns, module-level singletons) - covered by the existing
Comps/create_name tests. The add_tvs empty-name guard mirrors the
adjacent rename_tvs guard; no cheap fixture produces an empty src_name
from real scan data, so it is covered by code review.
Existing test files are untouched.

Run with:  python tests/run_all.py
"""

from __future__ import annotations

import unittest

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmcgui

from resources.lib.models import call


class BatchNSeasonZeroCase(helpers.AddonTestCase):
    """season/episode 0 (Specials) must reach the tag."""

    def _tag(self, infpar):
        li = xbmcgui.ListItem()
        call.set_video_info(li, infpar)
        return li.getVideoInfoTag()

    def test_zero_int_season_and_episode_reach_tag(self):
        tag = self._tag({"season": 0, "episode": 0})
        self.assertEqual(tag._values["season"], 0)
        self.assertEqual(tag._values["episode"], 0)

    def test_missing_keys_still_skipped(self):
        tag = self._tag({"Title": "T"})
        self.assertNotIn("season", tag._values)
        self.assertNotIn("episode", tag._values)

    def test_empty_string_still_skipped(self):
        tag = self._tag({"season": "", "episode": ""})
        self.assertNotIn("season", tag._values)
        self.assertNotIn("episode", tag._values)

    def test_string_zero_keeps_working(self):
        tag = self._tag({"season": "0", "episode": "3"})
        self.assertEqual(tag._values["season"], 0)
        self.assertEqual(tag._values["episode"], 3)


if __name__ == "__main__":
    unittest.main()
