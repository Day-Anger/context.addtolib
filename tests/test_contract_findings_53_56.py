# tests/test_contract_findings_53_56.py
"""Regression coverage for provider selection and deterministic contracts."""

from __future__ import annotations

import datetime
import os
import unittest
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.relay as relay
import resources.lib.services.sync as sync_mod
from resources.lib import common
from resources.lib.utils import tools


class _WatchTransport:
    def __init__(self):
        self.deleted = []
        self.sent = []

    def delete(self, path):
        self.deleted.append(path)

    def send_file(self, local, remote):
        with open(local, encoding='utf-8') as stream:
            content = stream.read()
        self.sent.append((local, remote, content))


class WatchUploadCase(helpers.AddonTestCase):
    def test_the_watched_file_lives_at_the_root_of_the_cloud(self):
        # The finalize deletes the legacy area ('/LIB').  The watched
        # statuses have to survive it, so their file is not in there.
        canned = '#'.join('m%d' % index for index in range(24))
        with mock.patch.object(sync_mod, 'tl', return_value=canned):
            obj = sync_mod.DbxSync()
        self.assertEqual(obj.inf_dbx, '/watchsync')
        self.assertNotIn('/LIB', obj.inf_dbx)

    def test_watched_upload_is_not_satisfied_by_lock_send(self):
        obj = object.__new__(sync_mod.DbxSync)
        obj.inf_f_path = os.path.join(self.profile, 'watchsync')
        obj.inf_dbx = 'LIB/watchsync'
        with open(obj.inf_f_path, 'w', encoding='utf-8') as stream:
            stream.write('watched-records')
        transport = _WatchTransport()
        obj.dbx = transport

        obj._send_watched_file()

        self.assertEqual(transport.deleted, ['LIB/watchsync'])
        self.assertEqual(transport.sent,
                         [(obj.inf_f_path, 'LIB/watchsync', 'watched-records')])


class ProviderSelectionCase(helpers.AddonTestCase):
    def _make(self, provider):
        self.set_setting('syncprovider', provider)
        canned = '#'.join('m%d' % index for index in range(24))
        with mock.patch.object(sync_mod, 'tl', return_value=canned):
            return sync_mod.DbxSync()

    def test_google_provider_builds_google_transport(self):
        obj = self._make(0)
        self.assertTrue(obj.is_gdrive)
        self.assertEqual(obj.dbx.__class__.__name__, 'GDriveConnect')

    def test_dropbox_provider_builds_dropbox_transport(self):
        obj = self._make(1)
        self.assertFalse(obj.is_gdrive)
        self.assertEqual(obj.dbx.__class__.__name__, 'DropboxConnect')



class CloudTimestampCase(unittest.TestCase):
    def test_rfc3339_vectors_are_utc_epoch_values(self):
        expected = datetime.datetime(
            2023, 5, 22, 19, 13, 31, tzinfo=datetime.timezone.utc).timestamp()
        self.assertAlmostEqual(
            tools.parse_cloud_mtime('2023-05-22T19:13:31Z'), expected)
        self.assertAlmostEqual(
            tools.parse_cloud_mtime('2023-05-22T19:13:31.123Z'), expected + 0.123)
        self.assertEqual(tools.parse_cloud_mtime('not-a-timestamp'), 0.0)
        self.assertEqual(tools.parse_cloud_mtime(None), 0.0)


class DeterministicEnvironmentCase(unittest.TestCase):
    def test_backup_date_selection_can_be_checked_with_fixed_clock(self):
        fixed = (2026, 9, 24, 12, 0, 0, 0, 0, 0)
        with mock.patch.object(common.time, 'localtime', return_value=fixed):
            self.assertEqual(
                common.parse_backupname('atl.backup.26-09-24.12-30-00.CN.zip')[:3],
                ('2026', '09', '24'))
            self.assertEqual(
                common.parse_backupname('atl.backup.26-12-15.12-30-00.CN.zip')[:3],
                ('2015', '12', '26'))

    def test_empty_lan_candidates_fall_back_to_loopback(self):
        with mock.patch.object(relay, 'lan_ips', return_value=[]):
            self.assertEqual(relay.lan_ip(), '127.0.0.1')


if __name__ == '__main__':
    unittest.main()
