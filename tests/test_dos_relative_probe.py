# tests/test_dos_relative_probe.py
"""A relative path is refused by every entry point, and the caller is named.

    15:27:36.994 warning: XFILE::CFileFactory::CreateLoader - unsupported
    protocol(script) in script://context.addtolib/tvs.pack

A file name without a directory is relative, so Kodi resolves it against the
running script and every read of it fails with that warning. `DOS` refused such
paths and logged the stack of the caller, but the log held no
"[dos] RELATIVE path" line - so the call went past the probe. The entry points
that lacked it (`delf`, `rmdir`, `mkdirs`) and the module that touches the VFS
on its own (`pack.apply_mtime`, which calls `translatePath` directly) now refuse
the path the same way, so the next run names the file and the line instead of
leaving the reader to guess.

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

from resources.lib.constants import FWrite
from resources.lib.repositories import dos as DOS
from resources.lib.repositories import pack


class RelativeProbeCase(helpers.AddonTestCase):

    def _lines(self) -> list:
        return [msg for msg, _level in xbmc.log_calls]

    def _refused(self, api: str, path: str) -> None:
        # the line and the stack of the caller - the path alone never says
        # who asked for it, so both have to be there
        self.assertEqual(len(xbmc.log_calls), 2, f'log: {xbmc.log_calls}')
        line = self._lines()[0]
        self.assertIn(f'RELATIVE path in {api}', line, f'{line}')
        self.assertIn(path, line, f'{line}')
        self.assertIn('[context.addtolib]', line, f'{line}')

    def test_delf_refuses_a_relative_path(self):
        with mock.patch.object(xbmcvfs, 'delete') as removed:
            self.assertFalse(DOS.delf('tvs.pack'))
        removed.assert_not_called()
        self._refused('delf', 'tvs.pack')

    def test_rmdir_refuses_a_relative_path(self):
        with mock.patch.object(xbmcvfs, 'rmdir') as removed:
            self.assertFalse(DOS.rmdir('Show'))
        removed.assert_not_called()
        self._refused('rmdir', 'Show')

    def test_mkdirs_refuses_a_relative_path(self):
        with mock.patch.object(xbmcvfs, 'mkdirs') as created:
            self.assertFalse(DOS.mkdirs('Show'))
        created.assert_not_called()
        self._refused('mkdirs', 'Show')

    def test_a_relative_path_of_the_index_is_refused_by_apply_mtime(self):
        # The manifest names "tvshows/<show>/tvs.pack"; a directory the index
        # lost leaves the bare name, which is a relative path.
        with mock.patch.object(xbmcvfs, 'translatePath') as translated:
            self.assertFalse(pack.apply_mtime('tvs.pack', 1000.0))
        translated.assert_not_called()
        self._refused('apply_mtime', 'tvs.pack')

    def test_an_absolute_path_still_works(self):
        name = 'tvs.pack'
        DOS.file(name, self.profile, 'x', FWrite)
        self.assertTrue(DOS.delf(os.path.join(self.profile, name)))
        self.assertEqual(xbmc.log_calls, [], f'log: {xbmc.log_calls}')

    def test_apply_mtime_still_works_on_an_absolute_path(self):
        name = 'tvs.pack'
        DOS.file(name, self.profile, 'x', FWrite)
        full = os.path.join(self.profile, name)
        self.assertTrue(pack.apply_mtime(full, 1000.0))
        self.assertEqual(int(os.path.getmtime(full)), 1000)

    def test_an_empty_path_is_not_reported_as_relative(self):
        # An empty path is not a relative one - the callers that pass it are
        # not the ones this probe is looking for, and the VFS is still asked
        # for it as before.
        with mock.patch.object(xbmcvfs, 'delete', return_value=False) as removed:
            self.assertFalse(DOS.delf(''))
        removed.assert_called_once()
        self.assertEqual(xbmc.log_calls, [], f'log: {xbmc.log_calls}')

    def test_a_file_name_without_a_directory_names_its_caller(self):
        # DOS.file must not answer -1 silently when the directory was empty, so
        # the caller that handed the pack name alone could not be found.
        with mock.patch.object(xbmcvfs, 'File') as opener:
            self.assertEqual(DOS.file('tvs.pack', '', 'x', FWrite), -1)
        opener.assert_not_called()
        self._refused('file', 'tvs.pack')

    def test_a_join_of_an_empty_base_is_a_missing_base(self):
        # DOS.join(Empty, name) puts a separator in front, which must not look
        # absolute to the probe while Kodi resolved it against the add-on.
        joined = DOS.join('', 'tvs.pack')
        self.assertTrue(DOS.is_relative(joined), f'{joined}')
        with mock.patch.object(xbmcvfs, 'exists', return_value=True) as probe:
            # the answer is False whatever the VFS says - the point is that the
            # VFS is not asked at all and the caller is named
            self.assertFalse(DOS.exists(joined))
        probe.assert_not_called()
        self._refused('exists', joined)

    def test_a_unc_path_is_still_absolute(self):
        self.assertFalse(DOS.is_relative('\\\\server\\share\\Show\\tvs.pack'))

    def test_the_probe_is_reachable_from_outside_dos(self):
        # pack.py refuses the path through DOS.probe_relative, so both sides
        # use the same rule and the same logged line.
        self.assertTrue(DOS.probe_relative('Show/tvs.pack', 'apply_mtime'))
        self._refused('apply_mtime', 'Show/tvs.pack')
        self.assertFalse(DOS.probe_relative(os.path.join(self.profile, 'x'),
                                            'apply_mtime'))
        self.assertEqual(len(xbmc.log_calls), 2, f'log: {xbmc.log_calls}')


if __name__ == '__main__':
    import unittest
    unittest.main()
