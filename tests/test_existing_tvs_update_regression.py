# tests/test_existing_tvs_update_regression.py
from __future__ import annotations

import os
from types import SimpleNamespace

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib import common
from resources.lib.constants import TAG_ERR_OK, TAG_PAR_TVSPACK_FILE
from resources.lib.models.ctvsobj import TVS


class TestExistingTVSUpdateRegression(helpers.AddonTestCase):
    def test_add_tvs_overwrites_existing_strm_files(self):
        path = os.path.join(self.profile, "LIB", "TV Shows", "Show")
        tvs = TVS(TAG_PAR_TVSPACK_FILE, path)
        source_id = tvs.append_source("Source", "plugin://source")
        tvs.append_episode(
            "Episode 1", "Show s01e01", "plugin://episode-1", source_id
        )
        self.assertEqual(tvs.os_create(""), 0)
        old_path = os.path.join(path, "Show s01e01.strm")
        self.assertTrue(os.path.exists(old_path))
        with open(old_path, "w", encoding="utf-8") as stream:
            stream.write("stale")

        items = SimpleNamespace(
            vid_list_items=[["Episode 2", "plugin://episode-2"]],
            vid_path=path,
            vid_folder_name_def="Source 2",
            vid_c_path="plugin://source-2",
            vid_c_name="Source 2",
        )

        self.assertEqual(common.add_tvs(items, tvs, ""), TAG_ERR_OK)
        self.assertTrue(os.path.exists(old_path))
        with open(old_path, encoding="utf-8") as stream:
            self.assertIn("plugin://episode-1", stream.read())
        names = tvs.get_eps_names_and_links()
        self.assertEqual(len(names), 2)
        for name in names:
            self.assertTrue(os.path.exists(os.path.join(path, name + ".strm")))
