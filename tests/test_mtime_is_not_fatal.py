# tests/test_mtime_is_not_fatal.py
"""A filesystem that refuses file times must not lose the transfer.

every pack was
downloaded and unpacked (`unzip=17 names=17`), and every directory was then
thrown away because ONE file's mtime could not be set:

    utime failed: [.../packstage/tvshows_нейровася/tvs.pack]
      [Errno 1] Operation not permitted

Android's sdcardfs denies `utimes` on the shared volume.  The merge compares
CONTENT - the size and the md5 of a file - so the time is a nicety: the
refusal is reported once and the directory stays.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import os
import zipfile
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.repositories.pack as pack_mod
import resources.lib.services.sync_format4 as fmt4


class MtimeCase(helpers.AddonTestCase):
    def _path(self, name='x.strm'):
        return os.path.join(self.profile, 'LIB', 'TV Shows', 'the.rookie', name)

    def setUp(self):
        super().setUp()
        pack_mod._mtime_refused = False

    def test_a_refusal_is_reported_once_and_answers_false(self):
        with mock.patch.object(pack_mod.os, 'utime',
                               side_effect=OSError(1, 'Operation not permitted')), \
                mock.patch.object(pack_mod.xbmc, 'log') as log:
            self.assertFalse(pack_mod.apply_mtime(self._path('a'), 1790447335.0))
            self.assertFalse(pack_mod.apply_mtime(self._path('b'), 1790447335.0))
        self.assertEqual(log.call_count, 1, 'the same fact, said once')

    def test_the_refusal_names_the_path_and_the_error(self):
        with mock.patch.object(pack_mod.os, 'utime',
                               side_effect=OSError(1, 'Operation not permitted')), \
                mock.patch.object(pack_mod.xbmc, 'log') as log:
            pack_mod.apply_mtime(self._path('a.strm'), 1790447335.0)
        message = log.call_args[0][0]
        self.assertIn('refuses file times', message)
        self.assertIn('Operation not permitted', message)
        # the refusal is a property of the volume, not a fault of the run:
        # nothing is lost, so it must not read as an error in the log
        self.assertEqual(log.call_args[0][1], pack_mod.xbmc.LOGINFO)

    def _pack(self, names):
        path = os.path.join(self.profile, 'sample.zip')
        with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as archive:
            for name in names:
                archive.writestr(name, 'plugin://x')
        return path

    def _files(self, names):
        return {name: (1790447335.0, len('plugin://x'), 'md5-' + name)
                for name in names}

    def test_extract_pack_keeps_the_files_when_the_time_is_refused(self):
        names = ['a.strm', 'b.strm']
        dest = os.path.join(self.profile, 'stage', 'one')
        os.makedirs(dest, exist_ok=True)
        with mock.patch.object(pack_mod, 'apply_mtime', return_value=False):
            result = pack_mod.extract_pack(self._pack(names), dest,
                                           self._files(names))
        self.assertEqual(result, len(names))
        self.assertEqual(sorted(os.listdir(dest)), names)

    def test_apply_keeps_the_files_when_the_time_is_refused(self):
        names = ['a.strm', 'b.strm']
        stage = os.path.join(self.profile, 'stagelive')
        os.makedirs(stage, exist_ok=True)
        for name in names:
            with open(os.path.join(stage, name), 'w', encoding='utf-8') as fh:
                fh.write('plugin://x')
        live = os.path.join(self.profile, 'live')
        obj = object.__new__(fmt4.Format4Sync)
        obj.lib_dir = live
        obj._current_index = None
        obj.local_changed = False
        with mock.patch.object(fmt4, 'apply_mtime', return_value=False):
            self.assertTrue(obj._apply(stage, '', self._files(names)))
        self.assertEqual(sorted(os.listdir(live)), names)


if __name__ == '__main__':
    import unittest
    unittest.main()
