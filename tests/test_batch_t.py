# tests/test_batch_t.py
"""Regression tests for Batch-T (prefix matching + case-insensitive paths).

M-9 (single get_cpath read) is behavior-identical under a stable
container and only removes a TOCTOU window no deterministic unit test
can open - covered by the existing player tests. The AGENTS.md entry
fix has no code to test. Existing test files are untouched.

Run with:  python tests/run_all.py
"""

from __future__ import annotations

import os
import unittest
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib.common import checkfile
from resources.lib.constants import TAG_CON_VID
from resources.lib.kodi.un import LIB
from resources.lib.models import call


class _Items:
    vid_c_path = "videodb://movies/titles"
    vid_is_folder = False
    vid_f_path = ""
    vid_folder_name_def = ""
    vid_curr = ""
    vid_path = ""


class BatchTPTypeCase(helpers.AddonTestCase):
    """longest plug prefix wins regardless of table order."""

    def test_longest_prefix_wins(self):
        pt = call.PlayersTable("plugin://a/b/c")
        pt.set_p_type("plugin://a/", 1)
        pt.set_p_type("plugin://a/b/", 2)
        self.assertEqual(
            call.PlayersTable("plugin://a/b/c").get_p_type(), 2)

    def test_order_independent(self):
        pt = call.PlayersTable("plugin://a/b/c")
        pt.set_p_type("plugin://a/b/", 2)
        pt.set_p_type("plugin://a/", 1)
        self.assertEqual(
            call.PlayersTable("plugin://a/b/c").get_p_type(), 2)


class BatchTCheckfileCase(helpers.AddonTestCase):
    """movie-library path match is case-insensitive like its neighbours."""

    def test_mov_path_case_insensitive(self):
        items = _Items()
        items.vid_link = os.path.join(LIB.mov, "M.strm").swapcase()
        lt = mock.Mock()
        lt.find.return_value = None
        result = checkfile(items, lt, recurse=False)
        self.assertTrue(result[4])
        self.assertEqual(result[2], items.vid_link)
        self.assertEqual(result[1], TAG_CON_VID)


if __name__ == "__main__":
    unittest.main()
