# tests/test_harness_write_boundary.py
r"""The mock must not write to the machine's filesystem.

The mock writes through translatePath, so a path that has no root of its own is
resolved against the process CWD (a relative path) or, on Windows, against the
current DRIVE ROOT (a path that starts with a separator but carries no drive).
DOS.join(Empty, 'LIB', Empty, 'Show') gives '\LIB\Show' - a test that wrote
through it created D:\LIB\Show\tvs.pack on the machine, outside the test
profile. The boundary refuses such paths and records the refusal.

An absolute path the test created itself (its own temp dir) is test data and
must stay allowed - several tests use tempfile.TemporaryDirectory().

Run with:  python tests/run_all.py
"""

from __future__ import annotations

import os
import tempfile
import unittest

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmcvfs  # noqa: E402
from resources.lib.constants import TAG_PAR_LIB_FOLDER  # noqa: E402
from resources.lib.kodi.addon import CAddon  # noqa: E402
from resources.lib.repositories import dos as DOS  # noqa: E402
from resources.lib.repositories.lib import LibPaths  # noqa: E402


class HarnessWriteBoundaryCase(helpers.AddonTestCase):
    def test_a_write_inside_the_test_profile_is_allowed(self):
        target = os.path.join(self.profile, 'ok.txt')
        with xbmcvfs.File(target, 'w') as stream:
            stream.write('x')
        self.assertTrue(os.path.exists(target))
        self.assertEqual(xbmcvfs.refused_writes, [])

    def test_a_relative_write_is_refused_and_nothing_is_created(self):
        with self.assertRaises(OSError):
            xbmcvfs.File('LIB/Show/tvs.pack', 'w')
        self.assertEqual([('File', 'LIB/Show/tvs.pack')], xbmcvfs.refused_writes)
        self.assertFalse(os.path.exists(os.path.join(os.getcwd(), 'LIB')))

    def test_a_drive_relative_path_is_refused(self):
        # The exact shape that produced D:\LIB\Show\tvs.pack: an empty libpath
        # and an empty TV Shows folder name, so the join has no root.
        lib = LibPaths(CAddon(), TAG_PAR_LIB_FOLDER)
        self.set_setting('libpath', '')
        self.set_setting('fldrtvs', '')
        path = lib.tvs('Show')
        self.assertTrue(DOS.is_relative(path), path)
        self.assertFalse(xbmcvfs.mkdirs(path))
        self.assertEqual([('mkdirs', path)], xbmcvfs.refused_writes)
        self.assertFalse(os.path.exists(os.path.abspath(path)))

    def test_the_test_keeps_its_own_absolute_temp_dir(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertTrue(xbmcvfs.mkdirs(os.path.join(root, 'sub')))
            self.assertEqual(xbmcvfs.refused_writes, [])

    def test_delete_and_rename_also_refuse_a_path_without_a_root(self):
        self.assertFalse(xbmcvfs.delete('LIB/Show/tvs.pack'))
        self.assertFalse(xbmcvfs.rename('LIB/Show/tvs.pack', 'LIB/Show/tvs.bak'))
        self.assertEqual([('delete', 'LIB/Show/tvs.pack'),
                          ('rename', 'LIB/Show/tvs.bak')],
                         xbmcvfs.refused_writes)


if __name__ == '__main__':
    unittest.main()
