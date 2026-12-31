# tests/test_batch_y.py
"""Regression tests for Batch-Y (fatal-error propagation, js diagnostics).

Run with:  python tests/run_all.py
"""

from __future__ import annotations

import os
import unittest
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmc

from resources.lib.common import VideoLib
from resources.lib.constants import TAG_PAR_TVSPACK_FILE
from resources.lib.models.ctvsobj import TVS


class BatchYUnpackFatalCase(helpers.AddonTestCase):
    """resource exhaustion propagates instead of degrading into _unpack()."""

    def _tvs(self):
        return TVS(TAG_PAR_TVSPACK_FILE,
                   os.path.join(self.profile, "Show"), False)

    def test_memory_error_propagates(self):
        tvs = self._tvs()
        tvs.packed_data = "10015" + tvs._sep_ver + "X"
        with mock.patch.object(TVS, "_unpack10015",
                               side_effect=MemoryError("oom")):
            with self.assertRaises(MemoryError):
                tvs._unpack_by_version()

    def test_recursion_error_propagates(self):
        tvs = self._tvs()
        tvs.packed_data = "10015" + tvs._sep_ver + "X"
        with mock.patch.object(TVS, "_unpack10015",
                               side_effect=RecursionError("deep")):
            with self.assertRaises(RecursionError):
                tvs._unpack_by_version()

    def test_plain_corruption_still_falls_back(self):
        tvs = self._tvs()
        tvs.packed_data = tvs._sep_prt.join(["", "", "", "0"])
        tvs._unpack_by_version()  # must not raise
        self.assertEqual(tvs._sources, [])


class BatchYJsLogCase(helpers.AddonTestCase):
    """failed library queries leave a WARNING trace instead of silence."""

    def test_js_failure_logs_warning(self):
        vl = VideoLib()
        self.jsonrpc("vlib-y", '{"result": null}')
        self.assertEqual(vl._js('{"x": "vlib-y"}', "movies"), [])
        self.assertTrue(any("_js failed" in msg
                            for msg, level in xbmc.log_calls
                            if level == xbmc.LOGWARNING))


if __name__ == "__main__":
    unittest.main()
