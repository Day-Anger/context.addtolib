# tests/test_stale_cloud_lock.py
"""An orphaned cloud lock must not be able to stop syncing forever.

a sync crashed (parse_cloud_mtime) at 17:06:03 between
acquiring and releasing the remote `synclock`, leaving it in the Dropbox app
root.  From then on every sync on both boxes returned -2 - and because -2 is
only surfaced with `allreports`, a *background* sync reported nothing at all.
The library silently stopped syncing with no error anywhere.

The lock token embeds its acquiring timestamp ('<uid>-<epoch>-<rand>'), so an
abandoned lock is reclaimable instead of permanent.
"""
from __future__ import annotations

import os
import time
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.sync as sync_mod


class _LockDbx:
    def __init__(self, content=None):
        self.content = content
        self.deleted = []

    def Connect(self):
        return True

    def Disconnect(self):
        pass

    def exists(self, path):
        return self.content is not None

    def join(self, *args):
        return '/'.join(args)

    def send_file(self, local, remote):
        with open(local, encoding='utf-8') as stream:
            self.content = stream.read()

    def get_file(self, remote, local):
        if self.content is None:
            raise OSError('missing')
        os.makedirs(os.path.dirname(local), exist_ok=True)
        with open(local, 'w', encoding='utf-8') as stream:
            stream.write(self.content)

    def delete(self, path):
        self.deleted.append(path)
        self.content = None


def _token(age_seconds):
    return '16516962689485684-%d-844757076' % int(time.time() - age_seconds)


class StaleCloudLockCase(helpers.AddonTestCase):
    def _obj(self, fake):
        canned = '#'.join('m%d' % i for i in range(24))
        with mock.patch.object(sync_mod, 'tl', return_value=canned):
            obj = sync_mod.DbxSync()
        obj.dbx = fake
        os.makedirs(obj.vdb_sync_loacal_dir, exist_ok=True)
        return obj

    def test_age_is_parsed_from_the_token(self):
        obj = self._obj(_LockDbx(_token(600)))
        self.assertAlmostEqual(obj._cloud_lock_age(), 600.0, delta=30)

    def test_fresh_lock_is_respected(self):
        fake = _LockDbx(_token(60))
        obj = self._obj(fake)
        self.assertFalse(obj._cloud_lock_is_abandoned())
        self.assertFalse(obj._sync_lock(True))
        self.assertEqual(fake.deleted, [], 'a live lock must never be stolen')

    def test_abandoned_lock_is_reclaimed(self):
        fake = _LockDbx(_token(7200))
        obj = self._obj(fake)
        self.assertTrue(obj._cloud_lock_is_abandoned())
        self.assertTrue(obj._sync_lock(True), 'a dead run must not block forever')
        self.assertIn(obj.vdb_lock_file, fake.deleted)

    def test_unknown_token_is_never_stolen(self):
        for content in ('foreign', '', 'no-epoch-here', 'a-b-c'):
            fake = _LockDbx(content)
            obj = self._obj(fake)
            self.assertIsNone(obj._cloud_lock_age(),
                              'unparseable token: %r' % content)
            self.assertFalse(obj._cloud_lock_is_abandoned())
            self.assertFalse(obj._sync_lock(True))
            self.assertEqual(fake.deleted, [])

    def test_clock_skew_does_not_pass_as_stale(self):
        # a lock stamped in the future (box clock behind the locker's) has
        # a negative age and must not be treated as abandoned
        obj = self._obj(_LockDbx('uid-%d-rand' % int(time.time() + 3600)))
        self.assertIsNone(obj._cloud_lock_age())
        self.assertFalse(obj._cloud_lock_is_abandoned())

    def test_threshold_is_generous(self):
        # a real sync of a large library must never be stolen mid-flight
        self.assertGreaterEqual(sync_mod.STALE_CLOUD_LOCK_AGE, 900.0)


class _MetaDbx(_LockDbx):
    """Cloud double whose download also hands back file metadata."""

    def __init__(self, content=None, meta=None):
        super().__init__(content)
        self.meta = meta or {}

    def get_file(self, remote, local):
        super().get_file(remote, local)
        return self.meta


def _iso_age(seconds):
    stamp = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() - seconds))
    return {'server_modified': stamp}


class StaleLocalLockCase(helpers.AddonTestCase):
    def _obj(self):
        canned = '#'.join('m%d' % i for i in range(24))
        with mock.patch.object(sync_mod, 'tl', return_value=canned):
            obj = sync_mod.DbxSync()
        # the watch lock lives inside the synced local dir
        os.makedirs(obj.vdb_sync_loacal_dir, exist_ok=True)
        return obj

    def _write_lock(self, obj, age_seconds):
        with open(obj._watch_lock_path, 'w', encoding='utf-8') as stream:
            stream.write(_token(age_seconds))

    def test_fresh_watch_lock_still_blocks(self):
        obj = self._obj()
        self._write_lock(obj, 60)
        self.assertFalse(obj._acquire_watch_lock('fresh-token-1'))
        self.assertTrue(os.path.exists(obj._watch_lock_path))

    def test_abandoned_watch_lock_is_reclaimed(self):
        obj = self._obj()
        self._write_lock(obj, 7200)
        self.assertTrue(obj._acquire_watch_lock('fresh-token-1'),
                        'a dead run must not brick watchsync forever')
        with open(obj._watch_lock_path, encoding='utf-8') as stream:
            self.assertEqual(stream.read(), 'fresh-token-1')

    def test_unreadable_watch_lock_is_never_stolen(self):
        obj = self._obj()
        with open(obj._watch_lock_path, 'w', encoding='utf-8') as stream:
            stream.write('not-a-token')
        self.assertFalse(obj._acquire_watch_lock('fresh-token-1'))


class StaleCorruptionMarkerCase(helpers.AddonTestCase):
    def _obj(self, meta):
        canned = '#'.join('m%d' % i for i in range(24))
        with mock.patch.object(sync_mod, 'tl', return_value=canned):
            obj = sync_mod.DbxSync()
        obj.dbx = _MetaDbx(content='16516962689485684', meta=meta)
        os.makedirs(obj.vdb_sync_loacal_dir, exist_ok=True)
        return obj

    def test_iso_age_parsing(self):
        self.assertAlmostEqual(
            sync_mod._iso_age_seconds(_iso_age(600)), 600.0, delta=30)
        for bad in (None, {}, {'server_modified': ''}, {'server_modified': 'x'},
                    {'server_modified': 5}):
            self.assertIsNone(sync_mod._iso_age_seconds(bad))

    def test_fresh_marker_is_kept_and_reported(self):
        obj = self._obj(_iso_age(60))
        self.assertEqual(obj.get_corrupted(), '16516962689485684')
        self.assertEqual(obj.dbx.deleted, [])

    def test_abandoned_marker_is_cleared_silently(self):
        obj = self._obj(_iso_age(7200))
        self.assertEqual(obj.get_corrupted(), '',
                         'an abandoned marker must not greet the next unlock')
        self.assertIn(obj.vdb_corr_file_dbx, obj.dbx.deleted)

    def test_marker_without_metadata_is_kept(self):
        # a provider that returns no server_modified must not be guessed at
        obj = self._obj({})
        self.assertEqual(obj.get_corrupted(), '16516962689485684')
        self.assertEqual(obj.dbx.deleted, [])

    def test_marker_threshold_is_generous(self):
        self.assertGreaterEqual(sync_mod.STALE_MARKER_AGE, 1800.0)
