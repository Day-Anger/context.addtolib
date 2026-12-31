# tests/test_scan_carries_the_play_stamp.py
"""The scan can only be evidence for a row it really played (sync.py).

The scan carries a play stamp for a row it really played.  Without it the scan
can add a record and raise a flag but never win a stamp tie: for two records with the same flag the file's
stamped record always beat the state this box's own library holds.

Kodi answers lastplayed and dateadded. On a live box 148 of the 225 unwatched
rows with a lastplayed have it equal to dateadded - that is the time the row was
added, not a play event, so it is not evidence of an action and the scan defers
with 0.0 for those rows. A row whose lastplayed is later than its dateadded was
really played on this box, and that stamp is what lets the scan win.

The stamp decides a tie between two records with the same flag; it does not
decide the flag itself. Which side may lower a flag is a separate rule - see
test_scan_lowers_only_its_own_row.py.
Run with: python tests/run_all.py
"""

from __future__ import annotations

import json
import time
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.sync as sync_mod


def _make_sync():
    canned = '#'.join('m%d' % i for i in range(24))
    with mock.patch.object(sync_mod, 'tl', return_value=canned):
        obj = sync_mod.DbxSync()
    obj._progress_step = mock.Mock()
    obj._calc_progress_steps = mock.Mock()
    return obj


def _epoch(text):
    return time.mktime(time.strptime(text, '%Y-%m-%d %H:%M:%S'))


class CommandFieldsCase(helpers.AddonTestCase):
    def test_the_scan_commands_ask_for_the_stamp_fields(self):
        obj = _make_sync()
        for name in ('cmd_mov', 'cmd_tvs_eps_page', 'cmd_mov_w', 'cmd_tvs_w'):
            properties = json.loads(getattr(obj, name).replace('%s', '1').replace('%d', '1'))['params']['properties']
            for field in ('lastplayed', 'dateadded'):
                self.assertIn(field, properties, f'{name}: {field} not requested')


class PlayStampCase(helpers.AddonTestCase):
    def _scan_movie(self, obj, lastplayed, dateadded):
        self.jsonrpc('VideoLibrary.GetMovies', json.dumps({
            'jsonrpc': '2.0', 'id': 1, 'result': {'movies': [
                {'movieid': 1, 'file': 'a.strm', 'playcount': 0,
                 'resume': {'position': 10.0, 'total': 100.0},
                 'lastplayed': lastplayed, 'dateadded': dateadded}]}}))
        return obj._getmovies()[0]

    def test_a_row_stamped_at_add_time_defers(self):
        obj = _make_sync()
        rec = self._scan_movie(obj, '2023-10-09 16:31:56', '2023-10-09 16:31:56')
        self.assertEqual(rec['ts'], 0.0,
                         'the add time is not evidence of an action')

    def test_a_row_never_played_defers(self):
        obj = _make_sync()
        rec = self._scan_movie(obj, '', '2023-10-09 16:31:56')
        self.assertEqual(rec['ts'], 0.0)

    def test_a_row_really_played_carries_its_play_stamp(self):
        obj = _make_sync()
        rec = self._scan_movie(obj, '2023-10-10 19:16:52', '2023-10-10 19:10:34')
        self.assertEqual(rec['ts'], _epoch('2023-10-10 19:16:52'))

    def test_the_play_stamp_lets_the_scan_win_a_tie_it_used_to_lose(self):
        """Same flag, both sides stamped: the later one wins.

        The file remembers a resume from another box stamped 100; this box played
        the row later, so its own bookmark is the state that has to be shared.
        """
        file_rec = {'id': -1, 'file': 'show/ep.strm', 'watched': 0,
                    'position': 50.0, 'total': 100.0, 'ts': 100.0, 'is_movie': False}
        scan_rec = {'id': 1, 'file': 'show/ep.strm', 'watched': 0,
                    'position': 60.0, 'total': 100.0, 'ts': 200.0, 'is_movie': False}
        merged, _cl, _cr = sync_mod.DbxSync.merge_watched([file_rec], [scan_rec])
        self.assertEqual(merged[0]['position'], 60.0)

    def test_a_row_that_was_only_added_still_loses_the_tie(self):
        file_rec = {'id': -1, 'file': 'show/ep.strm', 'watched': 0,
                    'position': 50.0, 'total': 100.0, 'ts': 100.0, 'is_movie': False}
        scan_rec = {'id': 1, 'file': 'show/ep.strm', 'watched': 0,
                    'position': 0.0, 'total': 0.0, 'ts': 0.0, 'is_movie': False}
        merged, _cl, _cr = sync_mod.DbxSync.merge_watched([file_rec], [scan_rec])
        self.assertEqual(merged[0]['position'], 50.0)

    def test_the_stamp_does_not_replace_the_flag_comparison(self):
        """In the document-to-document join the flag is compared before the stamp.

        The scan join has its own rule for the flag - see
        test_scan_lowers_only_its_own_row.py.  Here neither side is this box's
        library, so a later stamp does not let one box overwrite the other box's
        memory of the flag.
        """
        file_rec = {'id': -1, 'file': 'show/ep.strm', 'watched': 1,
                    'position': 0.0, 'total': 0.0, 'ts': 100.0, 'is_movie': False}
        scan_rec = {'id': 1, 'file': 'show/ep.strm', 'watched': 0,
                    'position': 0.0, 'total': 0.0, 'ts': 200.0, 'is_movie': False}
        merged, _cl, _cr = sync_mod.DbxSync.merge_watched([file_rec], [scan_rec])
        self.assertEqual(merged[0]['watched'], 1)


if __name__ == '__main__':
    import unittest
    unittest.main()
