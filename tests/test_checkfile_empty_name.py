# tests/test_checkfile_empty_name.py
"""An empty name names no show, so checkfile must not build a path from it.

    warning: [context.addtolib][dos] EMPTY base in join:
    [/storage/emulated/0/atl-lib/LIB/TV Shows/] from
    ['/storage/emulated/0/atl-lib/LIB/TV Shows', '']
    warning: CreateLoader - unsupported protocol(addons) in
    addons://install/tvs.pack

The service run has no container: `PlgMain(action)` calls `set_li()` with no
arguments, which goes to `norm_init()` and reads the current listitem live.  In
a background thread there is no window, so `vid_curr`, `vid_link` and the item
list are empty, `vid_folder_name_def` stays empty, and `checkfile` joined the
empty name with the TV Shows root and asked the VFS for `<root>/tvs.pack`.  On
POSIX that path is absolute, so the relative-path probe cannot name it - the
empty name is what has to be refused, and it is refused where the path is built.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import os
from unittest import mock

import xbmc

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib.common import checkfile
from resources.lib.constants import TAG_CON_VID
from resources.lib.kodi.un import LIB
from resources.lib.repositories import dos as DOS


class _Items:
    """A folder item of a background run: no current listitem, no listing."""

    vid_c_path = 'videodb://tvshows/titles/the.rookie'
    vid_is_folder = True
    vid_f_path = ''
    vid_folder_name_def = ''
    vid_curr = ''
    vid_path = ''
    vid_link = ''


class EmptyNameCase(helpers.AddonTestCase):

    def _link_table(self):
        lt = mock.Mock()
        lt.find.return_value = None
        return lt

    def test_an_empty_name_does_not_ask_the_vfs(self):
        with mock.patch.object(DOS, 'exists', return_value=False) as asked:
            result = checkfile(_Items(), self._link_table(), recurse=False)
        asked.assert_not_called()
        self.assertEqual(xbmc.log_calls, [], f'log: {xbmc.log_calls}')
        self.assertFalse(result[0], 'an empty name finds no show')
        self.assertEqual(result[2], '', f'path: {result[2]}')
        self.assertEqual(result[1], TAG_CON_VID, f'container: {result[1]}')

    def test_a_name_that_is_there_still_resolves(self):
        # The guard only skips the names that are not there.
        items = _Items()
        items.vid_folder_name_def = 'the.rookie'
        with mock.patch.object(DOS, 'exists', return_value=True) as asked:
            result = checkfile(items, self._link_table(), recurse=False)
        self.assertTrue(result[0], 'the show folder of a named item is found')
        self.assertEqual(result[2], LIB.tvs('the.rookie'), f'path: {result[2]}')
        self.assertTrue(asked.called, 'the VFS is asked for a real name')

    def test_a_name_that_is_there_is_used_and_the_empty_ones_are_skipped(self):
        items = _Items()
        items.vid_curr = 'the.rookie'

        def exists(path):
            return path == LIB.tvs('the.rookie') + os.sep + 'tvs.pack'

        with mock.patch.object(DOS, 'exists', side_effect=exists):
            result = checkfile(items, self._link_table(), recurse=False)
        self.assertTrue(result[0], f'result: {result}')
        self.assertEqual(result[2], LIB.tvs('the.rookie'), f'path: {result[2]}')
        self.assertEqual(xbmc.log_calls, [], f'log: {xbmc.log_calls}')


if __name__ == '__main__':
    import unittest
    unittest.main()
