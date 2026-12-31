# tests/test_digest_cache.py
"""The local scan reuses the hashes of the files it has already hashed.

The scan is the biggest phase of a sync and it must not read every file twice
(raw bytes for the merge, the portable form for the index).  It now computes
the portable hash once and keeps it between the runs, keyed by size and mtime:
a weak box stopped spending minutes per run on it and holding the cloud lock
for that whole time.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import json
import os
import time
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.repositories.dos as DOS
import resources.lib.services.sync as sync_mod
from resources.lib.constants import FRead, FWrite, TAG_PAR_DIGESTCACHE_FILE
from resources.lib.kodi.un import LIB, addon
from resources.lib.repositories.pack import portable_digest


def _make_sync():
    canned = '#'.join('m%d' % i for i in range(24))
    with mock.patch.object(sync_mod, 'tl', return_value=canned):
        return sync_mod.DbxSync()


class ScanDigestCase(helpers.AddonTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.obj = _make_sync()
        self.obj.vdb_sync_loacal_dir = LIB.lib
        self.obj.vdb_sync_dbx_dir = 'LIB'
        self.obj.vdb_template = ('.strm',)
        self.show = os.path.join(LIB.lib, 'TV Shows', 'probe')
        os.makedirs(self.show, exist_ok=True)
        self.ep = os.path.join(self.show, 'probe.s01e01.strm')
        self._write(self.ep, 'plugin://probe/1\n')
        self.cache_path = os.path.join(addon.profile, TAG_PAR_DIGESTCACHE_FILE)

    @staticmethod
    def _write(path: str, text: str, age: float = 30.0) -> None:
        DOS.file2(path, text, f_type=FWrite, f_rew=True)
        stamp = time.time() - age
        os.utime(path, (stamp, stamp))

    def _scan(self):
        return self.obj._scan_local_meta()

    def _key(self, full: str | None = None) -> str:
        rel = (full or self.ep).replace(self.obj.vdb_sync_loacal_dir, '')
        return self.obj._canon_dbx_rel(self.obj.vdb_sync_dbx_dir + '/' + rel)

    def _cache_document(self) -> dict:
        return json.loads(DOS.file2(self.cache_path, f_type=FRead))

    def test_the_hash_is_the_portable_one(self):
        _local, digests, unreadable = self._scan()
        self.assertEqual(unreadable, set())
        expected = portable_digest('plugin://probe/1\n'.encode('utf-8'))
        self.assertEqual(digests[self._key()], expected)

    def test_the_second_scan_reuses_the_hash_instead_of_reading(self):
        self._scan()  # fills the cache
        reads = []
        real = DOS.file2

        def spy(full_path, *args, **kwargs):
            reads.append(full_path)
            return real(full_path, *args, **kwargs)

        with mock.patch.object(sync_mod.DOS, 'file2', side_effect=spy):
            _local, digests, _unreadable = self._scan()
        self.assertNotIn(self.ep, reads)
        self.assertIn(self._key(), digests)

    def test_a_changed_size_is_read_again(self):
        _local, before, _unreadable = self._scan()
        self._write(self.ep, 'plugin://probe/1\nmore\n')
        _local, after, _unreadable = self._scan()
        self.assertNotEqual(before[self._key()], after[self._key()])

    def test_a_new_mtime_is_read_again(self):
        _local, before, _unreadable = self._scan()
        self._write(self.ep, 'plugin://probe/1\n')  # same content, new mtime
        reads = []
        real = DOS.file2

        def spy(full_path, *args, **kwargs):
            reads.append(full_path)
            return real(full_path, *args, **kwargs)

        with mock.patch.object(sync_mod.DOS, 'file2', side_effect=spy):
            _local, after, _unreadable = self._scan()
        self.assertIn(self.ep, reads)
        self.assertEqual(before[self._key()], after[self._key()])

    def test_a_file_written_around_the_cache_build_is_read_again(self):
        # the file is written just before the scan, so its entry carries a
        # racy mtime: a change in the same second could keep it
        self._write(self.ep, 'plugin://probe/1\n', age=0.0)
        self._scan()  # the cache is written now
        reads = []
        real = DOS.file2

        def spy(full_path, *args, **kwargs):
            reads.append(full_path)
            return real(full_path, *args, **kwargs)

        with mock.patch.object(sync_mod.DOS, 'file2', side_effect=spy):
            _local, _digests, _unreadable = self._scan()
        self.assertIn(self.ep, reads)

    def test_a_corrupt_cache_does_not_stop_the_scan(self):
        DOS.file2(self.cache_path, 'not json at all', f_type=FWrite, f_rew=True)
        _local, digests, _unreadable = self._scan()
        self.assertIn(self._key(), digests)

    def test_a_cache_of_another_library_root_is_dropped(self):
        self._scan()
        document = self._cache_document()
        document['root'] = '/somewhere/else'
        DOS.file2(self.cache_path, json.dumps(document), f_type=FWrite,
                  f_rew=True)
        reads = []
        real = DOS.file2

        def spy(full_path, *args, **kwargs):
            reads.append(full_path)
            return real(full_path, *args, **kwargs)

        with mock.patch.object(sync_mod.DOS, 'file2', side_effect=spy):
            self._scan()
        self.assertIn(self.ep, reads)

    def test_a_deleted_file_leaves_the_cache(self):
        second = os.path.join(self.show, 'probe.s01e02.strm')
        self._write(second, 'plugin://probe/2\n')
        self._scan()
        self.assertIn(self._key(second), self._cache_document()['files'])
        os.remove(second)
        self._scan()
        files = self._cache_document()['files']
        self.assertNotIn(self._key(second), files)
        self.assertIn(self._key(), files)

    def test_an_empty_scan_does_not_publish_an_empty_cache(self):
        self._scan()
        saved = DOS.file2(self.cache_path, f_type=FRead)
        cache = sync_mod._DigestCache(self.cache_path, LIB.lib)
        cache.save()  # nothing scanned (e.g. an unmounted library)
        self.assertEqual(DOS.file2(self.cache_path, f_type=FRead), saved)
