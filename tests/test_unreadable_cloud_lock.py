# tests/test_unreadable_cloud_lock.py
"""A cloud lock without a readable age must not block syncing forever.

The token '<uid>-<epoch>-<rand>' is the only clock a lock written by this
addon carries.  A build that used a different value (the live one wrote
`TAG_PAR_DROPBOX_LCODE`, b'XX000000'), or a write that was torn, leaves a
token nothing can date - and refusing it forever is what the code did: the
reclaim branch needed an age, so `age is None` skipped it and every box was
locked out with no way back but a manual delete.

The provider stamps every stored file, so the age is still there.  It is used
ONLY when the token cannot say it: a token that parsed stays the authority,
or a box whose clock runs ahead would look ancient and have its live lock
stolen.

Run with: python tests/run_all.py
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
    """Cloud double with one lock file and no metadata."""

    def __init__(self, content=None, meta=None):
        self.content = content
        self.meta = meta
        self.deleted = []
        self.file_calls = 0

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
        self.file_calls += 1
        if self.content is None:
            raise OSError('missing')
        os.makedirs(os.path.dirname(local), exist_ok=True)
        with open(local, 'w', encoding='utf-8') as stream:
            stream.write(self.content)
        return self.meta

    def delete(self, path):
        self.deleted.append(path)
        self.content = None


def _make_sync(fake):
    canned = '#'.join('m%d' % i for i in range(24))
    with mock.patch.object(sync_mod, 'tl', return_value=canned):
        obj = sync_mod.DbxSync()
    obj.dbx = fake
    os.makedirs(obj.vdb_sync_loacal_dir, exist_ok=True)
    return obj


def _stamp(age_seconds):
    return {'server_modified': time.strftime(
        '%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() - age_seconds))}


def _token(age_seconds):
    return '16516962689485684-%d-844757076' % int(time.time() - age_seconds)


class UnreadableLockCase(helpers.AddonTestCase):
    def _refusal(self, obj):
        with mock.patch.object(sync_mod, 'xbmc') as fake:
            obj._sync_lock(True)
        lines = [c[0][0] for c in fake.log.call_args_list if c[0]]
        return next((line for line in lines if 'lock refused' in line), '')

    def test_a_foreign_lock_with_an_old_stamp_is_reclaimed(self):
        # the live case: /synclock held b'XX000000' for hours on four boxes
        fake = _LockDbx('XX000000', _stamp(7200))
        obj = _make_sync(fake)
        self.assertTrue(obj._cloud_lock_is_abandoned())
        self.assertTrue(obj._sync_lock(True), 'a dateless lock must not be forever')
        self.assertIn(obj.vdb_lock_file, fake.deleted)

    def test_a_foreign_lock_with_a_fresh_stamp_still_blocks(self):
        fake = _LockDbx('XX000000', _stamp(60))
        obj = _make_sync(fake)
        self.assertFalse(obj._cloud_lock_is_abandoned())
        self.assertFalse(obj._sync_lock(True))
        self.assertEqual(fake.deleted, [], 'a live run must never be stolen')

    def test_without_a_stamp_the_lock_is_still_respected(self):
        fake = _LockDbx('XX000000', None)
        obj = _make_sync(fake)
        self.assertFalse(obj._cloud_lock_is_abandoned())
        self.assertFalse(obj._sync_lock(True))
        self.assertEqual(fake.deleted, [])

    def test_a_torn_write_is_reclaimed_by_the_stamp(self):
        # an empty lock is what a write cut in half leaves behind
        fake = _LockDbx('', _stamp(7200))
        obj = _make_sync(fake)
        self.assertTrue(obj._sync_lock(True))
        self.assertIn(obj.vdb_lock_file, fake.deleted)

    def test_a_garbage_stamp_is_not_ancient(self):
        # parse_cloud_mtime answers 0.0 for an unparseable stamp, which would
        # read as "older than the epoch" and steal a live lock
        for meta in ({'server_modified': 'not a date'}, {'server_modified': ''},
                     {'server_modified': None}, {}, 'not-a-dict'):
            fake = _LockDbx('XX000000', meta)
            obj = _make_sync(fake)
            self.assertFalse(obj._cloud_lock_is_abandoned(), repr(meta))
            self.assertFalse(obj._sync_lock(True), repr(meta))
            self.assertEqual(fake.deleted, [], repr(meta))

    def test_a_parsed_token_outranks_the_stamp(self):
        # the token says 60 s, the provider says two hours: the token wins, so
        # a box with a skewed clock cannot have its live lock stolen
        fake = _LockDbx(_token(60), _stamp(7200))
        obj = _make_sync(fake)
        with mock.patch.object(obj, '_cloud_lock_stamp_age',
                               return_value=7200.0) as stamp:
            self.assertFalse(obj._cloud_lock_is_abandoned())
            self.assertFalse(obj._sync_lock(True))
        self.assertEqual(fake.deleted, [])
        stamp.assert_not_called()

    def test_the_refusal_names_the_provider_age(self):
        obj = _make_sync(_LockDbx('XX000000', _stamp(60)))
        line = self._refusal(obj)
        self.assertIn('unknown holder (token not in this format)', line, line)
        self.assertIn('by the provider stamp', line, line)
        age = int(line.split('age ')[1].split(' s')[0])
        self.assertTrue(55 <= age <= 65, line)

    def test_a_drive_stamp_also_dates_the_lock(self):
        # Drive answers modifiedTime, not server_modified
        stamp = time.strftime('%Y-%m-%dT%H:%M:%S.000Z',
                              time.gmtime(time.time() - 7200))
        fake = _LockDbx('XX000000', {'modifiedTime': stamp})
        obj = _make_sync(fake)
        self.assertTrue(obj._sync_lock(True))
        self.assertIn(obj.vdb_lock_file, fake.deleted)
