# tests/test_batch_o.py
"""Regression tests for Batch-O (backup-name range validation).

get_li single-read is behavior-identical under a stable container
position (ListitemNoWrap(0) == idx - pos for idx=None) - the fix only
closes a TOCTOU window that no deterministic unit test can open; the
existing li/li2 tests pin the addressing. get_params cleanup is
a pure equivalent rewrite covered by the existing ctx tests.
Existing test files are untouched.

Run with:  python tests/run_all.py
"""

from __future__ import annotations

import unittest

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib import common


class BatchOBackupnameRangeCase(helpers.AddonTestCase):
    """out-of-range month/day degrades to the zeros date."""

    def test_month_99_day_99_returns_zeros(self):
        self.assertEqual(
            common.parse_backupname("atl.backup.2026-99-99.12-30-00.CN.zip"),
            ("2000", "00", "00", "12", "30", "00", "CN"),
        )

    def test_month_13_returns_zeros(self):
        self.assertEqual(
            common.parse_backupname("atl.backup.15-13-26.12-30-00.CN.zip"),
            ("2000", "00", "00", "12", "30", "00", "CN"),
        )

    def test_day_zero_returns_zeros(self):
        self.assertEqual(
            common.parse_backupname("atl.backup.26-00-15.12-30-00.CN.zip"),
            ("2000", "00", "00", "12", "30", "00", "CN"),
        )


if __name__ == "__main__":
    unittest.main()
