# tests/test_batch_d.py
"""Regression tests for Batch-D (defensive parsing).

Each test fails on the unfixed code (verified by mutation) and passes
with the fix. Existing test files are untouched.

Run with:  python tests/run_all.py
"""

from __future__ import annotations

import os
import unittest

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import li  # noqa: E402  (root standalone module, like ctx.py does)
import resources.lib.common as common  # noqa: E402
import resources.lib.models.li2_ as li2_  # noqa: E402
import resources.lib.repositories.dos as DOS  # noqa: E402
from resources.lib.constants import (  # noqa: E402
    Empty,
    TAG_PAR_TVSPACK_FILE,
    TAG_PAR_TVSRAWFILE,
)
from resources.lib.kodi.un import LIB  # noqa: E402
from resources.lib.models.ctvsobj import TVS  # noqa: E402


class BatchDTVSupdCase(helpers.AddonTestCase):
    """empty ups round-trips as [], not ['']."""

    def setUp(self):
        super().setUp()
        os.makedirs(LIB.lib, exist_ok=True)

    def test_empty_ups_roundtrip(self):
        item = {"name": "a", "path": "p", "pack": "x", "ups": [[], []]}
        common.save_tvs_upd([item], [])
        s2, f2 = common.load_tvs_upd()
        self.assertEqual(s2, [item])
        self.assertEqual(f2, [])

    def test_half_empty_ups_roundtrip(self):
        item = {"name": "a", "path": "p", "pack": "x", "ups": [[], ["l"]]}
        common.save_tvs_upd([item], [])
        s2, _ = common.load_tvs_upd()
        self.assertEqual(s2, [item])


class BatchDErawCase(helpers.AddonTestCase):
    """corrupt/empty eraw degrades instead of IndexError."""

    def _tvs(self):
        path = os.path.join(self.profile, "Show")
        os.makedirs(path, exist_ok=True)
        return TVS(TAG_PAR_TVSPACK_FILE, path, False)

    def _write_raw(self, tvs, text):
        DOS.file(TAG_PAR_TVSRAWFILE, tvs.lib_path, text, f_rew=True)

    def test_lonely_line_ignored(self):
        tvs = self._tvs()
        self._write_raw(tvs, "lonelyline")
        tvs.os_getraw()
        self.assertEqual(tvs._rawlist, [])
        self.assertEqual(tvs.get_raw_eps(), [])

    def test_empty_file_ignored(self):
        tvs = self._tvs()
        self._write_raw(tvs, "")
        tvs.os_getraw()
        self.assertEqual(tvs._rawlist, [])


class BatchDJoinOrphanCase(helpers.AddonTestCase):
    """orphan episode (unknown src_id) skipped, not KeyError."""

    def _tvs(self, name):
        return TVS(TAG_PAR_TVSPACK_FILE,
                   os.path.join(self.profile, name), False)

    def test_orphan_episode_skipped(self):
        main = self._tvs("Main")
        target = self._tvs("Target")
        target.append_episode("o", "n", "plugin://x", 99)
        main.join_tvs(target)  # must not raise KeyError
        self.assertEqual(main._episodes, [])


class BatchDJspCase(helpers.AddonTestCase):
    """files:null and keyless records (li2_ and li variants)."""

    def test_li_null_files(self):
        self.jsonrpc("Files.GetDirectory", '{"result":{"files":null}}')
        jsp = li.get_jsp("plugin://x", "S")
        self.assertEqual(jsp.count, 0)
        self.assertEqual(li.VidItems("plugin://x", "S").vid_list_items, [])

    def test_li2_null_files(self):
        self.jsonrpc("Files.GetDirectory", '{"result":{"files":null}}')
        jsp = li2_.get_jsp("plugin://x", "S")
        self.assertEqual(jsp.count, 0)
        self.assertEqual(li2_.VidItems("plugin://x", "S").vid_list_items, [])

    def test_li2_keyless_record_degrades(self):
        self.jsonrpc("Files.GetDirectory",
                     '{"result":{"files":[{"file":"u"}]}}')
        items = li2_.VidItems("plugin://x", "S").vid_list_items
        self.assertEqual(items, [[Empty, "u"]])

    def test_li_keyless_record_degrades(self):
        self.jsonrpc("Files.GetDirectory",
                     '{"result":{"files":[{"file":"u"}]}}')
        items = li.VidItems("plugin://x", "S").vid_list_items
        self.assertEqual(items, [[li._Empty, "u"]])


if __name__ == "__main__":
    unittest.main()
