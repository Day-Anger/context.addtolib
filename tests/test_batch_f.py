# tests/test_batch_f.py
"""Regression tests for Batch-F (guards).

Each test fails on the unfixed code (verified by mutation) and passes
with the fix. Existing test files are untouched.

Run with:  python tests/run_all.py
"""

from __future__ import annotations

import os
import unittest
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmcaddon

import resources.lib.repositories.dos as DOS
from resources.lib.common import VideoLib, checkfile, confirm, errord, join_tvs
from resources.lib.constants import (
    TAG_ERR_OK,
    TAG_PAR_STL_FILE,
    TAG_TTL_NM,
    TAG_TYP_MOV,
)
from resources.lib.kodi import menues
from resources.lib.kodi.un import LIB
from resources.lib.models import call
from resources.lib.models.ctvsobj import CLinkTable


class BatchFVideoInfoCase(helpers.AddonTestCase):
    """garbage library data degrades instead of raising."""

    def test_garbage_cast_and_numbers(self):
        import xbmcgui
        li = xbmcgui.ListItem()
        call.set_video_info(li, {
            "Year": "unknown",
            "Rating": "bad",
            "votes": "x",
            "season": "s1",
            "episode": "e2",
            "castandrole": [("A", "R"), {"name": "B"}, "CD", ("C",)],
        })
        tag = li.getVideoInfoTag()
        self.assertEqual(tag._values["year"], 0)
        self.assertNotIn("rating", tag._values)
        self.assertEqual(tag._values["votes"], 0)
        self.assertEqual(tag._values["cast"], [("A", "R")])


class BatchFJsCase(helpers.AddonTestCase):
    """null result degrades to None."""

    def test_null_result_returns_none(self):
        mi = call.CMedInfo("a", "b", TAG_TYP_MOV)
        self.jsonrpc("js-107", '{"result": null}')
        self.assertIsNone(mi.js('{"x": "js-107"}', "movies"))


class BatchFConfirmCase(helpers.AddonTestCase):
    """unknown tags/codes fail loud, not silent."""

    def setUp(self):
        super().setUp()
        xbmcaddon._set_localized({TAG_TTL_NM: "Add to %s"})

    def test_unknown_confirm_tag_is_false(self):
        import xbmcgui
        self.set_setting("useskins", False)  # dlgYn -> Dialog().yesno
        self.assertFalse(confirm(0x_dead))
        # no empty dialog shown at all (old code popped dlgYn with '')
        self.assertFalse(any(c[0] == "Dialog.yesno"
                             for c in xbmcgui.dialog_calls))

    def test_unknown_error_code_stays_notified(self):
        self.assertTrue(errord(0x_dead))

    def test_ok_without_message_is_silent_ok(self):
        self.assertFalse(errord(TAG_ERR_OK))


class BatchFMenuesCase(helpers.AddonTestCase):
    """stale page_num clamps instead of IndexError."""

    def test_showpage_clamps(self):
        xbmcaddon._set_localized({30001: "One", 30002: "C",
                                  30003: "B", 30004: "N"})
        m = menues.TagMenue(
            {"pos": 1, "tag": 30001, "hideCond": {}},
            cancel_tag=30002, back_tag=30003, next_tag=30004,
            vis_cond=set(), page_limit=3,
        )
        with mock.patch("resources.lib.kodi.menues.GUI.dlg_sel",
                         return_value=0):
            self.assertEqual(m._show_page(2), 30001)


class _CheckItems:
    vid_c_path = "plugin://x"
    vid_link = ""
    vid_is_folder = True
    vid_f_path = ""
    vid_folder_name_def = ""
    vid_curr = ""
    vid_path = ""


class BatchFCheckfileCase(helpers.AddonTestCase):
    """stale link_table + recurse=True returns, not UnboundLocalError."""

    def test_recurse_true_returns_not_found(self):
        os.makedirs(LIB.lib, exist_ok=True)
        lt = CLinkTable(TAG_PAR_STL_FILE, LIB.lib)
        lt.add("/stale", "plugin://x")
        with mock.patch("resources.lib.common.rebuild_link_table"):
            result = checkfile(_CheckItems(), lt, recurse=True)
        self.assertFalse(result[0])


class BatchFOsCleanCase(helpers.AddonTestCase):
    """dir with only subdirs is not empty."""

    def test_subdir_only_survives(self):
        folder = os.path.join(LIB.tvsf, "Show")
        os.makedirs(os.path.join(folder, "Season1"), exist_ok=True)
        VideoLib().os_clean_tvs()
        self.assertTrue(os.path.exists(folder))


class BatchFJoinNameCase(helpers.AddonTestCase):
    """merge into a new TVS returns its name, not Empty."""

    def test_new_name_returned(self):
        os.makedirs(LIB.lib, exist_ok=True)
        lt = mock.Mock()
        err, path, name = join_tvs([], "unused", "NewShow", lt)
        self.assertEqual(name, DOS.getdir(path))
        self.assertTrue(name)


if __name__ == "__main__":
    unittest.main()
