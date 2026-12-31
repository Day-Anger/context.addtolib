# tests/test_dos_relative_probe_posix.py
"""The missing-base rule is a Windows rule: on POSIX a leading separator is a
real absolute path.

    warning: [context.addtolib][dos] RELATIVE path in exists:
    [/storage/emulated/0/Android/data/org.xbmc.kodi/files/.kodi/userdata/
    addon_data/context.addtolib/lock_started]

Every path of the profile on that box starts with a single separator, so the
rule of r184 read all of them as a dropped base.  `exists` answered False and
`file` answered -1 after the probe, so `PlgMain.started()` could not create the
lock and every action of the service was skipped ("Action 10201 skipped (PlgMain
did not run)").  The rule now counts a single leading separator as a missing
base only where a drive is part of an absolute path - on Windows.

The join of an empty base is the fault the path cannot carry on POSIX: the
result is an absolute path at the root of the filesystem, so nothing in it says
the base was empty.  It is named where the path is built.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import os
from unittest import mock

import xbmc
import xbmcvfs

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib.repositories import dos as DOS

# The profile of box 3 as the log shows it.
POSIX_PROFILE = ('/storage/emulated/0/Android/data/org.xbmc.kodi/files/.kodi/'
                 'userdata/addon_data/context.addtolib')


class PosixProbeCase(helpers.AddonTestCase):

    def _lines(self) -> list:
        return [msg for msg, _level in xbmc.log_calls]

    def test_a_posix_absolute_path_is_not_relative(self):
        with mock.patch.object(os, 'sep', '/'):
            self.assertFalse(DOS.is_relative(POSIX_PROFILE + '/lock_started'))

    def test_exists_asks_the_vfs_for_a_posix_absolute_path(self):
        # Before the fix the probe refused the path and the VFS was never
        # asked, so the lock was read as absent on every run.
        with mock.patch.object(os, 'sep', '/'), \
             mock.patch.object(xbmcvfs, 'exists', return_value=True) as probe:
            self.assertTrue(DOS.exists(POSIX_PROFILE + '/lock_started'))
        probe.assert_called_once()
        self.assertEqual(xbmc.log_calls, [], f'log: {xbmc.log_calls}')

    def test_the_probe_does_not_fire_on_a_posix_absolute_path(self):
        # `file` refuses a relative path and names the caller; a POSIX absolute
        # path is not one, so nothing is refused and nothing is logged.
        with mock.patch.object(os, 'sep', '/'), \
             mock.patch.object(xbmcvfs, 'exists', return_value=True):
            self.assertFalse(DOS.probe_relative(POSIX_PROFILE + '/lock_started',
                                                'file'))
            self.assertEqual(xbmc.log_calls, [], f'log: {xbmc.log_calls}')

    def test_join_names_the_caller_of_an_empty_base_on_posix(self):
        # On POSIX the joined path is absolute, so the probe cannot read the
        # missing base from it; the empty argument is named where it is joined.
        with mock.patch.object(os, 'sep', '/'):
            joined = DOS.join('', 'tvs.pack')
        self.assertEqual(joined, '/tvs.pack', f'{joined}')
        self.assertEqual(len(xbmc.log_calls), 2, f'log: {xbmc.log_calls}')
        line = self._lines()[0]
        self.assertIn('EMPTY base in join', line, f'{line}')
        self.assertIn('/tvs.pack', line, f'{line}')
        self.assertIn('[context.addtolib]', line, f'{line}')

    def test_the_join_is_quiet_when_the_probe_can_name_the_caller(self):
        # On Windows the joined path is still relative and the probe at the use
        # site names the caller, so the join does not log it twice.
        joined = DOS.join('', 'tvs.pack')
        self.assertTrue(DOS.is_relative(joined), f'{joined}')
        self.assertEqual(xbmc.log_calls, [], f'log: {xbmc.log_calls}')

    def test_a_join_with_a_real_base_is_quiet_on_both_platforms(self):
        for sep in (os.sep, '/'):
            with mock.patch.object(os, 'sep', sep):
                DOS.join(POSIX_PROFILE, 'tvs.pack')
        self.assertEqual(xbmc.log_calls, [], f'log: {xbmc.log_calls}')

    def test_an_empty_name_after_a_real_base_is_the_directory_itself(self):
        # get_all_tvs lists the TV Shows root with LIB.tvs(Empty): join(dir, '')
        # is the directory, not a missing base. An empty base is logged as an empty
        # base, so the rule is the first argument only.
        for sep in (os.sep, '/'):
            with mock.patch.object(os, 'sep', sep):
                DOS.join(POSIX_PROFILE, '')
        self.assertEqual(xbmc.log_calls, [], f'log: {xbmc.log_calls}')


if __name__ == '__main__':
    import unittest
    unittest.main()
