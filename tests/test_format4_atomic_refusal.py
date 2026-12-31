# tests/test_format4_atomic_refusal.py
"""A run that refuses to write the index must not touch the library either.

The decision can say that the cloud dropped a show and the local copy goes with
it.  The merge must not apply that decision and then refuse to commit the index:
the local files get deleted, the base kept the directory, and the next run read
the same difference and deleted the show again.  That is a loop: every run removed the local copy, and re-adding it between the runs
changed nothing, because `locally_changed_dirs` only protects changes made while
the run is going.

The safety net is now judged from the decision, before anything is applied, so
the run either applies everything or nothing.  What still resolves the loop is a
run that reaches the commit: when the scan no longer sees the show, the missing
directory is a proven deletion, the index is written, and the next re-add reads
as a local addition and goes to the cloud.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import os

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.sync_format4 as fmt4
from resources.lib.constants import STYPE_MERGED
from resources.lib.repositories.pack import PackManifest

DIR = 'tvshows/the.rookie'
NAME = 'the.rookie.s07e01.strm'
TEXT = 'plugin://context.addtolib//?#strmtype=#10003&#strmfile=#x&#strmurl=#plugin://x'
MTIME = 1790447335.0


class _Transport:
    """A provider double: text objects and binary packs."""

    def __init__(self, text_objects=None, binary_objects=None):
        self.text = dict(text_objects or {})
        self.binary = dict(binary_objects or {})
        self.uploaded_text: list = []
        self.uploaded_binary: list = []
        self.deleted: list = []

    def exists(self, path):
        return path.lstrip('/') in self.text or path.lstrip('/') in self.binary

    def get_file(self, dbx_file, local_file):
        key = dbx_file.lstrip('/')
        if key not in self.text:
            return ''
        with open(local_file, 'w', encoding='utf-8') as out:
            out.write(self.text[key])
        return {'name': dbx_file}

    def send_file(self, local_file, dbx_file):
        with open(local_file, 'r', encoding='utf-8') as fh:
            self.text[dbx_file.lstrip('/')] = fh.read()
        self.uploaded_text.append(dbx_file)

    def put_binary(self, dbx_file, data):
        self.binary[dbx_file.lstrip('/')] = data
        self.uploaded_binary.append(dbx_file)

    def get_binary(self, dbx_file, local_file):
        key = dbx_file.lstrip('/')
        if key not in self.binary:
            raise OSError('missing: %s' % dbx_file)
        with open(local_file, 'wb') as out:
            out.write(self.binary[key])
        return len(self.binary[key])

    def listdir(self, dbx_path):
        prefix = dbx_path.strip('/') + '/'
        dirs = []
        files = []
        for key in list(self.text) + list(self.binary):
            if not key.startswith(prefix):
                continue
            name = key[len(prefix):]
            if '/' in name:
                dirs.append(name.split('/')[0])
            else:
                files.append(key)
        return dirs, files

    def delete(self, dbx_path):
        key = dbx_path.lstrip('/')
        self.text.pop(key, None)
        self.binary.pop(key, None)
        self.deleted.append(dbx_path)


class AtomicRefusalCase(helpers.AddonTestCase):

    def _sync(self, transport):
        obj = object.__new__(fmt4.Format4Sync)
        obj.dbx = transport
        obj.lib_dir = os.path.join(self.profile, 'LIB')
        obj.profile_dir = self.profile
        obj.template = None
        obj.lib_prefix = 'lib'
        obj._current_index = None
        obj.stage = None
        obj.step = None
        return obj

    def _local_tree(self, files):
        lib = os.path.join(self.profile, 'LIB', 'TV Shows', 'the.rookie')
        os.makedirs(lib, exist_ok=True)
        for name, text in files.items():
            path = os.path.join(lib, name)
            with open(path, 'w', encoding='utf-8') as fh:
                fh.write(text)
            os.utime(path, (MTIME, MTIME))
        return lib

    def _scan(self, lib):
        meta = {}
        digests = {}
        for name in os.listdir(lib):
            path = os.path.join(lib, name)
            st = os.stat(path)
            key = 'lib/' + DIR + '/' + name
            meta[key] = (st.st_mtime, st.st_size, path)
            digests[key] = 'md5-' + name
        return meta, digests

    def _cloud_index(self, generation=1, **dirs):
        manifest = PackManifest(generation=generation)
        for rel, files in dirs.items():
            manifest.set_dir(rel, 'sha1:stub', files)
        return manifest

    def _base(self, index):
        with open(os.path.join(self.profile, 'index4.base'), 'w',
                  encoding='utf-8') as fh:
            fh.write(index.to_document())

    def test_the_refusal_does_not_delete_the_local_copy(self):
        # The base knows the show, the cloud does not, this box does.  The
        # decision says the cloud wins and the local copy goes - and the merge
        # refuses to commit the index.  Both halves have to go together.
        base = self._cloud_index(**{DIR: {NAME: (MTIME, len(TEXT), 'md5')}})
        cloud = self._cloud_index()
        transport = _Transport(text_objects={'index4.base': cloud.to_document()})
        obj = self._sync(transport)
        lib = self._local_tree({NAME: TEXT})
        meta, digests = self._scan(lib)
        self._base(base)

        mode = obj.merge(meta, digests)

        self.assertEqual(mode, -3)
        self.assertTrue(os.path.exists(os.path.join(lib, NAME)),
                        'a run that does not write the index does not delete the show')
        self.assertNotIn('/index4.base', transport.uploaded_text,
                         'an index that would lose the library is not written')

    def test_a_run_that_reaches_the_commit_resolves_the_loop(self):
        # The show is gone from this box at the scan: that is a proven
        # deletion, the index is written, and the next re-add reads as a local
        # addition.  This is the run that ends the loop on box 2.
        base = self._cloud_index(**{DIR: {NAME: (MTIME, len(TEXT), 'md5')}})
        cloud = self._cloud_index()
        transport = _Transport(text_objects={'index4.base': cloud.to_document()})
        obj = self._sync(transport)
        lib = self._local_tree({})
        meta, digests = self._scan(lib)
        self._base(base)

        mode = obj.merge(meta, digests)

        self.assertEqual(mode, STYPE_MERGED,
                         'a directory the scan does not see is a deletion, not a loss')
        self.assertIn('/index4.base', transport.uploaded_text)
        with open(os.path.join(self.profile, 'index4.base'), 'r',
                  encoding='utf-8') as fh:
            index = PackManifest.from_document(fh.read())
        self.assertNotIn(DIR, index.dirs,
                         'the deleted show is gone from the committed index')


if __name__ == '__main__':
    import unittest
    unittest.main()
