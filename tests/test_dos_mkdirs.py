# tests/test_dos_mkdirs.py
"""DOS.mkdirs must mean "make sure this directory exists".

the first file downloaded into a sync staging dir created it,
and the second file raised
  DbxError: cannot create local directory: ...\\SYNC_TMP.linktable\\linktable
because xbmcvfs.mkdirs() reports False for a directory that already exists
and the caller treated that as fatal.  The test mock must not return True in
that case, so the whole class of bug stays invisible to the suite.
"""
from __future__ import annotations

import os

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmcvfs
from resources.lib.repositories import dos


class DosMkdirsCase(helpers.AddonTestCase):
    def _path(self, *parts):
        return os.path.join(self.profile, 'mk', *parts)

    def test_creates_a_new_directory(self):
        target = self._path('fresh')
        self.assertFalse(os.path.isdir(target))
        self.assertTrue(dos.mkdirs(target))
        self.assertTrue(os.path.isdir(target))

    def test_existing_directory_is_success_not_failure(self):
        target = self._path('again')
        self.assertTrue(dos.mkdirs(target))
        # Kodi reports False here; callers must still see success
        self.assertTrue(dos.mkdirs(target))
        self.assertTrue(dos.mkdirs(target))

    def test_nested_existing_path_is_success(self):
        deep = self._path('a', 'b', 'c')
        self.assertTrue(dos.mkdirs(deep))
        self.assertTrue(dos.mkdirs(self._path('a')))
        self.assertTrue(dos.mkdirs(self._path('a', 'b')))

    def test_real_failure_is_still_reported(self):
        blocked = self._path('blocked')
        os.makedirs(blocked, exist_ok=True)
        # a file where a directory is needed: mkdirs cannot succeed
        os.makedirs(self._path('as', 'dir'), exist_ok=True)
        with open(os.path.join(blocked, 'child'), 'w', encoding='utf-8') as f:
            f.write('x')
        # a path whose parent is a file cannot be created
        under_file = os.path.join(blocked, 'child', 'deeper')
        self.assertFalse(dos.mkdirs(under_file))

    def test_injected_failure_is_reported(self):
        target = self._path('injected')
        original = xbmcvfs._fail_mkdirs_prefixes
        xbmcvfs._fail_mkdirs_prefixes = list(original) + [
            xbmcvfs.translatePath(target)]
        try:
            self.assertFalse(dos.mkdirs(target))
        finally:
            xbmcvfs._fail_mkdirs_prefixes = original

    def test_mock_mirrors_kodi_and_refuses_an_existing_dir(self):
        # guards the fidelity of the mock itself: if this ever goes back to
        # returning True, the suite stops seeing real Kodi's behaviour
        target = self._path('mockcheck')
        self.assertTrue(xbmcvfs.mkdirs(target))
        self.assertFalse(xbmcvfs.mkdirs(target))
