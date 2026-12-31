# tests/test_episode_rename_safety.py
"""Regression tests for safe, transactional episode renames."""
from __future__ import annotations

import os
from types import SimpleNamespace
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib.constants import (
    TAG_ERR_INCINPUT,
    TAG_ERR_LIBACT,
    TAG_PAR_CALLURLTMPL,
    TAG_PAR_REPFN,
    TAG_PAR_TVSPACK_FILE,
    TAG_TYP_TVS,
)
from resources.lib.models import ctvsobj as CTVS
from resources.lib.repositories import dos as DOS
from resources.lib import common


class EpisodeRenameSafetyCase(helpers.AddonTestCase):
    def _make_tvs(self, count=1):
        path = os.path.join(self.profile, "LIB", "TV Shows", "Show")
        os.makedirs(path, exist_ok=True)
        tvs = CTVS.TVS(TAG_PAR_TVSPACK_FILE, path, False)
        src_id = tvs.append_source("Source", "plugin://source")
        for idx in range(count):
            tvs.append_episode(
                "Episode %d" % (idx + 1),
                "Show s01e%02d" % (idx + 1),
                "plugin://episode-%d" % (idx + 1),
                src_id,
                season="01",
            )
        return tvs, src_id

    def _prefix(self):
        return TAG_PAR_CALLURLTMPL % (
            "context.addtolib", TAG_TYP_TVS, TAG_PAR_REPFN
        )

    def test_rename_collision_is_rejected_before_filesystem_mutation(self):
        tvs, src_id = self._make_tvs(2)
        self.assertEqual(tvs.os_create(""), 0)
        with mock.patch.object(DOS, "rename", return_value=True) as rename:
            result = tvs.os_rename_eps(
                src_id, "Show s01e02", "Show s01e01", ""
            )

        self.assertEqual(result, -1)
        rename.assert_not_called()
        self.assertTrue(os.path.exists(os.path.join(tvs.lib_path, "Show s01e01.strm")))
        self.assertTrue(os.path.exists(os.path.join(tvs.lib_path, "Show s01e02.strm")))

    def test_failed_second_strm_write_removes_first_new_file(self):
        tvs, _src_id = self._make_tvs(2)
        original = DOS.file

        def fail_second(name, path, content="", f_type="w", f_rew=True, full_path=""):
            if name == "Show s01e02.strm" and f_type != "r":
                return -1
            return original(name, path, content, f_type, f_rew, full_path)

        with mock.patch.object(DOS, "file", side_effect=fail_second):
            result = tvs.os_create("")

        self.assertEqual(result, -1)
        self.assertFalse(os.path.exists(os.path.join(tvs.lib_path, "Show s01e01.strm")))
        self.assertFalse(os.path.exists(os.path.join(tvs.lib_path, "Show s01e02.strm")))

    def test_pack_export_failure_removes_new_files(self):
        tvs, _src_id = self._make_tvs(2)
        with mock.patch.object(tvs, "dexport", return_value=-1):
            result = tvs.os_create("")

        self.assertEqual(result, -1)
        self.assertFalse(os.path.exists(os.path.join(tvs.lib_path, "Show s01e01.strm")))
        self.assertFalse(os.path.exists(os.path.join(tvs.lib_path, "Show s01e02.strm")))

    def test_join_rejects_duplicate_episode_names(self):
        source_paths = []
        for name in ("SourceOne", "SourceTwo"):
            path = os.path.join(self.profile, "LIB", "TV Shows", name)
            os.makedirs(path, exist_ok=True)
            tvs = CTVS.TVS(TAG_PAR_TVSPACK_FILE, path, False)
            src_id = tvs.append_source(name, "plugin://" + name.lower())
            tvs.append_episode(name, "Shared episode", "plugin://" + name.lower(), src_id)
            self.assertEqual(tvs.dexport(), 0)
            source_paths.append(path)

        link_table = CTVS.CLinkTable("linktable", os.path.join(self.profile, "LIB"), load=False)
        result = common.join_tvs(source_paths, "", "Merged", link_table)
        self.assertEqual(result[0], TAG_ERR_INCINPUT)
        self.assertFalse(os.path.exists(os.path.join(self.profile, "LIB", "TV Shows", "Merged")))

    def test_remove_rejects_ambiguous_episode_owner(self):
        tvs, _src_id = self._make_tvs(0)
        first = tvs.append_source("First", "plugin://first")
        second = tvs.append_source("Second", "plugin://second")
        tvs.append_episode("First episode", "Shared", "plugin://one", first)
        tvs.append_episode("Second episode", "Shared", "plugin://two", second)
        self.assertEqual(DOS.file("Shared.strm", tvs.lib_path, "plugin://one", f_rew=True), "")

        result = tvs.os_remove_eps(first, "Shared")

        self.assertEqual(result, -1)
        self.assertTrue(os.path.exists(os.path.join(tvs.lib_path, "Shared.strm")))

    def test_duplicate_pack_name_fails_closed(self):
        tvs, _src_id = self._make_tvs(0)
        src_id = tvs.append_source("Source", "plugin://source")
        tvs.append_episode("First", "Duplicate", "plugin://one", src_id)
        tvs.append_episode("Second", "Duplicate", "plugin://two", src_id)

        result = tvs.os_create("")

        self.assertEqual(result, -1)
        self.assertFalse(os.path.exists(os.path.join(tvs.lib_path, "Duplicate.strm")))

    def test_case_only_rename_uses_a_staging_path(self):
        tvs, src_id = self._make_tvs()
        self.assertEqual(tvs.os_create(""), 0)
        result = tvs.os_rename_eps(
            src_id, "show s01e01", "Show s01e01", ""
        )
        self.assertEqual(result, 0)
        self.assertTrue(
            os.path.exists(os.path.join(tvs.lib_path, "show s01e01.strm"))
        )
        self.assertEqual(
            tvs.get_eps_names_and_links()["show s01e01"], "plugin://episode-1"
        )

    def test_pipeline_safe_ampersand_name_remains_usable(self):
        tvs, src_id = self._make_tvs(0)
        tvs.append_episode("Special", "Rick & Morty", "plugin://special", src_id)
        self.assertEqual(tvs.os_create(""), 0)
        self.assertTrue(
            os.path.exists(os.path.join(tvs.lib_path, "Rick & Morty.strm"))
        )

    def test_callurl_payload_is_regenerated_with_new_filename(self):
        tvs, src_id = self._make_tvs()
        prefix = self._prefix()
        self.assertEqual(tvs.os_create(prefix), 0)
        old_path = os.path.join(tvs.lib_path, "Show s01e01.strm")
        with open(old_path, encoding="utf-8") as stream:
            old_payload = stream.read()

        result = tvs.os_rename_eps(
            src_id, "Show s01e02", "Show s01e01", prefix
        )

        self.assertEqual(result, 0)
        new_path = os.path.join(tvs.lib_path, "Show s01e02.strm")
        with open(new_path, encoding="utf-8") as stream:
            new_payload = stream.read()
        self.assertIn("Show s01e02.strm", new_payload)
        self.assertNotIn("Show s01e01.strm", new_payload)
        self.assertTrue(new_payload.endswith("plugin://episode-1"))
        self.assertNotEqual(new_payload, old_payload)

    def test_invalid_path_components_are_rejected_without_rename(self):
        tvs, src_id = self._make_tvs()
        self.assertEqual(tvs.os_create(""), 0)
        for invalid in (
            "../escaped", "..\\escaped", "a/b", "Episode<**LSTSEP**>01",
            "COM¹"
        ):
            with self.subTest(invalid=invalid):
                with mock.patch.object(DOS, "rename", return_value=True) as rename:
                    result = tvs.os_rename_eps(
                        src_id, invalid, "Show s01e01", ""
                    )
                self.assertEqual(result, -1)
                rename.assert_not_called()

    def test_payload_write_failure_rolls_back_file_and_state(self):
        tvs, src_id = self._make_tvs()
        prefix = self._prefix()
        self.assertEqual(tvs.os_create(prefix), 0)
        old_path = os.path.join(tvs.lib_path, "Show s01e01.strm")
        with open(old_path, encoding="utf-8") as stream:
            old_payload = stream.read()
        original = DOS.file

        def fail_new_file(name, path, content="", f_type="w", f_rew=True, full_path=""):
            if name == "Show s01e02.strm" and f_type != "r":
                return -1
            return original(name, path, content, f_type, f_rew, full_path)

        with mock.patch.object(DOS, "file", side_effect=fail_new_file):
            result = tvs.os_rename_eps(
                src_id, "Show s01e02", "Show s01e01", prefix
            )

        self.assertEqual(result, -1)
        self.assertEqual(tvs.get_eps_names_and_links()["Show s01e01"], "plugin://episode-1")
        self.assertTrue(os.path.exists(old_path))
        with open(old_path, encoding="utf-8") as stream:
            self.assertEqual(stream.read(), old_payload)

    def test_pack_export_failure_restores_original_callurl_payload(self):
        tvs, src_id = self._make_tvs()
        prefix = self._prefix()
        self.assertEqual(tvs.os_create(prefix), 0)
        old_path = os.path.join(tvs.lib_path, "Show s01e01.strm")
        with open(old_path, encoding="utf-8") as stream:
            old_payload = stream.read()

        with mock.patch.object(tvs, "dexport", return_value=-1):
            result = tvs.os_rename_eps(
                src_id, "Show s01e02", "Show s01e01", prefix
            )

        self.assertEqual(result, -1)
        self.assertTrue(os.path.exists(old_path))
        with open(old_path, encoding="utf-8") as stream:
            self.assertEqual(stream.read(), old_payload)

    def test_add_tvs_failed_export_restores_in_memory_state(self):
        tvs, _src_id = self._make_tvs(0)
        old_path = tvs.lib_path
        original_sources = [dict(item) for item in tvs._sources]
        original_episodes = [dict(item) for item in tvs._episodes]
        items = SimpleNamespace(
            vid_list_items=[["Episode", "plugin://episode"]],
            vid_path=old_path,
            vid_folder_name_def="Source",
            vid_c_path="plugin://source",
            vid_c_name="Source",
        )
        with mock.patch.object(tvs, "os_create", return_value=-1):
            result = common.add_tvs(items, tvs, "")

        self.assertEqual(result, TAG_ERR_LIBACT)
        self.assertEqual(tvs._sources, original_sources)
        self.assertEqual(tvs._episodes, original_episodes)
        self.assertEqual(tvs.lib_path, old_path)

    def test_common_rename_maps_invalid_input_to_input_error(self):
        tvs, src_id = self._make_tvs()
        result = common.ren_eps(tvs, src_id, "../escaped", "Show s01e01", "")
        self.assertEqual(result, TAG_ERR_INCINPUT)
