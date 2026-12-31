# tests/test_batch_q.py
"""Regression tests for Batch-Q (tvsupd corruption guard).

build_zip excludes + deterministic order are verified by
executing build_zip.py directly (module-level build, too heavy for the
unit suite) - see the batch report. The OverflowError tuple trim and
the dead return removal are behavior-identical and covered by the
existing suite. The unzip text-mode write was declined (the mock
documents real-Kodi leniency).
Existing test files are untouched.

Run with:  python tests/run_all.py
"""

from __future__ import annotations

import os
import unittest

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib import common
from resources.lib.constants import Empty, TAG_PAR_TVSUPD_FILE
from resources.lib.kodi.un import LIB
import resources.lib.repositories.dos as DOS


class BatchQTvsupdCase(helpers.AddonTestCase):
    """empty/truncated tvsupd degrades to ([], []) instead of ValueError."""

    def _write(self, content):
        os.makedirs(LIB.lib, exist_ok=True)
        DOS.file(TAG_PAR_TVSUPD_FILE, LIB.lib, content, f_rew=True)

    def test_empty_file_returns_empties(self):
        self._write(Empty)
        self.assertEqual(common.load_tvs_upd(), ([], []))

    def test_truncated_file_returns_empties(self):
        self._write("abc")
        self.assertEqual(common.load_tvs_upd(), ([], []))


if __name__ == "__main__":
    unittest.main()
