# tests/test_batch_r.py
"""Regression tests for Batch-R (mkdirs warning, ext-alias pin).

The dead store removal, the wider get_jsp catch (same outcomes) and the
crc log line are behavior-identical or log-only on hard-to-build paths -
covered by the existing suite. The started() non-numeric-lock report
was declined (inte() is total, no crash possible).
Existing test files are untouched.

Run with:  python tests/run_all.py
"""

from __future__ import annotations

import unittest
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmc

import li  # noqa: E402  (root standalone module, like ctx.py does)
from resources.lib.constants import TAG_PAR_VIDEOSEXT
import resources.lib.repositories.dos as DOS


class BatchRDiagLogCase(helpers.AddonTestCase):
    """mkdirs failure leaves a WARNING trace instead of silence."""

    def test_mkdirs_failure_logs_warning(self):
        with mock.patch(
            "resources.lib.repositories.dos.xbmcvfs.mkdirs",
            side_effect=OSError("disk full"),
        ):
            DOS.mkdirs("some/path")
        warns = [
            msg for msg, level in xbmc.log_calls
            if level == xbmc.LOGWARNING and "some/path" in msg
        ]
        self.assertTrue(warns)


class BatchRExtAliasCase(helpers.AddonTestCase):
    """li.PAR_VIDEOSEXT stays in sync with constants."""

    def test_li_ext_alias_matches_constants(self):
        self.assertEqual(li.PAR_VIDEOSEXT, list(TAG_PAR_VIDEOSEXT))


if __name__ == "__main__":
    unittest.main()
