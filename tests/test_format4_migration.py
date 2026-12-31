# tests/test_format4_migration.py
"""Format 4: publishing the index from the local tree.

prepare builds the packs from the local tree and commits the index - this
is what a box does when the cloud has no index, and what the user can ask
for on purpose.  An empty scan publishes nothing: an empty index would
read as "the library is gone" on the other box.
"""

from __future__ import annotations

import io
import os
import zipfile

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.sync_format4 as fmt4
from resources.lib.repositories.zip import PACK_STAMP

DIR = 'tvshows/the.rookie'
NAME = 'the.rookie.s07e01.strm'
TEXT = 'plugin://context.addtolib//?#strmtype=#10003&#strmfile=#x&#strmurl=#plugin://x'
MTIME = 1790447335.0


class _Transport:
    def __init__(self):
        self.text: dict = {}
        self.binary: dict = {}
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

    def delete(self, dbx_path):
        self.deleted.append(dbx_path)


class MigrationCase(helpers.AddonTestCase):

    def _sync(self, transport):
        obj = object.__new__(fmt4.Format4Sync)
        obj.dbx = transport
        obj.lib_dir = os.path.join(self.profile, 'LIB')
        obj.profile_dir = self.profile
        obj.template = None
        obj.lib_prefix = 'lib'
        obj._current_index = None
        return obj

    def _local_tree(self):
        lib = os.path.join(self.profile, 'LIB', 'TV Shows', 'the.rookie')
        os.makedirs(lib, exist_ok=True)
        path = os.path.join(lib, NAME)
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(TEXT)
        os.utime(path, (MTIME, MTIME))
        return lib, path

    def _scan(self, path):
        st = os.stat(path)
        key = 'lib/' + DIR + '/' + NAME
        return {key: (st.st_mtime, st.st_size, path)}, {key: 'md5-' + NAME}

    def test_prepare_uploads_the_packs_and_publishes_the_index(self):
        transport = _Transport()
        obj = self._sync(transport)
        _lib, path = self._local_tree()
        meta, digests = self._scan(path)

        index = obj.prepare_migration(meta, digests)

        self.assertEqual(len(transport.uploaded_binary), 1)
        self.assertTrue(transport.uploaded_binary[0].startswith('/packs/'))
        self.assertIn('/index4.base', transport.uploaded_text)
        self.assertIn('/format4', transport.uploaded_text)
        entry = index.get_dir(DIR)
        self.assertIsNotNone(entry)
        self.assertIn(NAME, entry['files'])
        # the name keeps its original spelling
        self.assertIn('tvshows/the.rookie', index.dirs)

    def test_the_marker_is_not_published_when_the_commit_fails(self):
        """The marker is what tells the other boxes the cloud is format4.

        Published before the index is committed, a failed commit left the cloud
        claiming format4 with an index that is not the one this box built.
        """
        class FailingIndex(_Transport):
            def send_file(self, local_file, dbx_file):
                if dbx_file.lstrip('/') == 'index4.base':
                    raise OSError('index upload failed')
                return super().send_file(local_file, dbx_file)

        transport = FailingIndex()
        obj = self._sync(transport)
        _lib, path = self._local_tree()
        meta, digests = self._scan(path)
        obj.prepare_migration(meta, digests)
        self.assertNotIn('/format4', transport.uploaded_text)

    def test_prepare_leaves_the_legacy_area_alone(self):
        transport = _Transport()
        obj = self._sync(transport)
        _lib, path = self._local_tree()
        meta, digests = self._scan(path)
        obj.prepare_migration(meta, digests)
        self.assertEqual(transport.deleted, [],
                         'the legacy area must survive the migration')

    def test_the_pack_holds_the_file(self):
        transport = _Transport()
        obj = self._sync(transport)
        _lib, path = self._local_tree()
        meta, digests = self._scan(path)
        obj.prepare_migration(meta, digests)
        data = list(transport.binary.values())[0]
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            self.assertEqual(zf.namelist(), [NAME])
            self.assertEqual(zf.infolist()[0].date_time, PACK_STAMP)



