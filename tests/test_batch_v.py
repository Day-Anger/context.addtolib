# tests/test_batch_v.py
"""Regression tests for Batch-V (starter logging, jsp vid_curr default).

The py2-branch removals (e/esys/chains) are behavior-identical on
Python 3 - pinned by the existing deecode/tools tests. Existing test
files are untouched.

Run with:  python tests/run_all.py
"""

from __future__ import annotations

import unittest
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmc
import xbmcaddon

from resources.lib.constants import TAG_TTL_NM

# lfm_service formats TAG_TTL_NM at import time - register the "%s"
# template BEFORE that import so this module also runs standalone
# (same module-level pattern as test_ctx.py / test_lfm.py)
xbmcaddon._set_localized({TAG_TTL_NM: "Add to %s"})

import lfm_service  # noqa: E402  (root service module)
import li  # noqa: E402  (root standalone module, like ctx.py does)
import resources.lib.models.li2_ as li2_  # noqa: E402


class BatchVStarterLogCase(helpers.AddonTestCase):
    """starter failures reach kodi.log instead of only toast + profile file."""

    def test_starter_failure_logged(self):
        with mock.patch("lfm_service.context.PlgMain",
                        side_effect=RuntimeError("x")):
            lfm_service.starter()  # must not raise
        self.assertTrue(any("starter failed" in msg
                            for msg, _level in xbmc.log_calls))


class BatchVJspCurrCase(helpers.AddonTestCase):
    """get_only_nexts works on jsp-mode instances (no live current item)."""

    FILES = ('{"result":{"files":['
             '{"label":"A","file":"plugin://a","filetype":"file"},'
             '{"label":"B","file":"plugin://b","filetype":"file"}]}}')

    def test_li_jsp_getonlynexts_no_crash(self):
        self.jsonrpc("Files.GetDirectory", self.FILES)
        vi = li.VidItems("plugin://d", "S")
        self.assertEqual(vi.get_only_nexts(), [])

    def test_li2_jsp_getonlynexts_no_crash(self):
        self.jsonrpc("Files.GetDirectory", self.FILES)
        vi = li2_.VidItems("plugin://d", "S")
        self.assertEqual(vi.get_only_nexts(), [])


if __name__ == "__main__":
    unittest.main()
