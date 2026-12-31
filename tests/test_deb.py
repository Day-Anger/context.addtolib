# tests/test_deb.py
"""Unit tests for deb.py (exception log writer)."""

from __future__ import annotations

import os

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import deb


class TestDeb(helpers.AddonTestCase):
    def test_addraise_writes_utf8_log(self):
        logfile = os.path.join(self.profile, "_errors_")
        try:
            raise ValueError("boom")
        except ValueError:
            deb.addraise(logfile)
        self.assertTrue(os.path.exists(logfile))
        with open(logfile, encoding="utf-8") as f:
            content = f.read()
        self.assertIn("ValueError", content)
        self.assertIn("boom", content)
        self.assertIn("Traceback", content)

    def test_addraise_rotates_oversized_log(self):
        # Regression: _errors_ must not grow unboundedly; now
        # it is rotated when it exceeds the cap.
        logfile = os.path.join(self.profile, "_errors_")
        with open(logfile, "wb") as f:
            f.write(b"x" * (deb._MAX_LOG_SIZE + 1))
        try:
            raise RuntimeError("rotate-me")
        except RuntimeError:
            deb.addraise(logfile)
        self.assertLess(os.path.getsize(logfile), deb._MAX_LOG_SIZE)
        with open(logfile, encoding="utf-8") as f:
            self.assertIn("rotate-me", f.read())