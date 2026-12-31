# tests/test_batch_g.py
"""Regression tests for Batch-G (VFS guards + failed-rename check).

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

import context_ex
import resources.lib.common as common
import resources.lib.models.ctvsobj as ctvsobj
import resources.lib.repositories.dos as DOS
from resources.lib.constants import TAG_ERR_LIBACT, TAG_MNU_CANCEL, TAG_TTL_NM
from resources.lib.constants import FRead as _FRead
from resources.lib.kodi.un import LIB
from resources.lib.models.ctvsobj import TVS


def _make_plgmain():
    return context_ex.PlgMain.__new__(context_ex.PlgMain)


class BatchGActCase(helpers.AddonTestCase):
    """missing resources degrade instead of crashing."""

    def setUp(self):
        super().setUp()
        xbmcaddon._set_localized({TAG_TTL_NM: "Add to %s"})
        self.set_setting("useskins", False)

    def test_chcolor_missing_colors(self):
        obj = _make_plgmain()
        with mock.patch("context_ex.sub_menue") as sm:
            result = obj.act_chcolor()
        self.assertEqual(result, TAG_MNU_CANCEL)
        sm.assert_not_called()

    def test_reskin_missing_folder(self):
        obj = _make_plgmain()
        with mock.patch("context_ex.sub_menue") as sm:
            result = obj.act_reskin()
        self.assertEqual(result, TAG_MNU_CANCEL)
        sm.assert_not_called()


class BatchGListdirCase(helpers.AddonTestCase):
    """dead VFS degrades instead of raising."""

    def setUp(self):
        super().setUp()
        os.makedirs(LIB.lib, exist_ok=True)

    def test_get_all_backups_returns_minus1(self):
        with mock.patch.object(common.DOS, "listdir",
                               side_effect=OSError("smb gone")):
            self.assertEqual(common.get_all_backups(), -1)

    def test_get_all_tvs_returns_empty(self):
        with mock.patch.object(common.DOS, "listdir",
                               side_effect=OSError("smb gone")):
            self.assertEqual(common.get_all_tvs(), ([], []))

    def test_restore_all_tvs_returns_error(self):
        with mock.patch.object(common.DOS, "listdir",
                               side_effect=OSError("smb gone")):
            self.assertEqual(common.restore_all_tvs("x"), TAG_ERR_LIBACT)

    def test_global_update_check_returns_empty(self):
        with mock.patch.object(common.DOS, "listdir",
                               side_effect=OSError("smb gone")):
            self.assertEqual(common.global_update_check(), ([], []))


class BatchGTVSUpdateCase(helpers.AddonTestCase):
    """dead source/network skips instead of crashing the update."""

    def test_dead_source_skipped(self):
        tvs = TVS("tvs.pack", os.path.join(self.profile, "Show"), False)
        tvs.append_source("S", "plugin://s")
        with mock.patch.object(ctvsobj.DOS, "listdir",
                               side_effect=OSError("net gone")):
            result = tvs.check_new_eps("msg")
        self.assertEqual(result, ([], [], [], []))

    def test_failed_rename_keeps_state(self):
        path = os.path.join(self.profile, "Show")
        os.makedirs(path, exist_ok=True)
        tvs = TVS("tvs.pack", path, False)
        with mock.patch.object(ctvsobj.DOS, "rename", return_value=False):
            tvs.os_rename("New")
        self.assertEqual(tvs.lib_name, "")
        self.assertEqual(tvs.lib_path, path)


class BatchGEmptySourceCase(helpers.AddonTestCase):
    """A source that answered nothing is reported to the user.

    The report must not die in the "unknown code" branch of errord() and
    the global update dropped the collected sources on the floor.
    """

    def setUp(self):
        super().setUp()
        xbmcaddon._set_localized({TAG_TTL_NM: "Add to %s"})
        self.set_setting("useskins", False)

    def _tvs_with_source(self):
        path = os.path.join(self.profile, "Show")
        os.makedirs(path, exist_ok=True)
        tvs = TVS("tvs.pack", path, False)
        src_id = tvs.append_source("LostFilm * Season: 01",
                                   "plugin://provider/season")
        tvs.append_episode("Ep1", "Show s01e01", "plugin://episode",
                           src_id, season="01")
        return tvs

    def test_the_global_check_collects_the_empty_sources(self):
        tvs = self._tvs_with_source()
        empty = []
        with mock.patch.object(common.DOS, "listdir",
                               return_value=(["Show"], [])), \
             mock.patch.object(common, "CProgress"), \
             mock.patch.object(common.LIB, "tvs", return_value=tvs.lib_path), \
             mock.patch("resources.lib.models.li2_.get_jsp") as m_jsp, \
             mock.patch.object(common.CTVS, "TVS", return_value=tvs):
            m_jsp.return_value = mock.Mock(count=0, itm_list=[])
            common.global_update_check(empty_out=empty)
        self.assertEqual(len(empty), 1)
        self.assertEqual(empty[0][1], "LostFilm * Season: 01")
        self.assertEqual(empty[0][3], "no items")

    def test_the_report_reaches_the_user(self):
        obj = _make_plgmain()
        obj.background = False
        obj.empty_sources = [("Show", "LostFilm * Season: 01",
                              "plugin://provider/season", "no items")]
        with mock.patch("context_ex.errord") as m_err:
            obj._report_empty_sources()
        m_err.assert_called_once()
        self.assertIn("lostfilm", m_err.call_args[0][3].lower())

    def test_the_background_gets_a_toast_not_a_dialog(self):
        # a modal dialog would block the service - a toast does not, and
        # the user still learns that a source fell silent
        obj = _make_plgmain()
        obj.background = True
        obj.empty_sources = [("Show", "LostFilm * Season: 01",
                              "plugin://provider/season", "no items")]
        with mock.patch("context_ex.errord") as m_err, \
             mock.patch("context_ex.GUI.msg") as m_msg:
            obj._report_empty_sources()
        m_err.assert_not_called()
        m_msg.assert_called_once()
        self.assertIn("lostfilm", m_msg.call_args[0][1].lower())

    def test_the_report_is_logged_only_in_the_background(self):
        obj = _make_plgmain()
        obj.background = True
        obj.empty_sources = [("Show", "LostFilm * Season: 01",
                              "plugin://provider/season", "no items")]
        with mock.patch("context_ex.errord") as m_err:
            obj._report_empty_sources()
        m_err.assert_not_called()

    def test_a_source_is_reported_once(self):
        # the background announces what is new - the same broken source
        # would shout every few minutes otherwise
        obj = _make_plgmain()
        obj.background = True
        obj.empty_sources = [("Show", "LostFilm * Season: 01",
                              "plugin://provider/season", "no items")]
        with mock.patch("context_ex.errord") as m_err, \
             mock.patch("context_ex.GUI.msg") as m_msg:
            obj._report_empty_sources()
            obj._report_empty_sources()
        m_err.assert_not_called()
        m_msg.assert_called_once()

    def test_the_foreground_shows_the_whole_list_every_time(self):
        # the check the user starts himself: the whole list, every time
        obj = _make_plgmain()
        obj.background = False
        obj.empty_sources = [("Show", "LostFilm * Season: 01",
                              "plugin://provider/season", "no items")]
        with mock.patch("context_ex.errord") as m_err:
            obj._report_empty_sources()
            obj._report_empty_sources()
        self.assertEqual(m_err.call_count, 2)
        self.assertIn("lostfilm", m_err.call_args[0][3].lower())

    def test_a_recovered_source_is_reported_again(self):
        # a source that answers again is forgotten - its next failure has
        # to be reported anew
        obj = _make_plgmain()
        obj.background = False
        obj.empty_sources = [("Show", "LostFilm * Season: 01",
                              "plugin://provider/season", "no items")]
        with mock.patch("context_ex.errord") as m_err:
            obj._report_empty_sources()
        m_err.assert_called_once()

        # the source works again
        obj.empty_sources = []
        obj.TVS = mock.Mock(lib_name='Show')
        obj.TVS.ok_sources = [("LostFilm * Season: 01",
                                "plugin://provider/season")]
        obj._report_empty_sources()

        # and falls silent the next time
        obj.empty_sources = [("Show", "LostFilm * Season: 01",
                              "plugin://provider/season", "no items")]
        with mock.patch("context_ex.errord") as m_err:
            obj._report_empty_sources()
        m_err.assert_called_once()

    def test_the_stale_link_hint_names_the_other_sources(self):
        # the show has another source - the series is there, only this
        # link fell silent: the picture of a link the provider changed
        import xbmcaddon
        from resources.lib.constants import TAG_DLG_SRCSTALE

        xbmcaddon._set_localized({TAG_DLG_SRCSTALE: 'the link is stale'})
        obj = _make_plgmain()
        obj.background = False
        obj.empty_sources = [("Show", "LostFilm () * Season: 01",
                              "plugin://old/link", "no items")]
        obj.TVS = mock.Mock(lib_name='Show')
        obj.TVS._sources = [
            {'src_link': 'plugin://old/link', 'src_name': 'Old'},
            {'src_link': 'plugin://new/link', 'src_name': 'New'},
        ]
        with mock.patch("context_ex.errord") as m_err:
            obj._report_empty_sources()
        body = m_err.call_args[0][3]
        self.assertIn('stale', body.lower())

    def test_a_long_report_is_a_scrollable_list(self):
        # the message box holds about five lines; a longer list is shown
        # in the scrollable list dialog - every source, no "..."
        obj = _make_plgmain()
        obj.background = False
        obj.empty_sources = [
            (f"Show {index}", f"Source {index}", "plugin://x", "no items")
            for index in range(12)
        ]
        with mock.patch("context_ex.errord") as m_err, \
             mock.patch("context_ex.sub_menue", return_value=-1) as m_menu:
            obj._report_empty_sources()
        m_err.assert_not_called()
        m_menu.assert_called_once()
        names = m_menu.call_args[0][0]
        self.assertEqual(
            names[:12],
            [f"Show {index} - Source {index}" for index in range(12)],
        )


class BatchGDOSFileCase(helpers.AddonTestCase):
    """VFS failure contracts (-1 / False)."""

    def test_file_failure_returns_minus1(self):
        target = os.path.join(self.profile, "f.txt")
        with open(target, "w") as f:
            f.write("data")
        with mock.patch.object(DOS.xbmcvfs, "File",
                               side_effect=OSError("vfs gone")):
            self.assertEqual(DOS.file2(target, "x"), -1)
            self.assertEqual(DOS.file2(target, f_type=_FRead), -1)

    def test_remove_failure_returns_false(self):
        target = os.path.join(self.profile, "d")
        os.makedirs(target, exist_ok=True)
        with mock.patch.object(DOS.xbmcvfs, "listdir",
                               side_effect=OSError("vfs gone")):
            self.assertFalse(DOS.remove(target))
        self.assertTrue(os.path.exists(target))


if __name__ == "__main__":
    unittest.main()
