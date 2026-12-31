# tests/test_orphan_strm_cleanup.py
"""The pack is the source of truth for a show folder.

When a provider renames a series the addon writes the new strm names and the
old ones are left behind unreferenced.  cleanup must drop those stale files
while never touching anything the addon did not write.
"""
from __future__ import annotations

import os
from types import SimpleNamespace

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib import common
from resources.lib.constants import (
    TAG_ERR_OK,
    TAG_PAR_CALLURLTMPL,
    TAG_PAR_REPFN,
    TAG_PAR_TVSPACK_FILE,
    TAG_TYP_TVS,
)
from resources.lib.models import ctvsobj as CTVS


class OrphanStrmCleanupCase(helpers.AddonTestCase):
    def _tvs(self):
        path = os.path.join(self.profile, "LIB", "TV Shows", "Show")
        os.makedirs(path, exist_ok=True)
        tvs = CTVS.TVS(TAG_PAR_TVSPACK_FILE, path, False)
        src_id = tvs.append_source("Source", "plugin://source")
        tvs.append_episode(
            "Episode 1", "Show s01e01", "plugin://episode-1", src_id, season="01",
        )
        return tvs

    def _prefix(self):
        return TAG_PAR_CALLURLTMPL % ("context.addtolib", TAG_TYP_TVS, TAG_PAR_REPFN)

    def _write_wrapper(self, tvs, name, link="plugin://old-episode"):
        """Write a strm byte-for-byte the way os_create does for the addon."""
        strm = name + ".strm"
        full = os.path.join(tvs.lib_path, strm)
        with open(full, "w", encoding="utf-8") as stream:
            stream.write(self._prefix() % full + link)
        return full

    def test_pack_orphan_wrapper_is_removed(self):
        tvs = self._tvs()
        self.assertEqual(tvs.os_create(self._prefix()), 0)
        orphan = self._write_wrapper(tvs, "Show old.s01e01")

        removed = common.clean_orphan_strm(tvs, self._prefix())

        self.assertEqual(removed, ["Show old.s01e01.strm"])
        self.assertFalse(os.path.exists(orphan))
        self.assertTrue(os.path.exists(os.path.join(tvs.lib_path, "Show s01e01.strm")))

    def test_hand_made_strm_is_preserved(self):
        tvs = self._tvs()
        self.assertEqual(tvs.os_create(self._prefix()), 0)
        manual = os.path.join(tvs.lib_path, "my.link.strm")
        with open(manual, "w", encoding="utf-8") as stream:
            stream.write("plugin://manual/provider")

        removed = common.clean_orphan_strm(tvs, self._prefix())

        self.assertEqual(removed, [])
        self.assertTrue(os.path.exists(manual))

    def test_callurl_disabled_removes_nothing(self):
        tvs = self._tvs()
        self.assertEqual(tvs.os_create(self._prefix()), 0)
        orphan = self._write_wrapper(tvs, "Show old.s01e01")

        removed = common.clean_orphan_strm(tvs, "")

        self.assertEqual(removed, [])
        self.assertTrue(os.path.exists(orphan))

    def test_unreadable_pack_removes_nothing(self):
        tvs = self._tvs()
        self.assertEqual(tvs.os_create(self._prefix()), 0)
        orphan = self._write_wrapper(tvs, "Show old.s01e01")
        tvs._raw_readable = False

        removed = common.clean_orphan_strm(tvs, self._prefix())

        self.assertEqual(removed, [])
        self.assertTrue(os.path.exists(orphan))

    def test_empty_reference_set_removes_nothing(self):
        tvs = self._tvs()
        self.assertEqual(tvs.os_create(self._prefix()), 0)
        orphan = self._write_wrapper(tvs, "Show old.s01e01")
        tvs._episodes = []

        removed = common.clean_orphan_strm(tvs, self._prefix())

        self.assertEqual(removed, [])
        self.assertTrue(os.path.exists(orphan))

    def test_renamed_series_drops_the_previous_name(self):
        tvs = self._tvs()
        self.assertEqual(tvs.os_create(self._prefix()), 0)
        stale = self._write_wrapper(tvs, "Show s01e01")
        tvs._episodes[0]["new_name"] = "Show renamed.s01e01"
        self.assertEqual(tvs.os_create(self._prefix()), 0)

        removed = common.clean_orphan_strm(tvs, self._prefix())

        self.assertEqual(removed, ["Show s01e01.strm"])
        self.assertFalse(os.path.exists(stale))
        self.assertTrue(
            os.path.exists(os.path.join(tvs.lib_path, "Show renamed.s01e01.strm"))
        )

    def test_add_tvs_cleans_stale_wrapper_after_update(self):
        tvs = self._tvs()
        self.assertEqual(tvs.os_create(self._prefix()), 0)
        stale = self._write_wrapper(tvs, "Show old.s01e01")
        items = SimpleNamespace(
            vid_list_items=[["Episode 2", "plugin://episode-2"]],
            vid_path=tvs.lib_path,
            vid_folder_name_def="Source 2",
            vid_c_path="plugin://source-2",
            vid_c_name="Source 2",
        )

        self.assertEqual(common.add_tvs(items, tvs, self._prefix()), TAG_ERR_OK)

        self.assertFalse(os.path.exists(stale))
        self.assertTrue(os.path.exists(os.path.join(tvs.lib_path, "Show s01e01.strm")))
