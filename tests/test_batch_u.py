# tests/test_batch_u.py
"""Regression tests for Batch-U (logger robustness, ext strip, join
contract, dead-string removal, rescanfull cancel paths).

Run with:  python tests/run_all.py
"""

from __future__ import annotations

import os
import unittest
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import context_ex
import deb
import resources.lib.constants as CONST
from resources.lib import common
from resources.lib.constants import TAG_MNU_SRCMAN
from resources.lib.kodi.comps import PATTERN, Comps


class BatchUDebRobustCase(helpers.AddonTestCase):
    """the crash-logger never masks the original exception."""

    def test_addraise_unwritable_path_does_not_raise(self):
        try:
            raise RuntimeError("orig")
        except RuntimeError:
            deb.addraise(os.path.join(self.profile, "no-such-dir",
                                      "_errors_"))


class BatchUExtStripCase(helpers.AddonTestCase):
    """4-char extensions strip like shorter ones."""

    def _stripped(self, name):
        c = Comps(name)
        c.sub(PATTERN.file_remove_ext)
        return c()

    def test_mpeg_stripped(self):
        self.assertEqual(self._stripped("Show.mpeg"), "Show")

    def test_rmvb_stripped(self):
        self.assertEqual(self._stripped("Show.rmvb"), "Show")

    def test_mkv_still_stripped(self):
        self.assertEqual(self._stripped("Show.mkv"), "Show")

    def test_extensionless_unchanged(self):
        self.assertEqual(self._stripped("Show"), "Show")


class BatchUJoinInputCase(helpers.AddonTestCase):
    """join_tvs filters instead of mutating the caller's list."""

    def test_input_list_not_mutated(self):
        given = ["a", "main", "b"]
        with mock.patch("resources.lib.common.CTVS.TVS"), \
             mock.patch("resources.lib.common.DOS.delf"), \
             mock.patch("resources.lib.common.DOS.copyfls"):
            common.join_tvs(given, "main", "", mock.Mock())
        self.assertEqual(given, ["a", "main", "b"])


class BatchUDeadStringsCase(helpers.AddonTestCase):
    """removed dead TAG_* constants stay out."""

    DEAD = ("TAG_DLG_OK", "TAG_DLG_NX", "TAG_DLG_PR", "TAG_DLG_SUPPRES",
            "TAG_TTL_ADDMOV", "TAG_TTL_POSHLP", "TAG_TTL_CAST",
            "TAG_TTL_SEASON", "TAG_TTL_DBXCOPY", "TAG_TTL_DBXPASTE")

    def test_dead_consts_absent(self):
        for name in self.DEAD:
            self.assertFalse(hasattr(CONST, name), name)


class BatchURescanfullCase(helpers.AddonTestCase):
    """rescanfull cancel/empty paths return without side effects."""

    def test_confirm_decline_returns(self):
        with mock.patch("context_ex.confirm", return_value=False):
            result = context_ex.PlgMain.mnu_rescanfull(mock.Mock())
        self.assertEqual(result, TAG_MNU_SRCMAN)

    def test_empty_library_returns(self):
        with mock.patch("context_ex.confirm", return_value=True), \
             mock.patch("context_ex.get_all_tvs", return_value=([], [])):
            result = context_ex.PlgMain.mnu_rescanfull(mock.Mock())
        self.assertEqual(result, TAG_MNU_SRCMAN)


if __name__ == "__main__":
    unittest.main()
