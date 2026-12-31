# tests/test_lib.py
"""Unit tests for resources/lib/repositories/lib.py (LIB paths)."""

from __future__ import annotations

import os

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib.kodi.un import LIB


class TestLibPaths(helpers.AddonTestCase):
    def test_libpath_defaults_to_profile(self):
        # translatePath keeps the trailing separator of the profile path
        self.assertEqual(LIB.libpath, self.profile + os.sep)

    def test_lib(self):
        self.assertEqual(LIB.lib, os.path.join(self.profile, "LIB"))

    def test_mov(self):
        self.assertEqual(LIB.mov, os.path.join(self.profile, "LIB", "Movies"))

    def test_tvsf(self):
        self.assertEqual(LIB.tvsf, os.path.join(self.profile, "LIB", "TV Shows"))

    def test_tvs(self):
        self.assertEqual(
            LIB.tvs("Show"), os.path.join(self.profile, "LIB", "TV Shows", "Show")
        )

    def test_names(self):
        self.assertEqual(LIB.mov_name(), "Movies")
        self.assertEqual(LIB.tvs_name(), "TV Shows")