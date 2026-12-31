# tests/test_set_info_redundant_write.py
"""A commit the library already agrees with is not a write, it is a redraw.

Every JSONRPC mutation of the video library makes Kodi announce
VideoLibrary.OnUpdate, and the GUI redraws the windows for that announcement -
this is the flicker the owner sees on the add-on tiles and on the movies and
series views. The apply phase must not commit each row twice: the playcount and
then the resume, even when the resume was already what the record asked for.

A real library holds about 1044 watched rows and 100 bookmarks in total,
11 of them on watched rows - so for about 1033 records the resume write
changes nothing.  A run of about 413 records shows 826 SetEpisodeDetails
calls: every record is committed twice, half of them for nothing.
Run with: python tests/run_all.py
"""

from __future__ import annotations

from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.sync as sync_mod


def _obj():
    obj = object.__new__(sync_mod.DbxSync)
    obj._progress_step = mock.Mock()
    obj._calc_progress_steps = mock.Mock()
    obj.prog_msgs = [''] * 20
    obj.cmd_set_mov = 'SetMovieDetails resume %s %s %s'
    obj.cmd_set_movw = 'SetMovieDetails playcount %s %s'
    obj.cmd_set_tvs = 'SetEpisodeDetails resume %s %s %s'
    obj.cmd_set_tvsw = 'SetEpisodeDetails playcount %s %s'
    return obj


def _row(file, watched, position, total):
    return {'id': 7, 'file': file, 'watched': watched,
            'position': position, 'total': total}


def _rec(file, watched, position, total):
    return {'file': file, 'watched': watched, 'position': position, 'total': total}


class RedundantWriteCase(helpers.AddonTestCase):

    def _run(self, records, rows, skip_equal: bool):
        calls = []

        def execute(command):
            calls.append(command)
            return True

        obj = _obj()
        index = obj._identity_index(rows, True)
        with mock.patch.object(sync_mod, '_execute_mutation', side_effect=execute):
            with mock.patch.object(sync_mod, 'wait'):
                self.assertTrue(obj._set_info(records, is_movie=True,
                                              skip_equal=skip_equal,
                                              index=index, sem={}))
        return calls

    def test_a_record_that_only_needs_the_playcount_commits_once(self):
        # The library holds no resume for this row, and the record asks for no
        # resume: the playcount is the whole change.
        calls = self._run([_rec('movie.strm', 1, 0, 0)],
                          [_row('movie.strm', 0, 0, 0)], skip_equal=True)
        self.assertEqual(len(calls), 1, f'commits: {calls}')
        self.assertIn('playcount', calls[0])

    def test_a_resume_the_library_does_not_hold_is_still_written(self):
        # The record says the file has no bookmark and the library holds one, so
        # clearing it is a real change and the second commit stays.
        calls = self._run([_rec('movie.strm', 1, 0, 0)],
                          [_row('movie.strm', 0, 42.0, 100.0)], skip_equal=True)
        self.assertEqual(len(calls), 2, f'commits: {calls}')
        self.assertTrue(any('playcount' in c for c in calls))
        self.assertTrue(any('resume 7 0' in c for c in calls), calls)

    def test_a_record_holding_a_count_and_a_bookmark_writes_both(self):
        # A finished item that was started again and left in the middle: the
        # count and that resume are two facts, and the resume is a real place to
        # continue from (33% of 3600 s, past Kodi's 180 s start threshold).
        calls = self._run([_rec('movie.strm', 2, 1200.0, 3600.0)],
                          [_row('movie.strm', 0, 0, 0)], skip_equal=True)
        self.assertEqual(len(calls), 2, f'commits: {calls}')
        self.assertTrue(any('playcount 7 2' in c for c in calls), calls)
        self.assertTrue(any('resume 7 1200.0 3600.0' in c for c in calls), calls)

    def test_the_full_write_contract_is_kept_when_equal_records_are_not_skipped(self):
        # The pinned contract (test_kodi_mutation_contract_batch.py) counts a
        # mutation of an equal record, so the skip belongs to the caller that
        # asked for skip_equal and to nothing else.
        calls = self._run([_rec('movie.strm', 1, 0, 0)],
                          [_row('movie.strm', 0, 0, 0)], skip_equal=False)
        self.assertEqual(len(calls), 2, f'commits: {calls}')

    def test_a_repair_of_a_thousand_records_commits_a_thousand_times(self):
        # The measure of the flicker: one announcement per commit, so half the
        # commits is half the redraws of the windows the user is looking at.
        records = [_rec('m%d.strm' % i, 1, 0, 0) for i in range(1000)]
        rows = [_row('m%d.strm' % i, 0, 0, 0) for i in range(1000)]
        calls = self._run(records, rows, skip_equal=True)
        self.assertEqual(len(calls), 1000,
                         f'{len(calls)} commits for 1000 records')

    def test_a_record_the_library_already_agrees_with_commits_nothing(self):
        calls = self._run([_rec('movie.strm', 1, 0, 0)],
                          [_row('movie.strm', 1, 0, 0)], skip_equal=True)
        self.assertEqual(calls, [], 'an equal record must not be committed')

    def test_a_record_without_a_row_in_this_library_commits_nothing(self):
        calls = self._run([_rec('gone.strm', 1, 0, 0)], [], skip_equal=True)
        self.assertEqual(calls, [])


if __name__ == '__main__':
    import unittest
    unittest.main()
