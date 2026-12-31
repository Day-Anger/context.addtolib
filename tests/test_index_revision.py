# tests/test_index_revision.py
"""The Dropbox transport answers the revision the index cache is keyed by.

`cloud_index` asks for the remote revision before downloading a 165 KB
document and reads its local copy when the revision did not change.  The
answer has to be stable and has to degrade to "ask me nothing" when the
transport cannot tell - an unknown revision costs the download, never a
wrong index.

Run with: python tests/run_all.py
"""

from __future__ import annotations

from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.dropboxapi as dropboxapi
from resources.lib.services.dbxv2 import DbxNotFound


class FileRevisionCase(helpers.AddonTestCase):
    def _connect(self, answer):
        obj = dropboxapi.DropboxConnect(0, 2, mock.Mock())

        def _call(method, *args, **kwargs):
            if isinstance(answer, Exception):
                raise answer
            return answer

        obj._call = _call
        return obj

    def test_the_revision_is_the_answer_to_the_metadata_call(self):
        obj = self._connect({'rev': '015abc', 'size': 169456})
        self.assertEqual(obj.file_revision('index4.base'), '015abc')

    def test_a_build_without_a_revision_uses_the_content_hash(self):
        obj = self._connect({'content_hash': 'abc123'})
        self.assertEqual(obj.file_revision('index4.base'), 'abc123')

    def test_a_build_with_neither_uses_size_and_time(self):
        obj = self._connect({'size': 169456,
                             'server_modified': '2026-11-25T10:00:00Z'})
        self.assertEqual(obj.file_revision('index4.base'),
                         '169456:2026-11-25T10:00:00Z')

    def test_a_missing_file_has_no_revision(self):
        obj = self._connect(DbxNotFound('index4.base'))
        self.assertEqual(obj.file_revision('index4.base'), '')

    def test_a_failed_call_has_no_revision(self):
        obj = self._connect(RuntimeError('network'))
        with self.assertRaises(RuntimeError):
            # the transport raises; cloud_index turns it into "no revision"
            obj.file_revision('index4.base')

    def test_an_answer_without_useful_fields_has_no_revision(self):
        obj = self._connect({'name': 'index4.base'})
        self.assertEqual(obj.file_revision('index4.base'), '')
