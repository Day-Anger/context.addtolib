# tests/test_dos_interrupted_write.py
"""An interrupted atomic write must not leave a file unwritable forever.

`DOS.file2` stages the new content in `<path>.tmp`, moves the original to
`<path>.bak` and publishes the staged file.  A box was killed between those
two renames: `laactt` existed, `laactt.bak` existed, deleting the backup
failed, and from then on every write of `laactt` was refused with
"DOS stale backup blocks rewrite" - the file never changed again.

Two recoveries are tested here:

* a destination that is MISSING with a `.bak` beside it is the last good copy
  of a torn write - it is put back before the rewrite;
* a `.bak` the backend will not delete is moved aside instead of blocking the
  rewrite.  When even the move fails the write still refuses, so a backend
  that cannot do either can never lose the only copy by accident.

Run with: python tests/run_all.py
"""
from __future__ import annotations

import os
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib.constants import FRead
from resources.lib.repositories import dos as DOS


class InterruptedWriteCase(helpers.AddonTestCase):
    def _path(self, name='laactt'):
        return os.path.join(self._tmp, name)

    def _write_raw(self, path, text):
        with open(path, 'w', encoding='utf-8') as stream:
            stream.write(text)

    def _read_raw(self, path):
        with open(path, encoding='utf-8') as stream:
            return stream.read()

    def test_a_destination_left_aside_is_restored_before_the_rewrite(self):
        # torn write: the original was moved to .bak and the publish failed
        path = self._path()
        self._write_raw(path + '.bak', 'old')
        self.assertNotEqual(DOS.file2(path, 'new'), -1)
        self.assertEqual(self._read_raw(path), 'new')
        self.assertFalse(os.path.exists(path + '.bak'))
        self.assertFalse(os.path.exists(path + '.tmp'))

    def test_a_bak_that_cannot_be_deleted_is_moved_aside(self):
        path = self._path()
        self._write_raw(path, 'old')
        self._write_raw(path + '.bak', 'older')
        with mock.patch.object(DOS, 'delf', return_value=False):
            result = DOS.file2(path, 'new')
        self.assertNotEqual(result, -1, 'a live box must not lose the file')
        self.assertEqual(self._read_raw(path), 'new')
        stale = [name for name in os.listdir(self._tmp) if '.bak.stale-' in name]
        self.assertEqual(len(stale), 1, os.listdir(self._tmp))
        self.assertEqual(self._read_raw(os.path.join(self._tmp, stale[0])), 'older',
                         'the leftover copy is kept, not destroyed')

    def test_a_bak_that_can_neither_be_deleted_nor_moved_still_refuses(self):
        path = self._path()
        self._write_raw(path, 'old')
        self._write_raw(path + '.bak', 'older')
        real_rename = DOS.rename

        def failing_rename(src, dst):
            if src.endswith('.bak') and '.stale-' in dst:
                return False
            return real_rename(src, dst)

        with mock.patch.object(DOS, 'delf', return_value=False), \
                mock.patch.object(DOS, 'rename', side_effect=failing_rename):
            self.assertEqual(DOS.file2(path, 'new'), -1)
        self.assertEqual(self._read_raw(path), 'old', 'the old copy must survive')

    def test_a_normal_rewrite_leaves_nothing_behind(self):
        path = self._path()
        self._write_raw(path, 'old')
        self.assertNotEqual(DOS.file2(path, 'new'), -1)
        self.assertEqual(self._read_raw(path), 'new')
        self.assertEqual([name for name in os.listdir(self._tmp)
                          if name.startswith('laactt')], ['laactt'])

    def test_a_read_never_heals(self):
        # the recovery is a write-side rule: a read must not move files around
        path = self._path()
        self._write_raw(path + '.bak', 'old')
        self.assertEqual(DOS.file2(path, f_type=FRead), -1)
        self.assertTrue(os.path.exists(path + '.bak'))
