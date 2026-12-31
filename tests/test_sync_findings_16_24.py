# tests/test_sync_findings_16_24.py
"""Regression coverage for sync safety findings 16-24."""
from __future__ import annotations

import json
import os
import threading
import time
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.sync as sync_mod
from resources.lib.services import dbxv2
from test_sync import _FakeDbx as MergeFakeDbx


# The two classes that lived here answered a merge.base read. Nothing in
# the code reads that file any more - the two-way merge state is gone, and the
# live names are the format4 marker and index4.base - so the fakes had no test
# using them and answered a request that never comes.


class _LockDbx:
    def __init__(self, content=None, read_error=False):
        self.content = content
        self.read_error = read_error
        self.deleted = []
        self.disconnected = 0
        self.connected = False

    def Connect(self):
        self.connected = True
        return True

    def Disconnect(self):
        self.disconnected += 1
        self.connected = False

    def exists(self, path):
        return self.content is not None

    def join(self, *args):
        return '/'.join(args)

    def send_file(self, local, remote):
        with open(local, encoding='utf-8') as stream:
            self.content = stream.read()

    def get_file(self, remote, local):
        if self.read_error:
            raise OSError('read failed')
        if self.content is None:
            raise OSError('missing')
        os.makedirs(os.path.dirname(local), exist_ok=True)
        with open(local, 'w', encoding='utf-8') as stream:
            stream.write(self.content)

    def delete(self, path):
        self.deleted.append(path)
        self.content = None


class _DownloadDbx(_LockDbx):
    def walk_files(self, *args):
        return []

    def get_dir(self, remote, local, template=None):
        os.makedirs(local, exist_ok=True)
        with open(os.path.join(local, 'remote.strm'), 'w', encoding='utf-8') as stream:
            stream.write('plugin://remote')


class _RemoteTreeDbx:
    def __init__(self):
        self.entries = {'LIB'}
        self.renames = []
        self.fail_publish = True

    def join(self, *args):
        return '/'.join(args)

    def exists(self, path):
        return path in self.entries

    def delete(self, path):
        self.entries.discard(path)

    def rename(self, source, target):
        self.renames.append((source, target))
        if source.endswith('SYNC_TMP') and target == 'LIB' and self.fail_publish:
            raise OSError('publish failed')
        if source in self.entries:
            self.entries.remove(source)
            self.entries.add(target)

    def send_dir(self, local, remote, template=None):
        self.entries.add(remote)


class SyncFindingCase(helpers.AddonTestCase):
    def _obj(self, fake=None):
        canned = '#'.join('m%d' % i for i in range(24))
        with mock.patch.object(sync_mod, 'tl', return_value=canned):
            obj = sync_mod.DbxSync()
        obj.dbx = fake if fake is not None else MergeFakeDbx()
        os.makedirs(obj.vdb_sync_loacal_dir, exist_ok=True)
        return obj

    @staticmethod
    def _write(path, content=''):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as stream:
            stream.write(content)

    def test_lock_readback_failure_does_not_acquire(self):
        obj = self._obj(_LockDbx(read_error=True))
        self.assertFalse(obj._sync_lock(True))
        self.assertIsNotNone(getattr(obj, '_lock_token', None))

    def test_foreign_lock_is_not_deleted_on_release(self):
        fake = _LockDbx(content='foreign')
        obj = self._obj(fake)
        obj._lock_token = 'mine'

        self.assertTrue(obj._sync_lock(False))
        self.assertEqual(fake.deleted, [])
        self.assertEqual(fake.content, 'foreign')

    def test_connect_failure_cleans_progress_and_transport(self):
        fake = _LockDbx()
        fake.Connect = mock.Mock(return_value=False)
        obj = self._obj(fake)

        self.assertEqual(obj.sync(), -1)
        self.assertIsNone(obj.progress)
        self.assertIsNone(fake.progstepfnc)
        self.assertEqual(fake.disconnected, 1)

    def test_disconnect_still_cleans_when_release_raises(self):
        fake = _LockDbx(content='mine')
        obj = self._obj(fake)
        obj._set_progress()
        obj._lock_token = 'mine'
        with mock.patch.object(obj, '_sync_lock', side_effect=OSError('release failed')):
            obj._disconnect()

        self.assertIsNone(obj.progress)
        self.assertIsNone(fake.progstepfnc)
        self.assertEqual(fake.disconnected, 1)

    def test_watch_record_writers_share_process_lock(self):
        obj = self._obj()
        os.makedirs(os.path.dirname(obj.inf_f_path), exist_ok=True)
        first_entered = threading.Event()
        second_entered = threading.Event()
        release = threading.Event()
        active = 0
        active_lock = threading.Lock()

        def blocked_unpacked(_path):
            nonlocal active
            with active_lock:
                active += 1
                if active == 1:
                    first_entered.set()
                else:
                    second_entered.set()
            release.wait(1.0)
            with active_lock:
                active -= 1
            return '', '', ''

        obj._get_unpacked = blocked_unpacked
        first = threading.Thread(target=obj.put_changes_record, args=('a', 1, 1.0, 10.0, False))
        second = threading.Thread(target=obj.put_changes_record, args=('b', 1, 2.0, 10.0, False))
        first.start()
        self.assertTrue(first_entered.wait(1.0))
        second.start()
        time.sleep(0.03)
        self.assertFalse(second_entered.is_set())
        release.set()
        first.join(1.0)
        second.join(1.0)
        self.assertFalse(first.is_alive())
        self.assertFalse(second.is_alive())

    def test_full_download_copy_failure_restores_live_tree(self):
        obj = self._obj(_DownloadDbx())
        live = obj.vdb_sync_loacal_dir
        marker = os.path.join(live, 'marker.strm')
        self._write(marker, 'plugin://keep')

        with mock.patch.object(sync_mod.DOS, 'copyfls', return_value=False):
            with self.assertRaises(OSError):
                obj.vdb_download_full()

        self.assertTrue(os.path.exists(marker))
        self.assertFalse(os.path.exists(live + '.restore-old'))

    def test_full_upload_publish_failure_keeps_live_remote_tree(self):
        fake = _RemoteTreeDbx()
        obj = self._obj(fake)
        obj._progress_step = mock.Mock()

        with self.assertRaises(OSError):
            obj.vdb_upload_full()

        self.assertIn('LIB', fake.entries)
        self.assertNotIn('LIB.restore-old', fake.entries)

    def test_zero_byte_read_failure_is_unreadable(self):
        obj = self._obj()
        path = os.path.join(obj.vdb_sync_loacal_dir, 'empty.strm')
        stat = mock.Mock(st_mtime=lambda: 1.0, st_size=lambda: 0)
        with mock.patch.object(sync_mod.DOS, 'scan_walk', return_value=[path]), \
             mock.patch.object(sync_mod.DOS, 'stat', return_value=stat), \
             mock.patch.object(sync_mod.DOS, 'file2', return_value=-1):
            _local, _digests, unreadable = obj._scan_local_meta()

        self.assertIn(obj._canon_dbx_rel('LIB/empty.strm'), unreadable)

    def test_local_backup_recovery_prefers_old_tree(self):
        obj = self._obj()
        backup = obj.vdb_sync_loacal_dir + '.restore-old'
        self._write(os.path.join(backup, 'old.strm'), 'old')
        self._write(os.path.join(obj.vdb_sync_loacal_dir, 'partial.strm'), 'partial')

        obj._recover_local_tree()

        self.assertTrue(os.path.exists(os.path.join(obj.vdb_sync_loacal_dir, 'old.strm')))
        self.assertFalse(os.path.exists(backup))

    def test_dropbox_lock_upload_uses_add_mode(self):
        client = dbxv2.DbxClient('app-key')
        body = json.dumps({'name': 'synclock'}).encode('utf-8')
        with mock.patch.object(client, '_post', return_value=(200, {}, body)) as post:
            client.upload('token', 'synclock', b'owner', overwrite=False)

        headers = post.call_args[0][2]
        self.assertEqual(
            json.loads(headers['Dropbox-API-Arg']),
            {'path': '/synclock', 'mode': {'.tag': 'add'}},
        )
