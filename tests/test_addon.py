# tests/test_addon.py
"""Unit tests for resources/lib/kodi/addon.py (CAddon settings wrapper)."""

from __future__ import annotations

import os
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmcaddon

from resources.lib.exceptions import AddonError
from resources.lib.kodi.addon import CAddon


class TestCAddon(helpers.AddonTestCase):
    def setUp(self):
        super().setUp()
        self.addon = CAddon()

    def test_unknown_id_raises(self):
        saved = CAddon._addon_instance
        CAddon._addon_instance = None
        try:
            with mock.patch('xbmcaddon.Addon',
                            side_effect=RuntimeError('Unknown addon id')):
                with self.assertRaises(AddonError):
                    CAddon().addon
        finally:
            CAddon._addon_instance = saved

    def test_info_properties(self):
        self.assertEqual(self.addon.name, "Add to Lib")
        self.assertEqual(self.addon.id, "context.addtolib")
        self.assertEqual(self.addon.version, "2.0.0")

    def test_profile_translated(self):
        self.assertEqual(self.addon.profile, self.profile + os.sep)

    def test_libpath_default(self):
        # translatePath keeps the trailing separator of the profile path
        self.assertEqual(self.addon.libpath, self.profile + os.sep)

    def test_libpath_custom(self):
        custom = os.path.join(self.profile, "custom")
        self.set_setting("libpath", custom)
        self.assertEqual(self.addon.libpath, custom)

    def test_bkuppath_default(self):
        self.assertEqual(self.addon.BKUPPATH, self.profile + os.sep)

    def test_folder_settings(self):
        self.assertEqual(self.addon.mov_folder, "Movies")
        self.assertEqual(self.addon.tvs_folder, "TV Shows")

    def test_bool_settings(self):
        self.assertTrue(self.addon.COLORIZE)
        self.assertTrue(self.addon.BGUPD)
        self.assertTrue(self.addon.FASTBCKP)
        self.assertTrue(self.addon.SAVEONREST)
        self.assertTrue(self.addon.BKUPREMOLD)
        self.assertTrue(self.addon.USESRV)
        self.assertFalse(self.addon.USELFM)

    def test_int_settings(self):
        self.assertEqual(self.addon.BKUPNUM, 3)
        self.assertEqual(self.addon.LNKTIMEOUT, 20)

    def test_tlraw_localized(self):
        xbmcaddon._set_localized({30168: "Backup"})
        self.assertEqual(self.addon.tlraw(30168), "Backup")