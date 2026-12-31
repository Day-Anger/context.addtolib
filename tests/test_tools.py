# tests/test_tools.py
"""Tests for resources/lib/utils/tools.py (misc string/number helpers)."""

from __future__ import annotations

import time
import unittest

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib.constants import Empty  # noqa: E402
from resources.lib.utils import tools  # noqa: E402
from resources.lib.utils.tools import (  # noqa: E402
    get_uniqname, getdate, getdtcode, getunftime,
    inte, norm_name, sbool, set_cap, set_cap_all, set_lower, Struct, timefromsec,
)
from unittest import mock  # noqa: E402


class TestCaseHelpers(helpers.AddonTestCase):
    def test_set_lower(self):
        self.assertEqual(set_lower("ABC"), "abc")

    def test_set_cap(self):
        self.assertEqual(set_cap("abc"), "Abc")

    def test_set_cap_all(self):
        self.assertEqual(set_cap_all("abc def"), "Abc Def")

    def test_sbool_true_variants(self):
        self.assertTrue(sbool("True"))
        self.assertTrue(sbool("true"))

    def test_sbool_false_variants(self):
        self.assertFalse(sbool("False"))
        self.assertFalse(sbool("false"))
        self.assertFalse(sbool(""))
        self.assertFalse(sbool("1"))

    def test_norm_name_dot_to_space(self):
        self.assertEqual(norm_name("my.movie"), "My movie")

    def test_inte(self):
        self.assertEqual(inte(5), 5)
        self.assertEqual(inte("7"), 7)
        self.assertEqual(inte(0), 0)
        self.assertEqual(inte(""), 0)
        self.assertEqual(inte(None), 0)

    def test_timefromsec_with_hours(self):
        self.assertEqual(timefromsec(3661, "{:0>2}", ":"), ["01", ":", "01", ":", "01"])

    def test_timefromsec_without_hours(self):
        self.assertEqual(timefromsec(61, "{:0>2}", ":"), ["", "", "01", ":", "01"])

    def test_get_uniqname(self):
        self.assertEqual(get_uniqname("A", []), "A")
        self.assertEqual(get_uniqname("A", ["A"]), "A - 1")
        self.assertEqual(get_uniqname("A", ["A", "A - 1"]), "A - 2")

    def test_getdate_matches_strftime(self):
        # frozen timestamp - the old test compared getdate() to the
        # identical strftime expression (only validated the format constant)
        with mock.patch.object(tools.time, "strftime",
                               side_effect=lambda fmt, t=None: {
                                   '%y-%m-%d': '26-09-04',
                                   '%H-%M-%S': '12-30-45',
                               }[fmt]):
            self.assertEqual(getdate(), "26-09-04")

    def test_getunftime_matches_strftime(self):
        with mock.patch.object(tools.time, "strftime",
                               side_effect=lambda fmt, t=None: {
                                   '%y-%m-%d': '26-09-04',
                                   '%H-%M-%S': '12-30-45',
                               }[fmt]):
            self.assertEqual(getunftime(), "12-30-45")

    def test_getdtcode(self):
        self.assertEqual(getdtcode(0), Empty)
        self.assertEqual(getdtcode(1234567890), time.strftime("%d.%m.%y.%H.%M.%S", time.gmtime(1234567890)))

    def test_Struct(self):
        s = Struct()
        s.a = 1
        self.assertEqual(s.a, 1)


if __name__ == "__main__":
    unittest.main()