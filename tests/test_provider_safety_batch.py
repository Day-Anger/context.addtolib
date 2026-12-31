# tests/test_provider_safety_batch.py
"""Regression coverage for provider write, duplicate, and retry safety."""

from __future__ import annotations

import os
import time
import unittest
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.constants as constants_mod
import resources.lib.repositories.dos as DOS
import resources.lib.services.dropboxapi as dropboxapi
import resources.lib.services.gdrive as gdrive
import resources.lib.services.gdriveapi as gdriveapi
import resources.lib.services.sync as sync_mod
from resources.lib.services.sync import DbxSync


class _RemoteLock:
    def __init__(self):
        self.content = None

    def exists(self, path):
        return self.content is not None

    def join(self, *parts):
        return '/'.join(parts)

    def send_file(self, local, remote):
        with open(local, encoding='utf-8') as stream:
            self.content = stream.read()

    def get_file(self, remote, local):
        raise OSError('not found: ' + remote)


class ThrottleCeilingCase(helpers.AddonTestCase):
    """A server-suggested Retry-After must not pin a per-file loop."""

    def test_dropbox_sleeps_at_most_the_ceiling(self):
        client = object.__new__(dropboxapi.DropboxConnect)
        client.limit_time = 0
        client.limit_count = 1
        calls = []

        def fail():
            calls.append(1)
            raise dropboxapi.DbxError(429, 'transient', 'slow down',
                                       300.0, retryable=True)

        with mock.patch.object(dropboxapi, 'wait') as wait:
            with self.assertRaises(dropboxapi.DbxError):
                client._retry_call(fail)
        self.assertEqual(len(calls), 2)
        # every pause stays inside the ceiling - the pacing and the
        # throttle wait that follow a 429 are pauses of their own
        for call in wait.call_args_list:
            self.assertLessEqual(call[0][0], constants_mod.MAX_RETRY_AFTER)
        self.assertIn(constants_mod.MAX_RETRY_AFTER,
                      [call[0][0] for call in wait.call_args_list],
                      'the server asked for longer than the ceiling')

    def test_google_sleeps_at_most_the_ceiling(self):
        client = mock.Mock()
        client.limit_time = 0
        client.limit_count = 1

        @gdriveapi.limit_decorator
        def fail(self):
            raise gdrive.GdError(429, 'transient', 'slow down',
                                 300.0, retryable=True)

        with mock.patch.object(gdriveapi, 'wait') as wait:
            with self.assertRaises(gdrive.GdError):
                fail(client)
        self.assertEqual(wait.call_args[0][0], constants_mod.MAX_RETRY_AFTER)

    def test_ordinary_backoff_still_applies(self):
        client = object.__new__(dropboxapi.DropboxConnect)
        client.limit_time = 5
        client.limit_count = 1

        def fail():
            raise dropboxapi.DbxError(500, 'transient', 'oops',
                                      0.0, retryable=True)

        with mock.patch.object(dropboxapi, 'wait') as wait:
            with self.assertRaises(dropboxapi.DbxError):
                client._retry_call(fail)
        sleeps = [call[0][0] for call in wait.call_args_list]
        self.assertIn(5, sleeps, 'the exponential backoff was lost')

    def test_retry_is_logged_not_silent(self):
        client = object.__new__(dropboxapi.DropboxConnect)
        client.limit_time = 1
        client.limit_count = 1

        def fail():
            raise dropboxapi.DbxError(429, 'transient', 'slow down',
                                      1.0, retryable=True)

        with mock.patch.object(dropboxapi, 'wait'):
            with mock.patch.object(dropboxapi.xbmc, 'log') as log:
                with self.assertRaises(dropboxapi.DbxError):
                    client._retry_call(fail)
        self.assertTrue(log.called,
                        'a silent retry is indistinguishable from a hang')

    def test_get_file_skips_the_metadata_pre_check(self):
        client = object.__new__(dropboxapi.DropboxConnect)
        client._v2 = mock.Mock()
        client._v2.download.side_effect = dropboxapi.DbxNotFound('/x')
        client._call = lambda meth, *a, **k: meth(*a, **k)
        client.progstepfnc = None
        client.progmsg = ''
        client.exists = mock.Mock(side_effect=AssertionError('pre-check ran'))
        self.assertEqual(client.get_file('/x', '/local/x'), '')
        self.assertFalse(client._v2.get_metadata.called)


class ProviderSafetyCase(helpers.AddonTestCase):
    def test_google_update_content_sends_bearer_auth(self):
        client = gdrive.GdClient('client', 'secret')
        captured = {}

        def request(method, url, data=None, headers=None):
            captured.update(method=method, url=url, data=data, headers=headers)
            return 200, {}, b'{"id":"file-id"}'

        with mock.patch.object(client, '_request', side_effect=request):
            result = client.update_content('secret-token', 'file-id', b'payload')
        self.assertEqual(result['id'], 'file-id')
        self.assertEqual(captured['method'], 'PATCH')
        self.assertEqual(captured['headers']['Authorization'], 'Bearer secret-token')
        self.assertEqual(captured['data'], b'payload')

    def test_google_duplicate_file_matches_fail_closed(self):
        obj = object.__new__(gdriveapi.GDriveConnect)
        obj._resolve_file = mock.Mock(return_value=('parent-id', 'same.strm'))
        obj._v2 = mock.Mock()
        obj._v2.find_by_name.return_value = [
            {'id': 'one', 'mimeType': 'text/plain'},
            {'id': 'two', 'mimeType': 'text/plain'},
        ]
        with self.assertRaises(gdrive.GdError):
            obj._upload_path('token', 'LIB/same.strm', b'new')


    def test_raw_oserror_is_not_retried_by_dropbox(self):
        client = object.__new__(dropboxapi.DropboxConnect)
        client.limit_time = 0
        client.limit_count = 3
        calls = []

        def fail():
            calls.append(1)
            raise OSError('permission denied')

        with mock.patch.object(dropboxapi, 'wait') as wait:
            with self.assertRaises(OSError):
                client._retry_call(fail)
        self.assertEqual(len(calls), 1)
        wait.assert_not_called()

    def test_raw_oserror_is_not_retried_by_google(self):
        client = mock.Mock()
        client.limit_time = 0
        client.limit_count = 3
        client.raise_report = mock.Mock()
        calls = []

        @gdriveapi.limit_decorator
        def fail(self):
            calls.append(1)
            raise OSError('permission denied')

        with mock.patch.object(gdriveapi, 'wait') as wait:
            with self.assertRaises(OSError):
                fail(client)
        self.assertEqual(len(calls), 1)
        wait.assert_not_called()
        client.raise_report.assert_called_once_with()

    def test_google_missing_lock_readback_never_fabricates_token(self):
        obj = object.__new__(DbxSync)
        obj.vdb_sync_loacal_pr_dir = self.profile
        obj.vdb_lock_file = 'synclock'
        obj.vdb_sync_tmp_file = 'vdbsync.tmp'
        obj._local_lock_path = os.path.join(self.profile, 'vdbsync.tmp.guard')
        obj._local_lock_token = None
        obj.addon_uid = 'owner'
        obj.dbx = _RemoteLock()
        self.assertFalse(obj._sync_lock(True))
        self.assertIsInstance(getattr(obj, '_lock_token', None), str)
        self.assertFalse(os.path.exists(obj._local_lock_path))

    def test_local_lock_serializes_two_owners(self):
        first = object.__new__(DbxSync)
        second = object.__new__(DbxSync)
        path = os.path.join(self.profile, 'watch.guard')
        first._local_lock_path = path
        second._local_lock_path = path
        first._local_lock_token = None
        second._local_lock_token = None
        self.assertTrue(first._acquire_local_lock('one'))
        self.assertFalse(second._acquire_local_lock('two'))
        self.assertTrue(first._release_local_lock())
        self.assertTrue(second._acquire_local_lock('two'))
        self.assertTrue(second._release_local_lock())

    def test_a_stale_local_lock_does_not_block_the_sync(self):
        # installing a new version stops the service - the sync that was
        # running then keeps its lock, and every sync after that would
        # refuse to start
        obj = object.__new__(DbxSync)
        path = os.path.join(self.profile, 'watch.guard')
        obj._local_lock_path = path
        obj._local_lock_token = None
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write('the token of a killed run')
        old = time.time() - sync_mod.STALE_CLOUD_LOCK_AGE - 60
        os.utime(path, (old, old))

        self.assertTrue(obj._acquire_local_lock('fresh'))
        self.assertTrue(obj._release_local_lock())

    def test_a_fresh_local_lock_is_not_stolen(self):
        obj = object.__new__(DbxSync)
        path = os.path.join(self.profile, 'watch.guard')
        obj._local_lock_path = path
        obj._local_lock_token = None
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write('the token of a running sync')

        self.assertFalse(obj._acquire_local_lock('other'))

    def test_watch_record_local_lock_blocks_second_owner(self):
        canned = '#'.join('m%d' % index for index in range(24))
        with mock.patch.object(sync_mod, 'tl', return_value=canned):
            first = DbxSync()
            second = DbxSync()
        path = os.path.join(self.profile, 'watchsync')
        first.inf_f_path = path
        second.inf_f_path = path
        first._watch_lock_path = path + '.guard'
        second._watch_lock_path = path + '.guard'
        first._watch_lock_token = None
        second._watch_lock_token = None
        self.assertTrue(first._acquire_watch_lock('first'))
        self.assertFalse(second.put_changes_record('movie.strm', 1, 10.0, 100.0, True))
        self.assertTrue(first._release_watch_lock())
        self.assertIsNone(second.put_changes_record('movie.strm', 1, 10.0, 100.0, True))

    def test_google_local_download_write_failure_is_typed(self):
        obj = object.__new__(gdriveapi.GDriveConnect)
        obj.exists = mock.Mock(return_value=True)
        obj._call = mock.Mock(return_value=({'id': 'x'}, b'payload'))
        obj.limit_time = 0
        obj.limit_count = 0
        obj.raise_report = mock.Mock()
        obj.progstepfnc = None
        obj.prog_msgs = []
        with mock.patch.object(DOS, 'mkdirs', return_value=True):
            with mock.patch.object(DOS, 'file2', return_value=-1):
                with self.assertRaises(gdrive.GdError):
                    obj.get_file('LIB/file', os.path.join(self.profile, 'file'))


if __name__ == '__main__':
    unittest.main()
