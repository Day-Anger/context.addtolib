# tests/test_path_queue_safety.py
"""Regression tests for path-boundary and update-queue parsing contracts."""
from __future__ import annotations

import os

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib import common
from resources.lib.constants import (
    FWrite,
    NewLine,
    TAG_PAR_TVSPACK_ESEP,
    TAG_PAR_TVSPACK_FSEP,
    TAG_PAR_TVSPACK_LSEP,
    TAG_PAR_TVSPACK_PSEP,
    TAG_PAR_TVSPACK_SSEP,
)
from resources.lib.repositories import dos as DOS


class PathBoundaryCase(helpers.AddonTestCase):
    def test_compath_start_requires_a_component_boundary(self):
        self.assertTrue(DOS.compath_start("Movies/film.strm", "Movies"))
        self.assertTrue(DOS.compath_start(r"TV Shows\Show\ep.strm", "TV Shows"))
        self.assertTrue(DOS.compath_start("Movies/film.strm", "Movies/"))
        self.assertFalse(DOS.compath_start("Movies2/film.strm", "Movies"))
        self.assertFalse(DOS.compath_start(r"TV Shows2\Show\ep.strm", "TV Shows"))
        self.assertFalse(DOS.compath_start("Movies2/film.strm", r"Movies/"))
        self.assertTrue(DOS.compath_start("Movies", "Movies"))
        self.assertTrue(DOS.compath_start("/foo/bar", "/"))
        self.assertTrue(DOS.compath_start(r"C:\foo\bar", "C:\\"))


class UpdateQueueParserCase(helpers.AddonTestCase):
    def _write_raw(self, text):
        os.makedirs(common.LIB.lib, exist_ok=True)
        DOS.file("tvsupd", common.LIB.lib, text, FWrite, True)

    def test_malformed_records_are_skipped_without_losing_valid_record(self):
        lsep = TAG_PAR_TVSPACK_LSEP
        ssep = TAG_PAR_TVSPACK_SSEP
        fsep = TAG_PAR_TVSPACK_FSEP
        esep = TAG_PAR_TVSPACK_ESEP + NewLine
        psep = TAG_PAR_TVSPACK_PSEP + NewLine
        valid = {
            "name": "Show", "path": "p", "pack": "p/tvs.pack",
            "ups": [["A", "B"], ["plugin://a", "plugin://b"]],
        }
        valid_rec = fsep.join([
            valid["name"], valid["path"], valid["pack"],
            lsep.join(valid["ups"][0]) + ssep + lsep.join(valid["ups"][1]),
        ])
        records = [
            valid_rec,
            fsep.join(["Short", "p", "p/tvs.pack"]),
            fsep.join(["Long", "p", "p/tvs.pack", "a" + ssep + "b", "extra"]),
            fsep.join(["Longer", "p", "p/tvs.pack", "a" + ssep + "b", "x", "y"]),
            fsep.join(["Mismatch", "p", "p/tvs.pack", lsep.join(["a", "b"]) + ssep + "l"]),
        ]
        self._write_raw(esep.join(records) + psep)

        sources, folders = common.load_tvs_upd()

        self.assertEqual(sources, [valid])
        self.assertEqual(folders, [])
