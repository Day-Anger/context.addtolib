# tests/test_a_counted_record_has_no_bookmark.py
"""The playcount is the state of a watched row; the bookmark is not.

The count is a real count, not a 0..1 flag: the library holds rows with 1, 2, 3
and 4 plays, and a record with 2 must travel as 2, not as 1 - writing 1 leaves
the library disagreeing with the document by one forever.

The resume is a separate fact, but only for an *unwatched* row.  A real library holds rows with both, and that is not what a user sees: the.pitt s01e02 was watched on one box and
came back on the other with a bookmark at 2921 of 3012 seconds - four seconds
before the end - and Kodi, which draws the progress bar for any item with a
bookmark, showed a watched episode as "not finished".  Then s01e03 did the same.
Kodi itself never keeps those two together: marking an item watched clears the
bookmark, and the pair only appears when a watched item is started again and
left.  So a watched record travels with its count and no resume, and a box that
shows the checkmark is not un-checked by a document.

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


def _rec(file, watched=0, position=0.0, total=0.0, ts=0.0, id=-1, is_movie=False):
    return {'id': id, 'file': file, 'watched': watched, 'is_movie': is_movie,
            'position': position, 'total': total, 'ts': ts}


def _make_sync():
    canned = '#'.join('m%d' % i for i in range(24))
    with mock.patch.object(sync_mod, 'tl', return_value=canned):
        obj = sync_mod.DbxSync()
    obj._progress_step = mock.Mock()
    obj._calc_progress_steps = mock.Mock()
    return obj


class CountAndBookmarkCase(helpers.AddonTestCase):

    def test_a_counted_record_has_no_bookmark(self):
        # A row that was finished and then started again: count 2, position 65%.
        # The count is what travels; the 65% would make it look unfinished.
        self.assertEqual(
            sync_mod._watch_state(_rec('show/ep.strm', watched=2,
                                       position=1355.0, total=1364.0)),
            (2, 0.0, 0.0))

    def test_an_unfinished_record_keeps_its_bookmark(self):
        self.assertEqual(
            sync_mod._watch_state(_rec('show/ep.strm', watched=0,
                                       position=300.0, total=3600.0)),
            (0, 300.0, 3600.0))

    def test_a_resume_under_the_kodi_start_threshold_is_dropped(self):
        # ignoresecondsatstart = 180: Kodi creates no resume point before it.
        self.assertEqual(
            sync_mod._watch_state(_rec('show/ep.strm', watched=0,
                                       position=120.0, total=3600.0)),
            (0, 0.0, 0.0))

    def test_the_document_holds_what_the_write_puts(self):
        obj = _make_sync()
        doc = obj._watch_document('1.0', [], [_rec('show/ep.strm', watched=2,
                                                   position=1355.0, total=1364.0)])
        row = persistence.decode_document(doc, 'WATCHSYNC', {1})[1]['episodes'][0]
        self.assertEqual((row['watched'], row['position'], row['total']),
                         (2, 0.0, 0.0))

    def test_the_parser_is_not_where_the_rule_lives(self):
        """_unpack reads what was written; the rule is not a parser rule."""
        obj = _make_sync()
        rows = [{'id': 1, 'file': 'show/ep.strm', 'watched': 2,
                 'position': 1355.0, 'total': 1364.0, 'ts': 2.0}]
        packed = obj._pack(rows)
        self.assertEqual(obj._unpack(packed), rows)

    def test_a_bookmark_on_a_counted_record_is_not_a_change(self):
        """The half that must NOT travel any more.

        Both sides have the same count; one of them also carries a bookmark on
        that counted row.  That is not a state the other box should be given -
        it is what made a watched episode look unfinished over there.
        """
        here = _rec('show/ep.strm', watched=2, position=1355.0, total=1364.0)
        there = _rec('show/ep.strm', watched=2, position=0.0, total=0.0)
        merged, changed_local, changed_remote = sync_mod.DbxSync.merge_watched(
            [here], [there])
        self.assertFalse(changed_remote, 'the counted bookmark is not a change')
        self.assertFalse(changed_local)
        self.assertEqual(sync_mod._watch_state(merged[0]), (2, 0.0, 0.0))

    def test_the_write_puts_the_count_not_one(self):
        """Writing 1 for a record that holds 2 leaves the library disagreeing
        with the document by one forever - the same row is committed on every
        pass.  The resume of a counted record is not written at all."""
        obj = _make_sync()
        calls = []
        index = obj._identity_index([{'id': 7, 'file': 'show/ep.strm',
                                      'watched': 0, 'position': 0.0,
                                      'total': 0.0}], is_movie=False)
        with mock.patch.object(sync_mod, '_execute_mutation',
                               side_effect=lambda command: calls.append(command) or True):
            with mock.patch.object(sync_mod, 'wait'):
                obj._set_info([_rec('show/ep.strm', watched=2,
                                    position=1355.0, total=1364.0)],
                              is_movie=False, skip_equal=True, index=index, sem={})
        self.assertTrue(any('playcount": 2' in call for call in calls), calls)
        self.assertFalse(any('"position":1355.0' in call for call in calls), calls)

    def test_the_document_converges_after_one_write(self):
        obj = _make_sync()
        os.makedirs(os.path.dirname(obj.inf_f_path), exist_ok=True)
        doc = obj._watch_document('1.0', [], [_rec('show/ep.strm', watched=2,
                                                   position=1355.0, total=1364.0)])
        with open(obj.inf_f_path, 'w', encoding='utf-8') as stream:
            stream.write(doc)
        _info, _mov, tvs = obj._get_unpacked(obj.inf_f_path)
        recs = obj._unpack(tvs)
        self.assertEqual((recs[0]['watched'], recs[0]['position'], recs[0]['total']),
                         (2, 0.0, 0.0))
        # The same run again finds nothing to do: the file and the library are
        # one state, so the row is not committed a second time.  The library row
        # is the state the write leaves behind: the count, no bookmark.
        library = _rec('show/ep.strm', watched=2)
        index = {sync_mod._ws_id(library['file'], False): library}
        self.assertFalse(obj._differs_from_library(recs[0], index, {}))
        self.assertFalse(obj._watched_differs(recs[0], [recs[0]]))


if __name__ == '__main__':
    import unittest
    unittest.main()
