# tests/test_unwatch_travels.py
"""An unmarked episode travels: the lower is ordered by when it was SEEN.

Kodi has no "modified" column for a row - only dateadded and lastplayed, and
lastplayed is the time of the play, not of an unmark.  So the moment a box saw
its own row change is the only clock an unmark has: the flag rule stamps it
when it lowers (or raises) its own memory of a row, and the join with the shared
document compares that stamp in both directions.

A record that does not name its row (`uid` + `dateadded`) proves nothing, and
the old one-sided rule stays for it: watched beats unwatched.  That is what
keeps a box with a rebuilt library from clearing the checkmarks everywhere.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import time
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.sync as sync_mod

OWN = 100.0        # this box's dateadded of the row
OTHER = 200.0      # the other box's dateadded of its row
BOX_A = 'box-a'
BOX_B = 'box-b'
FILE = 'show/ep.strm'


def _rec(watched, uid=None, added=None, ts=0.0, position=0.0, total=0.0,
         id=-1, is_movie=False):
    rec = {'id': id, 'file': FILE, 'watched': watched, 'position': position,
           'total': total, 'ts': ts, 'is_movie': is_movie}
    if uid is not None:
        rec['uid'] = uid
    if added is not None:
        rec['added'] = added
    return rec


def _make_sync(uid=BOX_A):
    canned = '#'.join('m%d' % i for i in range(24))
    with mock.patch.object(sync_mod, 'tl', return_value=canned):
        obj = sync_mod.DbxSync()
    obj._progress_step = mock.Mock()
    obj._calc_progress_steps = mock.Mock()
    obj.addon_uid = uid
    return obj


class ObservationStampCase(helpers.AddonTestCase):
    def test_the_scan_stamps_the_change_it_observed(self):
        # The scan record's own stamp is the time of the play.  The moment the
        # change was seen is what orders it against the other boxes, so the
        # record that wins the join carries "now".
        obj = _make_sync()
        document = _rec(1, uid=BOX_A, added=OWN, ts=100.0)
        scan = _rec(0, uid=BOX_A, added=OWN, ts=50.0, id=1)
        before = time.time()
        winner = obj._flag_rule({FILE: OWN}, True)(document, scan)
        self.assertIs(winner, scan)
        self.assertGreaterEqual(winner['ts'], before)

    def test_an_unchanged_flag_keeps_the_scan_stamp(self):
        obj = _make_sync()
        document = _rec(1, uid=BOX_A, added=OWN, ts=100.0)
        scan = _rec(1, uid=BOX_A, added=OWN, ts=50.0, id=1)
        winner = obj._flag_rule({FILE: OWN}, True)(document, scan)
        self.assertIs(winner, scan)
        self.assertEqual(winner['ts'], 50.0)


class CloudJoinCase(helpers.AddonTestCase):
    def test_a_later_lower_from_another_box_lowers_this_row(self):
        # This box's row is watched and was last seen at 100; the other box saw
        # its own row unwatched at 200, so that is the newer action.
        obj = _make_sync(BOX_B)
        local_side = _rec(1, uid=BOX_B, added=OTHER, ts=100.0)
        document = _rec(0, uid=BOX_A, added=OWN, ts=200.0)
        merged = obj._flag_rule({FILE: OTHER}, False)(local_side, document)
        self.assertEqual(merged['watched'], 0)
        self.assertEqual(merged['ts'], 200.0)
        self.assertEqual(merged['uid'], BOX_B,
                         'the state has to become this box\'s own record again')

    def test_an_older_lower_does_not_beat_a_newer_raise(self):
        obj = _make_sync(BOX_B)
        local_side = _rec(1, uid=BOX_B, added=OTHER, ts=300.0)
        document = _rec(0, uid=BOX_A, added=OWN, ts=200.0)
        merged = obj._flag_rule({FILE: OTHER}, False)(local_side, document)
        self.assertEqual(merged['watched'], 1)

    def test_a_later_raise_from_another_box_raises_this_row(self):
        obj = _make_sync(BOX_B)
        local_side = _rec(0, uid=BOX_B, added=OTHER, ts=100.0)
        document = _rec(1, uid=BOX_A, added=OWN, ts=200.0)
        merged = obj._flag_rule({FILE: OTHER}, False)(local_side, document)
        self.assertEqual(merged['watched'], 1)

    def test_a_record_without_names_cannot_lower(self):
        # Legacy record: no writer, no row marker - watched stays.
        obj = _make_sync(BOX_B)
        local_side = _rec(1, uid=BOX_B, added=OTHER, ts=100.0)
        document = _rec(0, ts=200.0)
        merged = obj._flag_rule({FILE: OTHER}, False)(local_side, document)
        self.assertEqual(merged['watched'], 1)

    def test_the_same_moment_keeps_the_one_sided_rule(self):
        obj = _make_sync(BOX_B)
        local_side = _rec(1, uid=BOX_B, added=OTHER, ts=200.0)
        document = _rec(0, uid=BOX_A, added=OWN, ts=200.0)
        merged = obj._flag_rule({FILE: OTHER}, False)(local_side, document)
        self.assertEqual(merged['watched'], 1)


class WriteDecisionCase(helpers.AddonTestCase):
    def test_a_named_record_may_lower_a_watched_row(self):
        obj = _make_sync()
        hit = _rec(1, uid=BOX_A, added=OWN, id=3)
        rec = _rec(0, uid=BOX_A, added=OWN)
        self.assertTrue(obj._needs_write(hit, rec))

    def test_a_legacy_record_may_not_lower_a_watched_row(self):
        obj = _make_sync()
        hit = _rec(1, uid=BOX_A, added=OWN, id=3)
        rec = _rec(0)
        self.assertFalse(obj._needs_write(hit, rec))


class LibraryWriteCase(helpers.AddonTestCase):
    def _run(self, obj, rec, index, skip_equal=True):
        calls = []

        def capture(command):
            calls.append(command)
            return True

        with mock.patch.object(sync_mod, '_execute_mutation', side_effect=capture), \
                mock.patch.object(sync_mod, 'wait', return_value=None):
            self.assertTrue(obj._set_info([rec], is_movie=False,
                                          skip_equal=skip_equal,
                                          index=index, sem={}))
        return calls

    def test_a_lower_writes_zero_and_clears_the_bookmark(self):
        obj = _make_sync()
        index = {sync_mod._ws_id(FILE, False):
                 {'id': 3, 'file': FILE, 'watched': 1,
                  'position': 2900.0, 'total': 3000.0,
                  'added': OWN, 'uid': BOX_A}}
        rec = _rec(0, uid=BOX_A, added=OWN)

        calls = self._run(obj, rec, index)

        self.assertTrue(any('playcount' in c and '"playcount": 0' in c
                            for c in calls), calls)
        self.assertTrue(any('resume' in c and '"position":0' in c.replace(' ', '')
                            for c in calls),
                        'the leftover bookmark has to be cleared: %s' % (calls,))

    def test_a_second_run_writes_nothing(self):
        # The row is now unwatched and has no bookmark: the record matches it.
        obj = _make_sync()
        index = {sync_mod._ws_id(FILE, False):
                 {'id': 3, 'file': FILE, 'watched': 0,
                  'position': 0.0, 'total': 0.0,
                  'added': OWN, 'uid': BOX_A}}
        rec = _rec(0, uid=BOX_A, added=OWN)
        self.assertEqual(self._run(obj, rec, index), [])

    def test_a_watched_record_still_writes_its_count(self):
        obj = _make_sync()
        index = {sync_mod._ws_id(FILE, False):
                 {'id': 3, 'file': FILE, 'watched': 0,
                  'position': 0.0, 'total': 0.0,
                  'added': OWN, 'uid': BOX_A}}
        rec = _rec(2, uid=BOX_A, added=OWN)
        calls = self._run(obj, rec, index)
        self.assertTrue(any('"playcount": 2' in c for c in calls), calls)


class TwoBoxesCase(helpers.AddonTestCase):
    """The two joins the run makes, on both boxes, twice."""

    def _merge(self, obj, document, scan, markers, cloud):
        local_side, _, _ = sync_mod.DbxSync.merge_watched(
            [document], [scan], obj._flag_rule(markers, True))
        return sync_mod.DbxSync.merge_watched(
            local_side, [cloud], obj._flag_rule(markers, False))

    def test_the_unmark_travels_and_the_second_round_is_quiet(self):
        box_a = _make_sync(BOX_A)
        box_b = _make_sync(BOX_B)

        # A: its document says watched, its row is now unwatched (the user
        # unmarked it); the cloud holds the watched record.
        document = _rec(1, uid=BOX_A, added=OWN, ts=100.0)
        scan = _rec(0, uid=BOX_A, added=OWN, ts=90.0, id=1)
        markers = {FILE: OWN}
        merged, _cl, changed_remote = self._merge(box_a, document, scan, markers,
                                                  document)
        self.assertEqual(merged[0]['watched'], 0)
        self.assertTrue(changed_remote, 'the unmark has to be uploaded')

        # B: the cloud now carries the lower; B's row is watched.  The cloud
        # needs no rewrite (the flag there is already 0) - what has to happen is
        # the library write on this box.
        cloud = merged[0]
        document_b = _rec(1, uid=BOX_B, added=OTHER, ts=80.0)
        scan_b = _rec(1, uid=BOX_B, added=OTHER, ts=80.0, id=3)
        markers_b = {FILE: OTHER}
        merged_b, _cl, _cr = self._merge(box_b, document_b, scan_b,
                                         markers_b, cloud)
        self.assertEqual(merged_b[0]['watched'], 0,
                         'the lower has to reach this box')

        # B applied it: the row is unwatched and carries no bookmark.
        applied = _rec(0, uid=BOX_B, added=OTHER, ts=merged_b[0]['ts'])
        index_b = {sync_mod._ws_id(FILE, False):
                   {'id': 3, 'file': FILE, 'watched': 1,
                    'position': 2900.0, 'total': 3000.0,
                    'added': OTHER, 'uid': BOX_B}}
        calls = []
        with mock.patch.object(sync_mod, '_execute_mutation',
                               side_effect=lambda c: calls.append(c) or True), \
                mock.patch.object(sync_mod, 'wait', return_value=None):
            box_b._set_info([applied], is_movie=False, skip_equal=True,
                            index=index_b, sem={})
        self.assertTrue(any('"playcount": 0' in c for c in calls), calls)

        # The second round: both boxes agree, so nothing moves and nothing is
        # written.  This is the property the loop bugs of the past lacked.
        merged2, _cl, changed_remote = self._merge(box_a, document, scan, markers,
                                                   merged[0])
        self.assertFalse(changed_remote)
        merged_b2, _cl, changed_remote = self._merge(box_b, merged_b[0], applied,
                                                     markers_b, merged[0])
        self.assertFalse(changed_remote)
        self.assertEqual(merged_b2[0]['watched'], 0)

    def test_a_rewatch_after_the_unmark_travels_back(self):
        # The reverse direction: the row is unwatched everywhere, then this box
        # watches it again.  Nothing may keep re-applying the old lower.
        box_a = _make_sync(BOX_A)
        cloud = _rec(0, uid=BOX_A, added=OWN, ts=500.0)
        document = _rec(0, uid=BOX_A, added=OWN, ts=500.0)
        scan = _rec(1, uid=BOX_A, added=OWN, ts=600.0, id=1)
        markers = {FILE: OWN}
        merged, _cl, changed_remote = self._merge(box_a, document, scan, markers,
                                                  cloud)
        self.assertEqual(merged[0]['watched'], 1)
        self.assertTrue(changed_remote)

        box_b = _make_sync(BOX_B)
        merged_b, _cl, _cr = self._merge(box_b,
                                         _rec(0, uid=BOX_B, added=OTHER, ts=500.0),
                                         _rec(0, uid=BOX_B, added=OTHER, ts=500.0,
                                              id=3),
                                         {FILE: OTHER}, merged[0])
        self.assertEqual(merged_b[0]['watched'], 1,
                         'the re-watch has to reach the other box')
