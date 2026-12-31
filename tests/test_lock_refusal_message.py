# tests/test_lock_refusal_message.py
"""The refusal must say what the token can actually prove.

The old line read "cloud lock is held by another box", but the code only looked
at the age of the token: it never compared the uid of the token with the uid of
this box.  With the other boxes off, the lock was a leftover of a run of
this box that created the cloud lock and never released it, and the message
pointed at a foreign holder for up to STALE_CLOUD_LOCK_AGE seconds.

The uid is the profile file `uid` of a box (different on every box), so a token
in the '<uid>-<epoch>-<rand>' format does name the box that minted it.  It
cannot say whether that box is still running, so the line names the token and
the age - nothing more.

Behavior is unchanged: a fresh token is still refused, whatever uid it carries,
and only a token older than STALE_CLOUD_LOCK_AGE is reclaimed.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import os
import time
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmc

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


def _token(uid, age_seconds):
    return '%s-%d-844757076' % (uid, int(time.time() - age_seconds))


class LockRefusalMessageCase(helpers.AddonTestCase):

    def _obj(self, content):
        canned = '#'.join('m%d' % i for i in range(24))
        with mock.patch.object(sync_mod, 'tl', return_value=canned):
            obj = sync_mod.DbxSync()
        obj.dbx = _LockDbx(content)
        os.makedirs(obj.vdb_sync_loacal_dir, exist_ok=True)
        xbmc.log_calls.clear()
        return obj

    def _refusal(self, obj):
        lines = [msg for msg, level in xbmc.log_calls
                 if level == xbmc.LOGWARNING and 'lock refused' in msg]
        self.assertEqual(len(lines), 1, f'warning lines: {xbmc.log_calls}')
        return lines[0]

    def test_the_refusal_names_this_box_when_the_token_is_ours(self):
        # The other boxes are off: the lock can only be a leftover of a run of
        # this box.  The token says so, and the message has to say the same.
        obj = self._obj(None)
        uid = obj.addon_uid
        obj.dbx = _LockDbx(_token(uid, 60))

        self.assertFalse(obj._sync_lock(True))
        line = self._refusal(obj)
        self.assertIn('its own leftover token', line, line)
        self.assertIn(f'this box [{uid}]', line, line)
        # the age is measured when the message is built, so a slow machine
        # reports the second after the sample: the contract is the number,
        # not the exact sample
        age = int(line.split('age ')[1].split(' s')[0])
        self.assertTrue(60 <= age <= 62, line)
        self.assertEqual(obj.dbx.deleted, [],
                         'a fresh token is refused whatever uid it carries')

    def test_a_foreign_uid_is_named_as_another_box(self):
        obj = self._obj(None)
        foreign = '16516962689485684'
        self.assertNotEqual(foreign, obj.addon_uid,
                            'the double must not accidentally be this box')
        obj.dbx = _LockDbx(_token(foreign, 60))

        self.assertFalse(obj._sync_lock(True))
        line = self._refusal(obj)
        self.assertIn(f'another box [{foreign}]', line, line)
        self.assertNotIn('this box', line, line)
        self.assertEqual(obj.dbx.deleted, [])

    def test_an_unreadable_token_is_not_attributed_to_anybody(self):
        for content in ('foreign', '', 'no-epoch-here', 'a-b-c'):
            obj = self._obj(content)
            self.assertFalse(obj._sync_lock(True))
            line = self._refusal(obj)
            self.assertIn('an unknown holder (token not in this format)', line,
                          f'token: {content!r}')
            self.assertIn('age unknown', line, f'token: {content!r}')
            self.assertEqual(obj.dbx.deleted, [])

    def test_an_own_leftover_is_still_reclaimed_only_by_age(self):
        # The honesty of the message must not turn into a behavior change: the
        # code cannot prove the holder is dead, so the age rule stays.
        obj = self._obj(None)
        uid = obj.addon_uid
        obj.dbx = _LockDbx(_token(uid, 7200))

        self.assertTrue(obj._sync_lock(True))
        self.assertIn(obj.vdb_lock_file, obj.dbx.deleted)
        refusal = [msg for msg, level in xbmc.log_calls
                   if 'lock refused' in msg]
        self.assertEqual(refusal, [], 'a reclaim is not a refusal')


if __name__ == '__main__':
    import unittest

    unittest.main()
