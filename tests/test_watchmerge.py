# tests/test_watchmerge.py
"""Unit tests for the per-key watched merge (sync.py).

merge_watched() is pure: watched=1 wins over 0, same flag -> later ts
wins (put_changes_record stamps real watches, rebuilds carry 0.0 and
defer), ts tie -> larger position, then local. The watch_sync()
integration below runs against the temp profile with a faked transport.
Run with: python tests/run_all.py
"""

from __future__ import annotations

import json
import os
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.sync as sync_mod


def _rec(file, watched=0, position=0.0, total=100.0, ts=0.0, id=-1):
    return {'id': id, 'file': file, 'watched': watched,
            'position': position, 'total': total, 'ts': ts}


class _FakeDbx:
    def __init__(self, remote_body=None):
        self.remote_body = remote_body
        self.lock_content = None
        self.sent = []

    def Connect(self):
        return True

    def Disconnect(self):
        pass

    def exists(self, path):
        return False

    def join(self, *args):
        return '/'.join(args)

    def delete(self, path):
        pass

    def get_file(self, remote, local):
        # path-aware: the lock verify reads back what was sent,
        # anything else gets the canned WS body
        os.makedirs(os.path.dirname(local), exist_ok=True)
        if remote.split('/')[-1] == 'synclock':
            if self.lock_content is None:
                raise IOError('no lock')
            content = self.lock_content
        else:
            content = self.remote_body
        with open(local, 'w', encoding='utf-8') as f:
            f.write(content)

    def send_file(self, local, dbx):
        with open(local, encoding='utf-8') as f:
            content = f.read()
        self.sent.append((local, dbx, content))
        if dbx.split('/')[-1] == 'synclock':
            self.lock_content = content


class MergeWatchedCase(helpers.AddonTestCase):
    def _obj(self):
        canned = '#'.join('m%d' % i for i in range(24))
        with mock.patch.object(sync_mod, 'tl', return_value=canned):
            return sync_mod.DbxSync()

    def test_pack_unpack_ts_roundtrip(self):
        obj = self._obj()
        recs = [_rec('a', watched=1, position=10.0, ts=123.5)]
        self.assertEqual(obj._unpack(obj._pack(recs)), recs)

    def test_unpack_legacy_5field_defers(self):
        obj = self._obj()
        packed = obj.separator_ws1.join(['1', 'a', '0', '0.0', '100.0'])
        recs = obj._unpack(packed)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]['ts'], 0.0)

    def test_unpack_skips_garbage(self):
        obj = self._obj()
        self.assertEqual(obj._unpack('a|b|c'), [])
        bad = obj.separator_ws1.join(['1', 'a', 'x', '0.0', '100.0', '0.0'])
        self.assertEqual(obj._unpack(bad), [])

    def test_watched_flag_wins_over_ts(self):
        # The local row holds a position that is not watched (50 of 100, and
        # under Kodi's 180 s start threshold), the remote holds the count: the
        # count wins, and the local side sees a change.
        merged, ch_local, ch_remote = sync_mod.DbxSync.merge_watched(
            [_rec('a', watched=0, position=50.0, ts=200.0)],
            [_rec('a', watched=1, position=0.0, ts=100.0)])
        self.assertEqual(merged[0]['watched'], 1)
        self.assertTrue(ch_local)
        self.assertFalse(ch_remote)

    def test_later_ts_wins(self):
        merged, ch_local, _ch_remote = sync_mod.DbxSync.merge_watched(
            [_rec('a', watched=0, position=10.0, ts=100.0)],
            [_rec('a', watched=0, position=90.0, ts=200.0)])
        self.assertEqual(merged[0]['position'], 90.0)
        self.assertTrue(ch_local)

    def test_ts_tie_larger_position_then_local(self):
        merged, _cl, _cr = sync_mod.DbxSync.merge_watched(
            [_rec('a', position=10.0, ts=50.0)],
            [_rec('a', position=90.0, ts=50.0)])
        self.assertEqual(merged[0]['position'], 90.0)

    def test_new_both_sides_union(self):
        merged, ch_local, ch_remote = sync_mod.DbxSync.merge_watched(
            [_rec('a', watched=1)], [_rec('b', watched=1)])
        self.assertEqual([r['file'] for r in merged], ['a', 'b'])
        self.assertTrue(ch_local)
        self.assertTrue(ch_remote)

    def test_identical_no_change(self):
        recs = [_rec('a', watched=1, position=5.0, ts=10.0)]
        merged, ch_local, ch_remote = sync_mod.DbxSync.merge_watched(
            recs, [dict(recs[0])])
        self.assertFalse(ch_local)
        self.assertFalse(ch_remote)
        self.assertEqual(merged, recs)

    def test_local_id_kept(self):
        merged, _cl, _cr = sync_mod.DbxSync.merge_watched(
            [_rec('a', watched=1, id=7)], [_rec('a', watched=0, id=9)])
        self.assertEqual(merged[0]['id'], 7)


class WatchSyncCase(helpers.AddonTestCase):
    def _make_sync(self):
        canned = '#'.join('m%d' % i for i in range(24))
        with mock.patch.object(sync_mod, 'tl', return_value=canned):
            obj = sync_mod.DbxSync()
        return obj

    def _packfile(self, obj, recs):
        os.makedirs(os.path.dirname(obj.inf_f_path), exist_ok=True)
        body = obj.separator_ws3.join(['1.0', obj._pack(recs), ''])
        with open(obj.inf_f_path, 'w', encoding='utf-8') as f:
            f.write(body)
        return body

    def test_watch_sync_merges_and_uploads(self):
        obj = self._make_sync()
        fake = _FakeDbx()
        obj.dbx = fake
        local = [_rec('a', watched=1, position=0.0, ts=100.0)]
        remote = [_rec('a', watched=0, position=50.0, ts=200.0),
                  _rec('b', watched=1, ts=150.0)]
        self._packfile(obj, local)
        fake.remote_body = obj.separator_ws3.join(
            ['2.0', obj._pack(remote), ''])
        # This box's library holds 'a' unwatched, so the merged state is a
        # difference there and the apply step runs.  'b' arrived from the other
        # box and this box has no row for it: there is nothing to write.
        self.jsonrpc('VideoLibrary.GetMovies', json.dumps({
            'jsonrpc': '2.0', 'id': 1, 'result': {'movies': [
                {'movieid': 7, 'file': 'a', 'playcount': 0,
                 'resume': {'position': 0.0, 'total': 0.0}}]}}))
        with mock.patch.object(obj, '_set_info') as mset:
            code = obj.watch_sync()
        self.assertEqual(code, sync_mod.STYPE_MERGED)
        # remote-only 'b' arrived, local watched 'a' kept (flag wins)
        names = [r['file'] for r in obj._unpack(
            obj._get_unpacked(obj.inf_f_path)[1])]
        self.assertIn('a', names)
        self.assertIn('b', names)
        self.assertTrue(fake.sent)
        mset.assert_called()
        applied = [r for r in mset.call_args_list[0].args[0]]
        self.assertEqual([r['file'] for r in applied], ['a'])

    def test_watch_sync_no_sync_identical(self):
        obj = self._make_sync()
        fake = _FakeDbx()
        obj.dbx = fake
        recs = [_rec('a', watched=1, ts=100.0)]
        self._packfile(obj, recs)
        fake.remote_body = obj.separator_ws3.join(
            ['2.0', obj._pack([dict(recs[0])]), ''])
        with mock.patch.object(obj, '_set_info') as mset:
            code = obj.watch_sync()
        self.assertEqual(code, sync_mod.STYPE_NO_SYNC)
        self.assertFalse([s for s in fake.sent if not s[1].endswith('synclock')])
        mset.assert_not_called()

    def test_put_changes_record_stamps(self):
        obj = self._make_sync()
        os.makedirs(os.path.dirname(obj.inf_f_path), exist_ok=True)
        obj.put_changes_record('x.strm', 1, 10.0, 100.0, False)
        _info, _mov, tvs = obj._get_unpacked(obj.inf_f_path)
        recs = obj._unpack(tvs)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]['file'], 'x.strm')
        self.assertGreater(recs[0]['ts'], 0.0)
