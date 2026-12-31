# tests/test_deecode.py
"""Tests for resources/lib/utils/deecode.py (path encodings).

Pure functions: ``de``/``e``/``ede``/``jede``/``esys``. On Python 3 the
encode/decode helpers are effectively identity functions, but the bytes
fallbacks (UnicodeDecodeError / AttributeError) are still exercised.
"""

from __future__ import annotations

import unittest

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib.utils.deecode import de, e, ede, esys, jede  # noqa: E402


class TestDe(helpers.AddonTestCase):
    def test_str_returns_unchanged(self):
        self.assertEqual(de("abc"), "abc")

    def test_bytes_utf8_decodes(self):
        self.assertEqual(de("привет".encode("utf-8")), "привет")

    def test_bytes_non_utf8_returns_unchanged(self):
        raw = b"\xff\xfe\x00"
        self.assertEqual(de(raw), raw)


class TestE(helpers.AddonTestCase):
    def test_str_returns_unchanged(self):
        self.assertEqual(e("abc"), "abc")

    def test_ede_identity(self):
        self.assertEqual(ede("abc"), "abc")

    def test_jede_maps_ede(self):
        self.assertEqual(list(jede("a", "b")), ["a", "b"])

    def test_esys_returns_unchanged(self):
        self.assertEqual(esys("abc"), "abc")


if __name__ == "__main__":
    unittest.main()