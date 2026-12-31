# tests/test_path_setting_on_kodi22.py
"""A `type="path"` setting must be read the one way that works on 21 and 22.

the automatic backup died
with

    TypeError: Invalid setting type "string" for "libpath"
      act_autobackup -> act_backup -> common._backup -> _portable
      -> LIB.lib -> addon.libpath -> Settings.getString('libpath')

Kodi 22 validates the declared type inside `Settings.getString`; `path` has no
typed getter at all (the 22.0 stubs list getString/getBool/getInt/getNumber
only), and `Addon.getSetting()` returns the raw value on 21 and 22 alike.  So
the rule is one call, not a fallback chain: `getSetting` for path settings,
typed getters for everything else.

These tests also hold the contract that `Settings.getString` is never asked
for a path setting again - that call is what broke the backup.

Run with: python tests/run_all.py
"""
from __future__ import annotations

import os
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib.constants import TAG_PAR_SETDEF
from resources.lib.kodi.addon import CAddon


class PathSettingCase(helpers.AddonTestCase):
    def setUp(self):
        super().setUp()
        self.addon = CAddon()

    def test_a_custom_path_is_returned(self):
        custom = os.path.join(self.profile, 'custom')
        self.set_setting('libpath', custom)
        self.assertEqual(self.addon.libpath, custom)

    def test_the_default_marker_maps_to_the_profile(self):
        self.set_setting('libpath', TAG_PAR_SETDEF)
        self.assertEqual(self.addon.libpath, self.profile + os.sep)

    def test_the_backup_path_is_read_the_same_way(self):
        custom = os.path.join(self.profile, 'bkups')
        self.set_setting('bkuppath', custom)
        self.assertEqual(self.addon.BKUPPATH, custom)

    def test_settings_getstring_is_never_asked_for_a_path(self):
        # the exact call that raised on Kodi 22
        self.set_setting('libpath', os.path.join(self.profile, 'x'))
        error = TypeError('Invalid setting type "string" for "libpath"')
        with mock.patch.object(type(self.addon.settings), 'getString',
                               side_effect=error) as get_string:
            self.assertEqual(self.addon.libpath, os.path.join(self.profile, 'x'))
            self.addon.BKUPPATH
        get_string.assert_not_called()

    def test_the_raw_value_comes_from_the_legacy_accessor(self):
        custom = os.path.join(self.profile, 'legacy')
        self.set_setting('libpath', custom)
        with mock.patch.object(type(self.addon.addon), 'getSetting',
                               return_value=custom) as get_setting:
            self.assertEqual(self.addon.libpath, custom)
        get_setting.assert_called_once_with('libpath')

    def test_a_non_string_answer_does_not_leak(self):
        # a broken build answering None must not turn into a path of "None"
        with mock.patch.object(type(self.addon.addon), 'getSetting',
                               return_value=None):
            self.assertEqual(self.addon.libpath, '',
                             'an empty answer stays empty, it must not become "None"')
