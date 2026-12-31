# tests/test_persistence_integrity_batch.py
"""Regression tests for fail-closed current persistence documents."""

from __future__ import annotations

import os
import unittest
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib.models.call import PlayersTable
import resources.lib.services.dropboxapi as dropboxapi
import resources.lib.services.gdriveapi as gdriveapi
import resources.lib.services.sync as sync_mod
from resources.lib.persistence import encode_document


class _CorruptRemote:
    def __init__(self, document: str) -> None:
        self.document = document

    def get_file(self, remote, local):
        os.makedirs(os.path.dirname(local), exist_ok=True)
        with open(local, 'w', encoding='utf-8') as stream:
            stream.write(self.document)

    def send_file(self, local, remote):
        return None

    def delete(self, path):
        return None

    def exists(self, path):
        return False

    def join(self, *parts):
        return '/'.join(parts)


class CurrentDocumentIntegrityCase(helpers.AddonTestCase):
    def _sync(self, document: str) -> sync_mod.DbxSync:
        canned = '#'.join('m%d' % index for index in range(24))
        with mock.patch.object(sync_mod, 'tl', return_value=canned):
            obj = sync_mod.DbxSync()
        obj.dbx = _CorruptRemote(document)
        return obj

    def test_fractional_integer_fields_fail_closed(self):
        document = encode_document('TVS_PACK', 10016, {
            'seq': 0,
            'sources': [['Name', 'plugin://s', 1.5, 'False', '01', 2, 'False']],
            'folders': [], 'episodes': [],
        })
        path = os.path.join(self.profile, 'Show')
        os.makedirs(path, exist_ok=True)
        with open(os.path.join(path, 'tvs.pack'), 'w', encoding='utf-8') as stream:
            stream.write(document)
        from resources.lib.constants import TAG_PAR_TVSPACK_FILE
        from resources.lib.models.ctvsobj import TVS
        obj = TVS(TAG_PAR_TVSPACK_FILE, path, True)
        self.assertTrue(obj._pack_corrupt)



    def test_missing_pttable_does_not_reuse_previous_rows(self):
        table = PlayersTable()
        table.p_table = [['old', '1']]
        table.load_table()
        self.assertEqual(table.p_table, [])

    def test_failed_token_write_rolls_back_provider_memory(self):
        dropbox = object.__new__(dropboxapi.DropboxConnect)
        dropbox._refresh = 'old-refresh'
        dropbox._access = 'old-access'
        dropbox._access_expires_at = 123.0
        dropbox.app_key = 'app'
        dropbox.token_path = self.profile
        dropbox.token_file = 'dropbox_access_token'
        with mock.patch.object(dropboxapi.DOS, 'file', return_value=-1):
            self.assertFalse(dropbox._store_refresh({
                'refresh_token': 'new-refresh', 'access_token': 'new-access',
                'expires_in': 3600,
            }))
        self.assertEqual(dropbox._refresh, 'old-refresh')
        self.assertEqual(dropbox._access, 'old-access')
        self.assertEqual(dropbox._access_expires_at, 123.0)

        google = object.__new__(gdriveapi.GDriveConnect)
        google._refresh = 'old-refresh'
        google._access = 'old-access'
        google._access_expires_at = 123.0
        google.client_id = 'client'
        google.token_path = self.profile
        google.token_file = 'gdrive_access_token'
        with mock.patch.object(gdriveapi.DOS, 'file', return_value=-1):
            self.assertFalse(google._store_refresh({
                'refresh_token': 'new-refresh', 'access_token': 'new-access',
                'expires_in': 3600,
            }))
        self.assertEqual(google._refresh, 'old-refresh')
        self.assertEqual(google._access, 'old-access')
        self.assertEqual(google._access_expires_at, 123.0)




if __name__ == '__main__':
    unittest.main()
