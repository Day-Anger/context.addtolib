# tests/test_watch_keys.py
"""The watched-state key is one path, one spelling.

A box builds the key of an episode from the Kodi file path, so a Windows
box writes `show\\ep.strm` and an Android box `show/ep.strm`.  Two
spellings of one episode must not be two records: the merge would never join
them and every sync grew the file.  sync._ws_key() is the single spelling
now, used by the merge, by the apply step and by put_changes_record.
Run with: python tests/run_all.py
"""

from __future__ import annotations

import os
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.persistence as persistence
import resources.lib.services.sync as sync_mod


def _rec(file, watched=0, position=0.0, total=100.0, ts=0.0, id=-1):
    return {'id': id, 'file': file, 'watched': watched,
            'position': position, 'total': total, 'ts': ts}


def _make_sync():
    canned = '#'.join('m%d' % i for i in range(24))
    with mock.patch.object(sync_mod, 'tl', return_value=canned):
        return sync_mod.DbxSync()


class MergeKeyCase(helpers.AddonTestCase):
    def test_one_episode_written_with_two_separators_is_one_record(self):
        merged, changed_local, changed_remote = sync_mod.DbxSync.merge_watched(
            [_rec('the.rookie\\the.rookie.s01e01.strm', watched=1, ts=100.0)],
            [_rec('the.rookie/the.rookie.s01e01.strm', watched=0,
                  position=50.0, ts=200.0)])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]['file'],
                         'the.rookie/the.rookie.s01e01.strm')
        self.assertEqual(merged[0]['watched'], 1)
        self.assertFalse(changed_local)
        self.assertTrue(changed_remote)

    def test_a_leading_separator_does_not_make_a_second_record(self):
        merged, _cl, _cr = sync_mod.DbxSync.merge_watched(
            [_rec('\\the.rookie\\the.rookie.s01e01.strm', watched=1)],
            [_rec('the.rookie/the.rookie.s01e01.strm', watched=1)])
        self.assertEqual([r['file'] for r in merged],
                         ['the.rookie/the.rookie.s01e01.strm'])

    def test_a_watched_state_tie_settles_the_same_way_on_both_boxes(self):
        # watched is the count of plays, so 1 and 2 are two counts, not two
        # states. bool() folds them together, so without a content tie-break each
        # box keeps its own count and uploads it again on every sync. The choice
        # itself is arbitrary - what the test holds is that both boxes make the
        # same choice.
        one = _rec('show/ep.strm', watched=1, ts=0.0)
        two = _rec('show/ep.strm', watched=2, ts=0.0)
        from_one, cl1, cr1 = sync_mod.DbxSync.merge_watched([one], [two])
        from_two, cl2, cr2 = sync_mod.DbxSync.merge_watched([two], [one])
        self.assertEqual(from_one[0]['watched'], 1)
        self.assertEqual(from_two[0]['watched'], 1)
        # one side adopts the value, the other already holds it: one write,
        # not an endless exchange
        self.assertFalse(cl1)
        self.assertTrue(cr1)
        self.assertTrue(cl2)
        self.assertFalse(cr2)

    def test_a_total_tie_settles_the_same_way_on_both_boxes(self):
        short = _rec('show/ep.strm', watched=1, ts=0.0, total=100.0)
        long = _rec('show/ep.strm', watched=1, ts=0.0, total=120.0)
        a, _cl, _cr = sync_mod.DbxSync.merge_watched([short], [long])
        b, _cl, _cr = sync_mod.DbxSync.merge_watched([long], [short])
        self.assertEqual(a[0]['total'], b[0]['total'])

    def test_watched_differs_sees_through_the_separator(self):
        old = [_rec('show\\ep.strm', watched=1, position=0.0, total=100.0)]
        self.assertFalse(_make_sync()._watched_differs(
            _rec('show/ep.strm', watched=1, position=0.0, total=100.0), old))
        self.assertTrue(_make_sync()._watched_differs(
            _rec('show/ep.strm', watched=0, position=0.0, total=100.0), old))
        # A resume difference is a difference for any record, as long as the
        # point is one Kodi would keep: 500 s of 3600 (past the 180 s start
        # threshold, before the last 8%).
        unwatched = [_rec('show\\ep.strm', watched=0, position=0.0, total=3600.0)]
        self.assertTrue(_make_sync()._watched_differs(
            _rec('show/ep.strm', watched=0, position=500.0, total=3600.0), unwatched))
        # A watched row takes the re-watch point it does not have ...
        self.assertTrue(_make_sync()._watched_differs(
            _rec('show/ep.strm', watched=1, position=500.0, total=3600.0),
            [_rec('show\\ep.strm', watched=1, position=0.0, total=0.0)]))
        # ... but a resume at the end of a watched row is not a state at all.
        self.assertFalse(_make_sync()._watched_differs(
            _rec('show/ep.strm', watched=1, position=3500.0, total=3600.0),
            [_rec('show\\ep.strm', watched=1, position=0.0, total=0.0)]))


class WrittenKeyCase(helpers.AddonTestCase):
    def test_the_document_never_carries_a_backslash(self):
        obj = _make_sync()
        doc = obj._watch_document(
            '1.0',
            [_rec('Movies\\a.strm', watched=1)],
            [_rec('show\\e.strm', watched=1)],
        )
        payload = persistence.decode_document(doc, 'WATCHSYNC', {1})[1]
        self.assertEqual(payload['movies'][0]['file'], 'Movies/a.strm')
        self.assertEqual(payload['episodes'][0]['file'], 'show/e.strm')

    def test_put_changes_record_stores_the_native_key(self):
        obj = _make_sync()
        os.makedirs(os.path.dirname(obj.inf_f_path), exist_ok=True)
        # The record keeps the position it was given as long as it is one Kodi
        # would keep (past the 180 s start threshold, before the last 8%): the
        # bookmark is a fact of its own, so the last one seen is what the
        # document holds.
        obj.put_changes_record('show\\e.strm', 0, 600.0, 3600.0, False)
        obj.put_changes_record('show/e.strm', 0, 1200.0, 3600.0, False)
        _info, _mov, tvs = obj._get_unpacked(obj.inf_f_path)
        recs = obj._unpack(tvs)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]['file'], 'show/e.strm')
        self.assertEqual(recs[0]['position'], 1200.0)


class ApplyKeyCase(helpers.AddonTestCase):
    def test_a_canonical_key_finds_the_windows_spelling_of_the_live_list(self):
        obj = _make_sync()
        live = [{'id': 42, 'file': 'the.rookie\\the.rookie.s01e01.strm'}]
        calls = []

        def mutation(command):
            calls.append(command)
            return True

        with mock.patch.object(obj, '_gettvshows', return_value=live), \
                mock.patch.object(obj, '_calc_progress_steps'), \
                mock.patch.object(obj, '_progress_step'), \
                mock.patch.object(sync_mod, 'wait'), \
                mock.patch.object(sync_mod, '_execute_mutation',
                                  side_effect=mutation):
            ok = obj._set_info(
                [{'file': 'the.rookie/the.rookie.s01e01.strm',
                  'watched': 1, 'position': 0.0, 'total': 100.0}],
                is_movie=False)

        self.assertTrue(ok)
        self.assertTrue(calls)
        self.assertIn('42', calls[0])
