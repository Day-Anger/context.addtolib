# tests/test_format4_content.py
"""Format 4: the content phase.

Upload builds one pack per changed directory and names it after the
logical content; download unpacks into a staging directory, validates it
against the manifest and only then writes the live directory - with the
mtimes the manifest carries, never the ones the ZIP member has.
"""

from __future__ import annotations

import os

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.repositories.dos as DOS
import resources.lib.services.sync_format4 as fmt4
from resources.lib.repositories.pack import PackManifest

DIR = 'tvshows/the.rookie'
NAME = 'the.rookie.s07e01.strm'
TEXT = 'plugin://context.addtolib//?#strmtype=#10003&#strmfile=#x&#strmurl=#plugin://x'


class _Transport:
    """A provider that keeps the uploaded bytes in memory."""

    def __init__(self):
        self.objects: dict = {}
        self.uploads: list = []

    def put_binary(self, dbx_file, data):
        self.objects[dbx_file] = data
        self.uploads.append(dbx_file)

    def get_binary(self, dbx_file, local_file):
        data = self.objects.get(dbx_file)
        if data is None:
            raise OSError('missing: %s' % dbx_file)
        with open(local_file, 'wb') as out:
            out.write(data)
        return len(data)


class ContentPhaseCase(helpers.AddonTestCase):

    def _sync(self, transport):
        obj = object.__new__(fmt4.Format4Sync)
        obj.dbx = transport
        obj.lib_dir = os.path.join(self.profile, 'LIB')
        obj.profile_dir = self.profile
        obj.template = None
        obj.lib_prefix = 'lib'
        return obj

    def _local_tree(self):
        lib = os.path.join(self.profile, 'LIB', 'TV Shows', 'the.rookie')
        os.makedirs(lib, exist_ok=True)
        path = os.path.join(lib, NAME)
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(TEXT)
        os.utime(path, (1790447335, 1790447335))
        return lib, path

    def _scan(self, path):
        st = os.stat(path)
        key = 'lib/' + DIR + '/' + NAME
        return {key: (st.st_mtime, st.st_size, path)}, {key: 'md5hex'}

    def test_upload_packs_the_directory_and_updates_the_index(self):
        transport = _Transport()
        obj = self._sync(transport)
        _lib, path = self._local_tree()
        meta, digests = self._scan(path)
        index = PackManifest(generation=1)

        new_index = obj.content_upload({DIR}, meta, digests, index)

        self.assertEqual(len(transport.uploads), 1)
        self.assertTrue(transport.uploads[0].startswith('/packs/'))
        entry = new_index.get_dir(DIR)
        self.assertIsNotNone(entry)
        self.assertTrue(entry['pack'].startswith('sha1:'))
        self.assertIn(NAME, entry['files'])
        # the fingerprint carries the mtime, so the round trip can restore it
        self.assertAlmostEqual(entry['files'][NAME][0], 1790447335, places=3)
        self.assertEqual(new_index.generation, 2)

    def test_the_pack_holds_the_file(self):
        transport = _Transport()
        obj = self._sync(transport)
        _lib, path = self._local_tree()
        meta, digests = self._scan(path)
        obj.content_upload({DIR}, meta, digests, PackManifest(generation=1))
        data = list(transport.objects.values())[0]
        import io
        import zipfile
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            self.assertEqual(zf.namelist(), [NAME])

    def test_download_restores_the_files_with_the_manifest_mtime(self):
        transport = _Transport()
        obj = self._sync(transport)
        _lib, path = self._local_tree()
        meta, digests = self._scan(path)
        index = PackManifest(generation=1)
        new_index = obj.content_upload({DIR}, meta, digests, index)

        # the cloud side is now the uploaded pack; drop the local copy
        os.remove(path)
        applied = obj.content_download({DIR}, new_index)
        self.assertEqual(applied, [DIR])
        self.assertTrue(os.path.exists(path))
        with open(path, 'r', encoding='utf-8') as fh:
            self.assertEqual(fh.read(), TEXT)
        # the mtime comes from the manifest, not from the ZIP member
        self.assertAlmostEqual(os.path.getmtime(path), 1790447335, delta=0.5)

    def test_a_missing_pack_is_not_applied(self):
        transport = _Transport()
        obj = self._sync(transport)
        index = PackManifest(generation=1)
        index.set_dir(DIR, 'sha1:missing', {NAME: (1790447335.0, 10, 'x')})
        applied = obj.content_download({DIR}, index)
        self.assertEqual(applied, [])

    def test_the_upload_keeps_the_untouched_directories(self):
        transport = _Transport()
        obj = self._sync(transport)
        _lib, path = self._local_tree()
        meta, digests = self._scan(path)
        index = PackManifest(generation=1)
        index.set_dir('other', 'sha1:keep', {'x.strm': (1.0, 2, 'aa')})
        new_index = obj.content_upload({DIR}, meta, digests, index)
        self.assertEqual(new_index.get_dir('other')['pack'], 'sha1:keep')

    def test_the_pack_name_follows_the_content(self):
        transport = _Transport()
        obj = self._sync(transport)
        _lib, path = self._local_tree()
        meta, digests = self._scan(path)
        first = obj.content_upload({DIR}, meta, digests, PackManifest(generation=1))
        second = obj.content_upload({DIR}, meta, digests, PackManifest(generation=1))
        self.assertEqual(first.get_dir(DIR)['pack'], second.get_dir(DIR)['pack'])

    def test_a_local_addition_survives_the_download(self):
        # the pack does not carry the new episode, but it lives in the same
        # directory - applying the pack must not delete it
        transport = _Transport()
        obj = self._sync(transport)
        _lib, path = self._local_tree()
        meta, digests = self._scan(path)
        index = PackManifest(generation=1)
        new_index = obj.content_upload({DIR}, meta, digests, index)

        addition = os.path.join(_lib, 'the.rookie.s07e02.strm')
        with open(addition, 'w', encoding='utf-8') as fh:
            fh.write('new episode')
        os.remove(path)
        obj.content_download({DIR}, new_index)
        self.assertTrue(os.path.exists(addition),
                        'the local addition was deleted by the download')

    def test_a_file_the_cloud_dropped_is_removed_locally(self):
        transport = _Transport()
        obj = self._sync(transport)
        _lib, path = self._local_tree()
        meta, digests = self._scan(path)
        index = PackManifest(generation=1)
        new_index = obj.content_upload({DIR}, meta, digests, index)
        # the cloud dropped the file: it is not in the pack any more
        new_index.set_dir(DIR, new_index.pack_of(DIR), {})
        applied = obj.content_download({DIR}, new_index, to_delete_local=[DIR + '/' + NAME])
        self.assertEqual(applied, [DIR])
        self.assertFalse(os.path.exists(path))

    def test_the_staging_directory_is_cleaned_up(self):
        transport = _Transport()
        obj = self._sync(transport)
        _lib, path = self._local_tree()
        meta, digests = self._scan(path)
        index = PackManifest(generation=1)
        new_index = obj.content_upload({DIR}, meta, digests, index)
        os.remove(path)
        obj.content_download({DIR}, new_index)
        staging = obj._staging_dir(DIR)
        self.assertFalse(DOS.exists(staging), 'the staging tree was left behind')
