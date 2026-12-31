# tests/test_vfs_probe_sites.py
"""The modules that touch the VFS on their own refuse a relative path the same
way DOS does.

    warning: CreateLoader - unsupported protocol(addons) in
    addons://install/tvs.pack

The path that reached the VFS was a bare name, so nothing in it said who passed
it: on POSIX a join of an empty base is an absolute path and the path-based
probe cannot read the missing base from it.  The entry points that called the
VFS without the probe (`CZIP._extract_member`, `GUI.drop_qr_image`, the local
write of `gdrive`) now refuse the path the same way `dropboxapi` already did,
so the next run names the file and the line.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import os
import zipfile
from unittest import mock

import xbmc
import xbmcvfs

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib.kodi import gui as GUI
from resources.lib.repositories import dos as DOS
from resources.lib.repositories.zip import CZIP
from resources.lib.services import gdriveapi


class ProbeSiteCase(helpers.AddonTestCase):

    def _lines(self) -> list:
        return [msg for msg, _level in xbmc.log_calls]

    def _refused(self, api: str, path: str) -> None:
        # the line and the stack of the caller, as everywhere else in DOS
        self.assertEqual(len(xbmc.log_calls), 2, f'log: {xbmc.log_calls}')
        line = self._lines()[0]
        self.assertIn(f'RELATIVE path in {api}', line, f'{line}')
        self.assertIn(path, line, f'{line}')
        self.assertIn('[context.addtolib]', line, f'{line}')

    def test_unzip_refuses_a_relative_path(self):
        zpath = os.path.join(self.profile, 'p.zip')
        with zipfile.ZipFile(zpath, 'w') as zf:
            zf.writestr('tvs.pack', 'x')
        info = zipfile.ZipFile(zpath).infolist()[0]
        zr = CZIP(zpath, 'r')
        try:
            with mock.patch.object(xbmcvfs, 'File') as opener:
                self.assertEqual(zr._extract_member('', info, 'tvs.pack'), -1)
            opener.assert_not_called()
        finally:
            zr.close()
        self._refused('unzip', 'tvs.pack')

    def test_unzip_still_writes_an_absolute_path(self):
        zpath = os.path.join(self.profile, 'p.zip')
        with zipfile.ZipFile(zpath, 'w') as zf:
            zf.writestr('tvs.pack', 'x')
        info = zipfile.ZipFile(zpath).infolist()[0]
        zr = CZIP(zpath, 'r')
        try:
            with mock.patch.object(xbmcvfs, 'File') as opener:
                with mock.patch.object(os.path, 'exists', return_value=True):
                    zr._extract_member(self.profile, info, 'tvs.pack')
            opener.assert_called()
        finally:
            zr.close()
        self.assertEqual(xbmc.log_calls, [], f'log: {xbmc.log_calls}')

    def test_gdrive_refuses_a_relative_local_path(self):
        # The guard is before the network call: a path that cannot be written
        # must not cost a download.
        client = gdriveapi.GDriveConnect(0, 2, mock.Mock())
        with mock.patch.object(xbmcvfs, 'File') as opener:
            with self.assertRaises(gdriveapi.GdError):
                client.get_binary('/p/1', 'tvs.pack')
        opener.assert_not_called()

    def test_gdrive_still_writes_an_absolute_local_path(self):
        # `get_binary` calls `self._retry_call`, which `GDriveConnect` did not
        # have (only `DropboxConnect` did), so any absolute path raised
        # AttributeError and no pack could be fetched through Google.
        client = gdriveapi.GDriveConnect(0, 2, mock.Mock())
        target = os.path.join(self.profile, 'tvs.pack')
        with mock.patch.object(client, '_call', return_value=({}, b'body')):
            with mock.patch.object(xbmcvfs, 'File') as opener:
                with mock.patch.object(DOS, 'mkdirs', return_value=True):
                    self.assertEqual(client.get_binary('/p/1', target), 4)
        opener.assert_called()
        self.assertEqual(xbmc.log_calls, [], f'log: {xbmc.log_calls}')

    def test_drop_qr_image_refuses_a_relative_path(self):
        with mock.patch.object(xbmcvfs, 'delete') as removed:
            GUI.drop_qr_image('qr.png')
        removed.assert_not_called()
        self._refused('drop_qr_image', 'qr.png')

    def test_drop_qr_image_still_deletes_an_absolute_path(self):
        with mock.patch.object(xbmcvfs, 'delete') as removed:
            GUI.drop_qr_image(os.path.join(self.profile, 'qr.png'))
        removed.assert_called_once()
        self.assertEqual(xbmc.log_calls, [], f'log: {xbmc.log_calls}')


if __name__ == '__main__':
    import unittest
    unittest.main()
