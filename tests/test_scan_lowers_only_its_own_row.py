# tests/test_scan_lowers_only_its_own_row.py
"""The scan may lower a watched flag only for the records this box wrote.

The merge rule "watched beats unwatched" is one-sided: a user who unmarks an
episode in the Kodi UI changes the DB of this box, the document still holds the
old flag, and the next run puts the flag back.  That is not a bug of the rule -
the rule cannot know whose action the change was, because the document is shared
and a record in it does not say who wrote it.

So a record carries the box that wrote it (uid) and the row that write was about
(dateadded, the only per-row time Kodi has - there is no last-modified column in
the schema and bookmark carries no time).  A record is this box's memory only
when both name this box:

- uid is this box, and
- the marker is still this box's row marker, so the row was not created again by
  a clean-and-rescan.

A record written by another box is that box's action, and no other box may lower
it.  A record written before the fields existed carries neither, so it cannot be
lowered.

The rule applies to both joins: the scan joins the local side, and the merge with
the shared document has to use the same rule, otherwise the document puts the
flag back and the action taken here never travels.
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

OWN = 100.0
OTHER = 200.0
BOX_A = 'box-a'
BOX_B = 'box-b'


def _rec(file, watched, uid=None, added=None, ts=0.0, position=0.0, total=0.0,
         id=-1, is_movie=False):
    rec = {'id': id, 'file': file, 'watched': watched, 'position': position,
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


def _epoch(text):
    return time.mktime(time.strptime(text, '%Y-%m-%d %H:%M:%S'))


class FlagRuleCase(helpers.AddonTestCase):
    def test_the_scan_can_still_raise_a_flag(self):
        # Raising is not restricted: a flag the library holds is an action this
        # box took, and the union of the two sides is what the shared document
        # needs.
        obj = _make_sync()
        document = _rec('show/ep.strm', 0, uid=BOX_B, added=OTHER)
        own = _rec('show/ep.strm', 1, uid=BOX_A, added=OWN, id=1)
        self.assertIs(obj._flag_rule({'show/ep.strm': OWN}, True)(document, own), own)

    def test_the_scan_lowers_the_flag_of_the_record_this_box_wrote(self):
        # This box wrote the record and the row is still the same one, so the
        # unmark happened here.
        obj = _make_sync()
        document = _rec('show/ep.strm', 1, uid=BOX_A, added=OWN)
        own = _rec('show/ep.strm', 0, uid=BOX_A, added=OWN, id=1)
        self.assertIs(obj._flag_rule({'show/ep.strm': OWN}, True)(document, own), own)

    def test_a_record_of_another_box_is_not_lowered(self):
        # The state in the document is that box's action; this box's local view
        # cannot overwrite it.
        obj = _make_sync()
        document = _rec('show/ep.strm', 1, uid=BOX_B, added=OTHER)
        own = _rec('show/ep.strm', 0, uid=BOX_A, added=OWN, id=1)
        self.assertIs(obj._flag_rule({'show/ep.strm': OWN}, True)(document, own), document)

    def test_a_foreign_record_is_not_lowered_even_with_this_boxs_marker(self):
        """The marker alone is not enough - it names the row, not the writer.

        Box A wrote the record, box B watched later and wrote the same record.
        If the marker were carried through, B's write would look like A's memory
        and A would lower a state A did not take.
        """
        obj = _make_sync()
        document = _rec('show/ep.strm', 1, uid=BOX_B, added=OWN)
        own = _rec('show/ep.strm', 0, uid=BOX_A, added=OWN, id=1)
        self.assertIs(obj._flag_rule({'show/ep.strm': OWN}, True)(document, own), document)

    def test_a_record_without_the_writer_is_not_lowered(self):
        # A record written before the fields existed says nothing about who wrote
        # it, so there is no evidence that the change happened here.
        obj = _make_sync()
        document = _rec('show/ep.strm', 1, added=OWN)
        own = _rec('show/ep.strm', 0, uid=BOX_A, added=OWN, id=1)
        self.assertIs(obj._flag_rule({'show/ep.strm': OWN}, True)(document, own), document)

    def test_a_record_without_the_row_marker_is_not_lowered(self):
        # The writer is known, but the row the write was about is not, so a
        # clean-and-rescan cannot be told from an unmark.
        obj = _make_sync()
        document = _rec('show/ep.strm', 1, uid=BOX_A)
        own = _rec('show/ep.strm', 0, uid=BOX_A, added=OWN, id=1)
        self.assertIs(obj._flag_rule({'show/ep.strm': OWN}, True)(document, own), document)

    def test_a_rebuilt_row_is_not_lowered(self):
        # A clean-and-rescan creates the row again with a new dateadded. The flag
        # the document holds came from before the rebuild, so the library
        # answering unwatched is not an unmark - it is a row this box never watched.
        obj = _make_sync()
        document = _rec('show/ep.strm', 1, uid=BOX_A, added=OWN)
        own = _rec('show/ep.strm', 0, uid=BOX_A, added=300.0, id=1)
        self.assertIs(obj._flag_rule({'show/ep.strm': 300.0}, True)(document, own), document)

    def test_the_document_join_uses_the_same_rule_on_the_other_side(self):
        """The merge with the shared document has to use the rule too.

        The local side is this box's state, the remote side is the shared
        document.  Without the rule the document puts the flag back and the
        action taken here never reaches the other boxes.
        """
        obj = _make_sync()
        local_side = _rec('show/ep.strm', 0, uid=BOX_A, added=OWN)
        document = _rec('show/ep.strm', 1, uid=BOX_A, added=OWN)
        self.assertIs(obj._flag_rule({'show/ep.strm': OWN}, False)(local_side, document),
                      local_side)

    def test_the_document_join_still_keeps_a_foreign_record(self):
        obj = _make_sync()
        local_side = _rec('show/ep.strm', 0, uid=BOX_A, added=OWN)
        document = _rec('show/ep.strm', 1, uid=BOX_B, added=OTHER)
        self.assertIs(obj._flag_rule({'show/ep.strm': OWN}, False)(local_side, document),
                      document)

    def test_the_rule_only_replaces_the_flag_step_not_the_stamp_tie(self):
        # Same flag on both sides: the play stamp still decides, the rule is not
        # consulted and the record that was written later wins.
        obj = _make_sync()
        document = _rec('show/ep.strm', 0, uid=BOX_A, added=OWN, position=50.0, ts=100.0)
        own = _rec('show/ep.strm', 0, uid=BOX_A, added=OWN, position=60.0, ts=200.0, id=1)
        merged, _cl, _cr = sync_mod.DbxSync.merge_watched(
            [document], [own], obj._flag_rule({'show/ep.strm': OWN}, True))
        self.assertEqual(merged[0]['position'], 60.0)

    def test_the_end_to_end_join_carries_the_unmark_to_the_shared_document(self):
        """The two joins together, the way _watch_sync_locked runs them."""
        obj = _make_sync()
        document = _rec('show/ep.strm', 1, uid=BOX_A, added=OWN, ts=100.0, is_movie=False)
        scan = _rec('show/ep.strm', 0, uid=BOX_A, added=OWN, ts=200.0, id=1, is_movie=False)
        markers = sync_mod.DbxSync._scan_markers([scan])
        local_side, _, _ = sync_mod.DbxSync.merge_watched(
            [document], [scan], obj._flag_rule(markers, True))
        merged, _, changed_remote = sync_mod.DbxSync.merge_watched(
            local_side, [document], obj._flag_rule(markers, False))
        self.assertEqual(merged[0]['watched'], 0)
        self.assertTrue(changed_remote, 'the unmark has to be uploaded')

    def test_the_marker_survives_when_the_stamp_wins_the_tie(self):
        # The player's record carries no marker (the row its write was about is
        # not known there), the scan record does. The stamp decides the state,
        # the marker is metadata, so the merged record keeps both.
        obj = _make_sync()
        player = _rec('show/ep.strm', 1, uid=BOX_A, ts=500.0)
        scan = _rec('show/ep.strm', 1, uid=BOX_A, added=OWN, ts=200.0, id=1)
        merged, _cl, _cr = sync_mod.DbxSync.merge_watched(
            [player], [scan], obj._flag_rule({'show/ep.strm': OWN}, True),
            (BOX_A, {'show/ep.strm': OWN}))
        self.assertEqual(merged[0]['ts'], 500.0)
        self.assertEqual(merged[0].get('added'), OWN)

    def test_a_foreign_marker_is_not_attached_to_this_boxs_record(self):
        # Attaching another box's marker would make this box's record look like
        # that box's memory.
        obj = _make_sync()
        winner = _rec('show/ep.strm', 1, uid=BOX_A, ts=500.0)
        loser = _rec('show/ep.strm', 1, uid=BOX_B, added=OTHER, ts=200.0)
        merged, _cl, _cr = sync_mod.DbxSync.merge_watched(
            [winner], [loser], obj._flag_rule({'show/ep.strm': OWN}, True),
            (BOX_A, {'show/ep.strm': OWN}))
        self.assertNotIn('added', merged[0])

    def test_the_plain_merge_keeps_the_one_sided_rule(self):
        # Without a rule neither side is this box's library, so no side may lower
        # the flag.
        document = _rec('show/ep.strm', 1, uid=BOX_A, added=OWN)
        other = _rec('show/ep.strm', 0, uid=BOX_A, added=OWN)
        merged, _cl, _cr = sync_mod.DbxSync.merge_watched([document], [other])
        self.assertEqual(merged[0]['watched'], 1)


class WriterCarriedCase(helpers.AddonTestCase):
    def test_the_scan_record_names_the_box_that_read_the_row(self):
        obj = _make_sync()
        self.jsonrpc('VideoLibrary.GetMovies', (
            '{"jsonrpc": "2.0", "id": 1, "result": {"movies": ['
            '{"movieid": 1, "file": "a.strm", "playcount": 0,'
            ' "resume": {"position": 0.0, "total": 0.0},'
            ' "lastplayed": "2023-10-10 19:16:52",'
            ' "dateadded": "2023-10-09 16:31:56"}]}}'))
        rec = obj._getmovies()[0]
        self.assertEqual(rec['uid'], obj.addon_uid)
        self.assertEqual(rec['added'], _epoch('2023-10-09 16:31:56'))

    def test_unpack_preserves_the_writer_and_the_marker(self):
        # Both have to survive the document: without them the merge cannot tell
        # this box's own record from one it received.
        obj = _make_sync()
        rows = [{'id': 1, 'file': 'show/ep.strm', 'watched': 1,
                 'position': 0.0, 'total': 0.0, 'ts': 100.0,
                 'added': 100.0, 'uid': BOX_A}]
        unpacked = obj._unpack(obj._pack(rows))[0]
        self.assertEqual(unpacked.get('uid'), BOX_A)
        self.assertEqual(unpacked.get('added'), 100.0)

    def test_a_record_written_before_the_fields_existed_stays_without_them(self):
        obj = _make_sync()
        rows = [{'id': 1, 'file': 'show/ep.strm', 'watched': 1,
                 'position': 0.0, 'total': 0.0, 'ts': 100.0}]
        unpacked = obj._unpack(obj._pack(rows))[0]
        self.assertNotIn('uid', unpacked)
        self.assertNotIn('added', unpacked)

    def test_put_changes_record_names_this_box_as_the_writer(self):
        obj = _make_sync()
        os.makedirs(os.path.dirname(obj.inf_f_path), exist_ok=True)
        obj.put_changes_record('show/ep.strm', 1, 0.0, 100.0, False)
        _info, _mov_pack, tvs_pack = obj._get_unpacked(obj.inf_f_path)
        record = obj._unpack(tvs_pack)[0]
        self.assertEqual(record.get('uid'), obj.addon_uid)

    def test_put_changes_record_carries_its_own_marker_forward(self):
        # The stamp is new, the row is the same one this box wrote before.
        obj = _make_sync()
        os.makedirs(os.path.dirname(obj.inf_f_path), exist_ok=True)
        row = {'id': 1, 'file': 'show/ep.strm', 'watched': 0,
               'position': 10.0, 'total': 100.0, 'ts': 100.0,
               'added': 100.0, 'uid': obj.addon_uid}
        obj._write_watched_packs([], [row])
        obj.put_changes_record('show/ep.strm', 1, 0.0, 100.0, False)
        _info, _mov_pack, tvs_pack = obj._get_unpacked(obj.inf_f_path)
        record = obj._unpack(tvs_pack)[0]
        self.assertEqual(record.get('added'), 100.0)
        self.assertEqual(record.get('uid'), obj.addon_uid)

    def test_put_changes_record_does_not_carry_a_foreign_marker_forward(self):
        # The marker names the row as the box that wrote the record saw it.
        # Carrying another box's marker would make this box's write look like
        # that box's memory, and the flag rule would let this box lower a state
        # it did not take.
        obj = _make_sync()
        os.makedirs(os.path.dirname(obj.inf_f_path), exist_ok=True)
        row = {'id': 1, 'file': 'show/ep.strm', 'watched': 0,
               'position': 10.0, 'total': 100.0, 'ts': 100.0,
               'added': 100.0, 'uid': BOX_B}
        obj._write_watched_packs([], [row])
        obj.put_changes_record('show/ep.strm', 1, 0.0, 100.0, False)
        _info, _mov_pack, tvs_pack = obj._get_unpacked(obj.inf_f_path)
        record = obj._unpack(tvs_pack)[0]
        self.assertEqual(record.get('uid'), obj.addon_uid)
        self.assertNotIn('added', record)


if __name__ == '__main__':
    import unittest
    unittest.main()
