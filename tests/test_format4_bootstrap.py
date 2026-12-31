# tests/test_format4_bootstrap.py
"""Format 4: a cloud with no index.

With the old protocol gone there is no other way to read a cloud that has
no index, so the merge has to decide what an absent index means.  Two
different states look the same from the outside:

  the cloud is empty          -> this box writes the first index, and the
                                 library it holds is the master;
  the index is there but cannot be read -> nothing is applied, or the scan
                                 of one box would replace the index both
                                 boxes share.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import os
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.sync_format4 as fmt4
from resources.lib.constants import STYPE_NO_SYNC, STYPE_UPLOAD

DIR = 'tvshows/the.rookie'
NAME = 'the.rookie.s07e01.strm'
TEXT = 'plugin://context.addtolib//?#strmtype=#10003&#strmfile=#x&#strmurl=#plugin://x'
MTIME = 1790447335.0


class _Transport:
    """A provider double: text objects and binary packs."""

    def __init__(self, text_objects=None):
        self.text = dict(text_objects or {})
        self.binary: dict = {}
        self.uploaded_text: list = []
        self.uploaded_binary: list = []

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


class BootstrapCase(helpers.AddonTestCase):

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

    def test_an_empty_cloud_is_bootstrapped_from_the_local_tree(self):
        transport = _Transport()
        obj = self._sync(transport)
        lib = self._local_tree({NAME: TEXT})
        meta, digests = self._scan(lib)

        mode = obj.merge(meta, digests)

        self.assertEqual(mode, STYPE_UPLOAD)
        self.assertEqual(len(transport.uploaded_binary), 1,
                         'the pack of the directory was not published')
        self.assertIn('/index4.base', transport.uploaded_text,
                      'the first index was not committed')
        entry = fmt4.PackManifest.from_document(
            transport.text['index4.base']).get_dir(DIR)
        self.assertIsNotNone(entry, 'the index does not name the directory')
        self.assertIn(NAME, entry['files'])

    def test_an_unreadable_index_is_not_read_as_an_empty_cloud(self):
        # The index is in the cloud and cannot be decoded.  Bootstrapping
        # here would replace the index both boxes share with the scan of
        # this box, so the run refuses.
        transport = _Transport({'index4.base': 'not a document',
                                'format4': '4'})
        obj = self._sync(transport)
        lib = self._local_tree({NAME: TEXT})
        meta, digests = self._scan(lib)

        with mock.patch('xbmc.log'):
            mode = obj.merge(meta, digests)

        self.assertEqual(mode, -3)
        self.assertNotIn('/index4.base', transport.uploaded_text,
                         'the shared index must not be overwritten')
        self.assertEqual(transport.uploaded_binary, [],
                         'nothing is applied when the index cannot be read')

    def test_a_failed_read_is_not_read_as_an_empty_cloud(self):
        # Box 3 has no format4 marker: the marker probe answers nothing, so
        # the index file itself is the only thing that says this cloud is in
        # format 4.  When the read of that file fails, the run must refuse -
        # a failed read and an empty cloud look the same from the outside,
        # and only one of them may be bootstrapped.
        class _FailingRead(_Transport):
            def get_file(self, dbx_file, local_file):
                raise OSError('network')

        transport = _FailingRead({'index4.base': '{"generation": 1103}'})
        obj = self._sync(transport)
        lib = self._local_tree({NAME: TEXT})
        meta, digests = self._scan(lib)

        with mock.patch('xbmc.log'):
            mode = obj.merge(meta, digests)

        self.assertEqual(mode, -3)
        self.assertNotIn('/index4.base', transport.uploaded_text,
                         'the shared index must not be replaced by this scan')
        self.assertEqual(transport.uploaded_binary, [])

    def test_a_probe_that_fails_is_not_an_answer(self):
        # The same rule one level down: a probe that cannot answer is not
        # proof of an empty cloud.
        class _FailingProbe(_Transport):
            def exists(self, path):
                raise OSError('network')

        obj = self._sync(_FailingProbe())
        with mock.patch('xbmc.log'):
            mode = obj.merge({}, {})

        self.assertEqual(mode, -3)

    def test_an_empty_scan_does_not_publish_an_empty_index(self):
        # A scan that found nothing is not a master: the other box would
        # read an empty index as "the library is gone" and delete its shows.
        transport = _Transport()
        obj = self._sync(transport)
        self._local_tree({})

        mode = obj.merge({}, {})

        self.assertEqual(mode, STYPE_NO_SYNC)
        self.assertNotIn('/index4.base', transport.uploaded_text)
        self.assertEqual(transport.uploaded_binary, [])


if __name__ == '__main__':
    import unittest

    unittest.main()
