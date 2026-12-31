# tests/test_watch_identity.py
"""What two boxes compare a watched record by.

_ws_key is the spelling a box writes into the shared document; _ws_id is the
identity the apply step compares.  The file and the Kodi library build their
key at different depth (a movie is one segment, an episode is two), with
different case (Windows preserves, Linux and Android are case-sensitive) and
with different Unicode form (APFS normalizes, ext4 and NTFS store the bytes as
they were given), so a suffix test was both wrong and lucky: "a.strm" matched
"show/a.strm", and "Show/E.strm" never met "show/e.strm".
Run with: python tests/run_all.py
"""

from __future__ import annotations

import os
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.sync as sync_mod


def _rec(file, watched=0, position=0.0, total=100.0, ts=0.0, id=-1, is_movie=False):
    return {'id': id, 'file': file, 'watched': watched,
            'position': position, 'total': total, 'ts': ts, 'is_movie': is_movie}


def _make_sync():
    canned = '#'.join('m%d' % i for i in range(24))
    with mock.patch.object(sync_mod, 'tl', return_value=canned):
        obj = sync_mod.DbxSync()
    obj._progress_step = mock.Mock()
    obj._calc_progress_steps = mock.Mock()
    return obj


class CanonicalIdentityCase(helpers.AddonTestCase):
    def test_a_trailing_separator_does_not_make_an_empty_segment(self):
        # A path from the Kodi DB ends with a separator, so the naive rule
        # "last two segments" gave "/ep.strm" and found nothing at all.
        self.assertEqual(sync_mod._ws_id('the.rookie/the.rookie.s01e01.strm/', False),
                         'the.rookie/the.rookie.s01e01.strm')
        self.assertEqual(sync_mod._ws_id('//the.rookie//ep.strm', False),
                         'the.rookie/ep.strm')

    def test_case_and_unicode_form_are_one_identity(self):
        self.assertEqual(sync_mod._ws_id('The.Rookie/Ep.strm', False),
                         'the.rookie/ep.strm')
        composed = 'caf\u00e9/ep.strm'
        decomposed = 'cafe\u0301/ep.strm'
        self.assertNotEqual(composed, decomposed)
        self.assertEqual(sync_mod._ws_id(composed, False),
                         sync_mod._ws_id(decomposed, False))

    def test_a_movie_is_one_segment_and_an_episode_is_two(self):
        # The library row of a movie is the file name, the record key carries
        # the folder of the library, and the two must still meet.
        self.assertEqual(sync_mod._ws_id('Movies/a.strm', True),
                         sync_mod._ws_id('a.strm', True))
        self.assertNotEqual(sync_mod._ws_id('show/a.strm', False),
                            sync_mod._ws_id('a.strm', False))

    def test_the_suffix_test_matches_a_deeper_record(self):
        # A suffix test would land a movie key of one segment on a TV record
        # with the same file name; the identity compares whole segments.
        self.assertTrue(sync_mod._ws_key('show/a.strm').endswith(
            sync_mod._ws_key('a.strm')))
        self.assertNotEqual(sync_mod._ws_id('show/a.strm', False),
                            sync_mod._ws_id('a.strm', False))

    def test_the_number_of_an_episode_is_a_number(self):
        # JSON-RPC answers 1, the file name carries "01".
        self.assertEqual(sync_mod._ws_semantic('the.rookie', 1, 1),
                         sync_mod._ws_semantic_name(
                             'the.rookie/the.rookie.s01e01.strm', False))
        self.assertEqual(sync_mod._ws_semantic('the.rookie', 1, 7),
                         sync_mod._ws_semantic_name('the.rookie/1x07.strm', False))

    def test_a_show_is_read_word_by_word(self):
        # The folder of the addon and the name the provider shows spell one
        # thing differently.
        self.assertEqual(sync_mod._ws_semantic('9-1-1: lone star', 1, 1),
                         sync_mod._ws_semantic_name(
                             '9-1-1.lone.star/9-1-1.lone.star.s01e01.strm', False))

    def test_the_show_is_the_folder_not_the_library_prefix(self):
        # put_changes_record writes the path relative to the profile, so a
        # record carries the prefix of the library, and the name of the folder
        # of the library is a setting that differs from box to box.
        self.assertEqual(sync_mod._ws_semantic_name(
            'LIB/TV Shows/the.rookie/the.rookie.s01e01.strm', False),
            'the.rookie/1/1')
        self.assertEqual(sync_mod._ws_semantic_name(
            'Сериалы/the.rookie/the.rookie.s01e01.strm', False),
            'the.rookie/1/1')


class LookupCase(helpers.AddonTestCase):
    def test_the_semantic_tier_finds_a_row_keyed_by_a_url(self):
        obj = _make_sync()
        row = {'id': 5, 'file': 'the.rookie/the.rookie.s01e01.strm',
               'sem': sync_mod._ws_semantic('the.rookie', 1, 1)}
        sem = {row['sem']: row}
        # The record comes in with the settings spelling of another box.
        hit = obj._identity_lookup('the.rookie/the.rookie.s01.e01.strm', {}, sem, False)
        self.assertIs(hit, row)

    def test_an_identity_of_zero_is_not_a_miss(self):
        obj = _make_sync()
        row = {'id': 0, 'file': 'the.rookie/ep.strm'}
        index = {sync_mod._ws_id(row['file'], False): row}
        self.assertIs(obj._identity_lookup('the.rookie/ep.strm', index, {}, False), row)

    def test_a_record_the_library_does_not_have_is_not_a_difference(self):
        obj = _make_sync()
        self.assertFalse(obj._differs_from_library(
            _rec('the.rookie/ep.strm', watched=1), {}, {}))

    def test_a_different_state_in_the_library_is_a_difference(self):
        obj = _make_sync()
        index = {sync_mod._ws_id('the.rookie/ep.strm', False):
                 {'id': 9, 'file': 'the.rookie/ep.strm', 'watched': 0,
                  'position': 0.0, 'total': 100.0}}
        self.assertTrue(obj._differs_from_library(
            _rec('the.rookie/ep.strm', watched=1), index, {}))
        # the same state already in the library: nothing to write
        self.assertFalse(obj._differs_from_library(
            _rec('THE.RooKIE/ep.strm', watched=0), index, {}))


class SkipEqualCase(helpers.AddonTestCase):
    """The skip must be asked for: the mutation contract expects a write of an
    equal record, so the apply step opts in and the plain call does not."""

    def _run(self, obj, info_list, is_movie, **kwargs):
        calls = []
        with mock.patch.object(sync_mod, '_execute_mutation',
                               side_effect=lambda command: calls.append(command) or True), \
                mock.patch.object(sync_mod, 'wait'):
            self.assertTrue(obj._set_info(info_list, is_movie=is_movie, **kwargs))
        return calls

    def test_the_default_still_writes_an_equal_record(self):
        obj = _make_sync()
        obj._gettvshows = mock.Mock(return_value=[
            {'id': 3, 'file': 'show/ep.strm', 'watched': 1,
             'position': 0.0, 'total': 100.0}])
        calls = self._run(obj, [_rec('show/ep.strm', watched=1)], is_movie=False)
        self.assertTrue(calls)
        self.assertIn('3', calls[0])

    def test_skip_equal_keeps_the_library_as_it_is(self):
        obj = _make_sync()
        index = {sync_mod._ws_id('show/ep.strm', False):
                 {'id': 3, 'file': 'show/ep.strm', 'watched': 1,
                  'position': 0.0, 'total': 100.0}}
        calls = self._run(obj, [_rec('show/ep.strm', watched=1)], is_movie=False,
                          index=index, sem={}, skip_equal=True)
        self.assertFalse(calls)

    def test_the_pause_is_paid_only_after_a_real_mutation(self):
        obj = _make_sync()
        index = {sync_mod._ws_id('show/ep.strm', False):
                 {'id': 3, 'file': 'show/ep.strm', 'watched': 1,
                  'position': 0.0, 'total': 100.0}}
        paused = []
        with mock.patch.object(sync_mod, '_execute_mutation', return_value=True), \
                mock.patch.object(sync_mod, 'wait', side_effect=lambda value: paused.append(value)), \
                mock.patch.object(sync_mod.time, 'monotonic',
                                  side_effect=[100.0, 100.04]):
            self.assertTrue(obj._set_info([_rec('show/ep.strm', watched=1)],
                                          is_movie=False, skip_equal=True,
                                          index=index, sem={}))
        self.assertFalse(paused, 'a skipped record must not pay the interval')

        paused.clear()
        # A resume difference is a real mutation: the count and the bookmark are
        # two facts, so a record that holds a bookmark the library does not has to
        # be written even when its count is already there.
        unwatched = {sync_mod._ws_id('show/ep.strm', False):
                     {'id': 3, 'file': 'show/ep.strm', 'watched': 0,
                      'position': 0.0, 'total': 3600.0}}
        with mock.patch.object(sync_mod, '_execute_mutation', return_value=True), \
                mock.patch.object(sync_mod, 'wait', side_effect=lambda value: paused.append(value)), \
                mock.patch.object(sync_mod.time, 'monotonic',
                                  side_effect=[100.0, 100.04]):
            self.assertTrue(obj._set_info([_rec('show/ep.strm', watched=0,
                                                position=500.0, total=3600.0)],
                                          is_movie=False, skip_equal=True,
                                          index=unwatched, sem={}))
        # jsival = 5 -> 0.05 s; the mutation itself took 0.04, so only the
        # remainder is paid. On a weak box a mutation longer than the interval
        # pays nothing.
        self.assertEqual(len(paused), 1)
        self.assertAlmostEqual(paused[0], 0.01, places=3)
        self.assertLessEqual(paused[0], sync_mod.addon.JSIVAL)


class PutRecordCase(helpers.AddonTestCase):
    def test_a_stamp_updates_the_record_it_belongs_to(self):
        obj = _make_sync()
        os.makedirs(os.path.dirname(obj.inf_f_path), exist_ok=True)
        obj.put_changes_record('show/a.strm', 0, 0.0, 100.0, False)
        obj.put_changes_record('a.strm', 1, 0.0, 100.0, False)
        _info, _mov, tvs = obj._get_unpacked(obj.inf_f_path)
        recs = obj._unpack(tvs)
        self.assertEqual(len(recs), 2, 'the suffix test merged two different records')
        self.assertEqual(sorted(r['file'] for r in recs),
                         ['a.strm', 'show/a.strm'])

    def test_a_stamp_keeps_the_id_of_the_record_it_found(self):
        obj = _make_sync()
        os.makedirs(os.path.dirname(obj.inf_f_path), exist_ok=True)
        obj.put_changes_record('show/e.strm', 0, 0.0, 3600.0, False)
        # the same episode with the case and the separator of another box
        obj.put_changes_record('Show\\E.strm', 1, 600.0, 3600.0, False)
        _info, _mov, tvs = obj._get_unpacked(obj.inf_f_path)
        recs = obj._unpack(tvs)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]['watched'], 1)
        # A resume in the middle of a watched item is a re-watch in progress and
        # stays; only a resume Kodi would not keep (under 180 s or in the last
        # 8%) is dropped.  600 s of 3600 is a real place to continue from.
        self.assertEqual(recs[0]['position'], 600.0)


class SnapshotMergeCase(helpers.AddonTestCase):
    """create_watched_info must not rebuild the file from this box's library."""

    def _read(self, obj):
        _info, mov, tvs = obj._get_unpacked(obj.inf_f_path)
        return ([dict(r, is_movie=True) for r in obj._unpack(mov)]
                + [dict(r, is_movie=False) for r in obj._unpack(tvs)])

    def test_a_real_watch_survives_the_snapshot(self):
        obj = _make_sync()
        os.makedirs(os.path.dirname(obj.inf_f_path), exist_ok=True)
        obj.put_changes_record('show/e.strm', 1, 0.0, 100.0, False)
        stamped = self._read(obj)[0]
        self.assertGreater(stamped['ts'], 0.0)

        # The scan of the library on this box says the episode is unwatched.
        obj._getmovies = mock.Mock(return_value=[])
        obj._gettvshows = mock.Mock(return_value=[
            {'id': 4, 'file': 'show/e.strm', 'watched': 0,
             'position': 0.0, 'total': 100.0}])
        obj.create_watched_info()
        recs = self._read(obj)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]['watched'], 1, 'the snapshot erased a real watch')
        self.assertGreater(recs[0]['ts'], 0.0)

    def test_a_record_of_the_other_box_survives_the_snapshot(self):
        obj = _make_sync()
        os.makedirs(os.path.dirname(obj.inf_f_path), exist_ok=True)
        obj.put_changes_record('other.show/e.strm', 1, 0.0, 100.0, False)
        obj._getmovies = mock.Mock(return_value=[])
        obj._gettvshows = mock.Mock(return_value=[
            {'id': 4, 'file': 'the.rookie/ep.strm', 'watched': 0,
             'position': 0.0, 'total': 100.0}])
        obj.create_watched_info()
        names = sorted(r['file'] for r in self._read(obj))
        self.assertEqual(names, ['other.show/e.strm', 'the.rookie/ep.strm'])

    def test_a_snapshot_of_an_empty_file_keeps_the_old_behaviour(self):
        obj = _make_sync()
        os.makedirs(os.path.dirname(obj.inf_f_path), exist_ok=True)
        obj._getmovies = mock.Mock(return_value=[
            {'id': 1, 'file': 'a.strm', 'watched': 1, 'position': 0.0, 'total': 100.0}])
        obj._gettvshows = mock.Mock(return_value=[])
        obj.create_watched_info()
        recs = self._read(obj)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]['file'], 'a.strm')
        self.assertTrue(recs[0]['is_movie'])


if __name__ == '__main__':
    import unittest
    unittest.main()
