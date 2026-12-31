# tests/test_persistence_status_batch.py
"""Regression tests for end-to-end persistence status propagation."""
from __future__ import annotations

import os
from types import SimpleNamespace
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib import common, persistence
from resources.lib.constants import (
    TAG_ERR_LIB,
    TAG_ERR_LIBACT,
    TAG_ERR_LISTEMPTY,
    TAG_MNU_CANCEL,
    TAG_MNU_TVS,
    TAG_PAR_TVSRAWFILE,
    TAG_PAR_TVSPACK_FILE,
)
from resources.lib.kodi.un import LIB
from resources.lib.models import ctvsobj as CTVS
from resources.lib.repositories import dos as DOS
import context_ex


class PersistenceStatusCase(helpers.AddonTestCase):
    def _make_tvs(self):
        path = os.path.join(self.profile, "LIB", "TV Shows", "Show")
        os.makedirs(path, exist_ok=True)
        tvs = CTVS.TVS(TAG_PAR_TVSPACK_FILE, path, False)
        src_id = tvs.append_source("Source", "plugin://source")
        tvs.append_episode(
            "Episode 1", "Show s01e01", "plugin://episode", src_id, season="01"
        )
        self.assertEqual(tvs.os_create(EmptyPrefix), 0)
        return tvs

    def test_linktable_failed_save_rolls_back_all_rows(self):
        link_table = CTVS.CLinkTable("linktable", self.profile, load=False)
        link_table.add("old", "plugin://old", save=False)

        with mock.patch.object(DOS, "file", return_value=-1):
            result = link_table.add("new", "plugin://new")

        self.assertEqual(result, -1)
        self.assertEqual(link_table.find("plugin://old"), "old")
        self.assertEqual(link_table.find("plugin://new"), "")

    def test_linktable_failed_chpath_keeps_original_path_and_link(self):
        link_table = CTVS.CLinkTable("linktable", self.profile, load=False)
        link_table.add("old", "plugin://source", save=False)

        with mock.patch.object(DOS, "file", return_value=-1):
            result = link_table.chpath("old", "new")

        self.assertEqual(result, -1)
        self.assertEqual(link_table.find("plugin://source"), "old")

    def test_tvs_source_removal_delete_failure_keeps_pack_state(self):
        tvs = self._make_tvs()
        original_eps = list(tvs._episodes)
        original_sources = list(tvs._sources)

        with mock.patch.object(DOS, "delf", return_value=False):
            result = tvs.os_exclude_src("plugin://source")

        self.assertEqual(result, -1)
        self.assertEqual(tvs._episodes, original_eps)
        self.assertEqual(tvs._sources, original_sources)
        self.assertTrue(
            os.path.exists(os.path.join(tvs.lib_path, "Show s01e01.strm"))
        )

    def test_tvs_source_removal_restores_strm_when_pack_export_fails(self):
        tvs = self._make_tvs()
        with mock.patch.object(tvs, "dexport", return_value=-1):
            result = tvs.os_exclude_src("plugin://source")

        self.assertEqual(result, -1)
        self.assertEqual(tvs.get_eps_count(), 1)
        self.assertTrue(
            os.path.exists(os.path.join(tvs.lib_path, "Show s01e01.strm"))
        )

    def test_rescan_restores_old_files_when_replacement_fails(self):
        tvs = self._make_tvs()
        items = SimpleNamespace(
            vid_c_path="plugin://source",
            vid_list_items=[["Episode 2", "plugin://episode-2"]],
        )
        with mock.patch("resources.lib.common.add_tvs", return_value=TAG_ERR_LISTEMPTY):
            result = common.rescan_src(items, tvs, EmptyPrefix)

        self.assertEqual(result, TAG_ERR_LISTEMPTY)
        self.assertEqual(tvs.get_eps_count(), 1)
        self.assertTrue(
            os.path.exists(os.path.join(tvs.lib_path, "Show s01e01.strm"))
        )

    def test_rescan_rollback_preserves_untouched_season_files(self):
        tvs = self._make_tvs()
        src_id = tvs.get_src_id("plugin://source")
        tvs.append_episode(
            "Episode 2", "Show s02e01", "plugin://episode-2", src_id, season="02"
        )
        self.assertEqual(tvs.os_create(EmptyPrefix, overwrite=True), 0)
        items = SimpleNamespace(
            vid_c_path="plugin://source",
            vid_list_items=[["Episode 1", "plugin://episode-1"]],
        )
        with mock.patch("resources.lib.common.add_tvs", return_value=TAG_ERR_LISTEMPTY):
            result = common.rescan_src(items, tvs, EmptyPrefix, resc_season="01")

        self.assertEqual(result, TAG_ERR_LISTEMPTY)
        self.assertTrue(
            os.path.exists(os.path.join(tvs.lib_path, "Show s01e01.strm"))
        )
        self.assertTrue(
            os.path.exists(os.path.join(tvs.lib_path, "Show s02e01.strm"))
        )

    def test_rescan_exception_rolls_back_old_files(self):
        tvs = self._make_tvs()
        items = SimpleNamespace(
            vid_c_path="plugin://source",
            vid_list_items=[["Episode 2", "plugin://episode-2"]],
        )
        with mock.patch("resources.lib.common.add_tvs", side_effect=RuntimeError("boom")):
            result = common.rescan_src(items, tvs, EmptyPrefix)

        self.assertEqual(result, TAG_ERR_LIBACT)
        self.assertTrue(
            os.path.exists(os.path.join(tvs.lib_path, "Show s01e01.strm"))
        )

    def test_rawadd_read_failure_does_not_overwrite_existing_raw_file(self):
        path = os.path.join(self.profile, "LIB", "TV Shows", "Show")
        os.makedirs(path, exist_ok=True)
        first = CTVS.TVS(TAG_PAR_TVSPACK_FILE, path, False)
        self.assertEqual(first.os_addraw("plugin://source", ["old"]), 0)
        second = CTVS.TVS(TAG_PAR_TVSPACK_FILE, path, False)

        with mock.patch.object(DOS, "file", return_value=-1):
            result = second.os_addraw("plugin://other", ["new"])

        self.assertEqual(result, -1)
        content = DOS.file(TAG_PAR_TVSRAWFILE, path, f_type="r")
        decoded = persistence.decode_document(content, 'ERAW', frozenset((1,)))
        self.assertIsNotNone(decoded, f'eraw is not a document: {content!r}')
        self.assertEqual(decoded[1]['rows'], [['plugin://source', 'old']])

    def test_shadow_cancel_does_not_report_success(self):
        obj = context_ex.PlgMain.__new__(context_ex.PlgMain)
        obj.f_list_upd = [{"name": "Show"}]
        obj.mnu_chknewgl = mock.Mock(return_value=TAG_MNU_CANCEL)
        with mock.patch("context_ex.errord") as errord:
            result = obj.act_shadowupd()
        self.assertEqual(result, TAG_MNU_CANCEL)
        errord.assert_not_called()

    def test_global_update_aborts_on_raw_persistence_error(self):
        obj = context_ex.PlgMain.__new__(context_ex.PlgMain)
        obj.s_list_upd = [{
            "name": "Show", "path": "p", "ups": [["Src"], ["plugin://source"]]
        }]
        obj.f_list_upd = []
        obj.set_tvs = mock.Mock()
        obj.mnu_chknew = mock.Mock(return_value=TAG_ERR_LIBACT)
        with mock.patch("context_ex.sub_menue", return_value=0), \
             mock.patch("context_ex.tl", return_value="Show"), \
             mock.patch("context_ex.norm_name", return_value="Show"):
            result = obj._mnu_chknewgl(updreload=True)

        self.assertEqual(result, TAG_ERR_LIBACT)
        obj.mnu_chknew.assert_called_once()

    def test_rawadd_failure_is_not_reported_as_menu_cancel(self):
        items = SimpleNamespace(
            vid_c_path="plugin://source",
            vid_list_items_raw=[["Episode 1", "plugin://episode-1"]],
        )

        def setmanually(_selected):
            return None

        items.setmanually = setmanually
        obj = context_ex.PlgMain.__new__(context_ex.PlgMain)
        obj.items = items
        obj.TVS = mock.Mock(lib_name="Show", lib_path=self.profile)
        obj.TVS.os_addraw.return_value = -1
        obj.use_changer = False
        obj.lib_update = mock.Mock()

        with mock.patch("context_ex.sub_menue", side_effect=[TAG_MNU_TVS, [0]]), \
             mock.patch("context_ex.errord") as errord, \
             mock.patch.object(obj, "mnu_tvs", return_value=TAG_MNU_CANCEL):
            result = obj.mnu_rawadd()

        self.assertEqual(result, TAG_ERR_LIBACT)
        errord.assert_called_once()
        obj.lib_update.assert_not_called()
        self.assertFalse(obj.use_changer)

    def test_tvs_delete_failure_is_reported(self):
        tvs = self._make_tvs()
        with mock.patch.object(DOS, "remove", return_value=False):
            result = tvs.os_delete()
        self.assertEqual(result, -1)

    def test_common_source_mutators_report_dexport_failure(self):
        tvs = self._make_tvs()
        with mock.patch.object(tvs, "dexport", return_value=-1):
            result = common.rename_src("Source", "Renamed", False, tvs)
        self.assertEqual(result, TAG_ERR_LIBACT)
        self.assertEqual(tvs.get_src_name_by_link("plugin://source"), "Source")

        with mock.patch.object(tvs, "os_exclude_src", return_value=-1):
            result = common.remove_src("plugin://source", False, tvs, EmptyPrefix)
        self.assertEqual(result, TAG_ERR_LIBACT)

    def test_update_state_writers_report_vfs_failures(self):
        with mock.patch.object(DOS, "file", return_value=-1):
            result = common.save_tvs_upd([], [])
        self.assertEqual(result, TAG_ERR_LIBACT)

        with mock.patch.object(DOS, "file", return_value=-1):
            result = common.updnow(True)
        self.assertEqual(result, TAG_ERR_LIBACT)

    def test_empty_backup_returns_library_error_status(self):
        os.makedirs(LIB.lib, exist_ok=True)
        backup_path = os.path.join(self.profile, "BKUP")
        os.makedirs(backup_path)
        self.set_setting("bkuppath", backup_path)
        with mock.patch("resources.lib.common.CProgress"), \
             mock.patch("resources.lib.common.remtmp"), \
             mock.patch("resources.lib.common.errord"):
            result = common.backup()
        self.assertEqual(result, TAG_ERR_LIB)

    def test_rebuild_link_table_reports_save_failure(self):
        tvs = self._make_tvs()
        tvs.dexport()
        with mock.patch.object(CTVS.CLinkTable, "save", return_value=-1):
            result = common.rebuild_link_table()
        self.assertEqual(result, TAG_ERR_LIBACT)


# Keep the fixture independent from localization constants: an empty prefix
# writes the raw link, which is enough to exercise persistence failures.
EmptyPrefix = ""


if __name__ == "__main__":
    import unittest

    unittest.main()
