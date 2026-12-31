# tests/test_a_watched_episode_has_no_resume.py
"""A resume at the end of a watched episode is not a resume.

the.pitt s01e02 was watched on
one box and, on the other, came back with a bookmark at 2921 of 3012 seconds -
97%, the leftover of a finished item.  Kodi draws the progress bar for any item
that has a bookmark, so a watched episode looked "not finished"; then s01e03 got
the same treatment.  Kodi itself marks an item watched at 90% of its runtime and
clears the bookmark when it does.

The rule: a resume at or beyond that point is not state - it is cleared on a
watched row and never written onto one.  A resume in the middle of an item is a
re-watch in progress: that point stays and travels, as the user asked.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.sync as sync
from resources.lib.services.sync import _states_equal, _watch_state


class WatchedHasNoResumeCase(helpers.AddonTestCase):

    def test_a_finished_watched_record_state_has_no_resume(self):
        with_resume = _watch_state({'watched': 1, 'position': 2921.0, 'total': 3012.0})
        without = _watch_state({'watched': 1, 'position': 0.0, 'total': 0.0})
        self.assertEqual(with_resume, (1, 0.0, 0.0))
        self.assertEqual(with_resume, without)
        self.assertTrue(_states_equal(with_resume, without))

    def test_a_re_watch_in_progress_keeps_its_resume(self):
        # Stopped in the middle of a watched item: that is a place to continue
        # from, and it stays on the row.
        rec = _watch_state({'watched': 1, 'position': 300.0, 'total': 3012.0})
        self.assertEqual(rec, (1, 300.0, 3012.0))

    def test_an_unwatched_record_keeps_its_resume(self):
        a = _watch_state({'watched': 0, 'position': 430.062, 'total': 2921.557})
        b = _watch_state({'watched': 0, 'position': 0.0, 'total': 0.0})
        self.assertNotEqual(a, b)

    def test_a_watched_row_has_no_resume_key_of_its_own(self):
        # The raw resume is read here so a leftover bookmark can be cleared.
        rec = {'watched': 1, 'position': 2921.0, 'total': 3012.0}
        self.assertEqual(sync.DbxSync._resume_key(rec), (2921.0, 3012.0))
        self.assertEqual(sync.DbxSync._resume_key({'watched': 1}), (0.0, 0.0))

    def test_the_document_stores_no_resume_for_a_watched_record(self):
        obj = object.__new__(sync.DbxSync)
        text = obj._watch_document('1.0', [], [{
            'file': 'the.pitt/the.pitt.s01e02.strm', 'watched': 1,
            'position': 2921.0, 'total': 3012.0,
        }])
        self.assertNotIn('2921', text)
        self.assertIn('"position":0.0', text)


class NotUnWatchedCase(helpers.AddonTestCase):
    """The document must not take the checkmark off a row that has it."""

    def _differs(self, library, record):
        obj = object.__new__(sync.DbxSync)
        items = [dict(library, file='the.pitt\\the.pitt.s01e02.strm')]
        index = obj._identity_index(items)
        return obj._differs_from_library(dict(record, file='the.pitt/the.pitt.s01e02.strm'),
                                         index, {})

    def test_a_watched_row_is_not_un_watched_by_the_document(self):
        self.assertFalse(self._differs(
            {'id': 1, 'watched': 1, 'position': 0.0, 'total': 0.0},
            {'watched': 0, 'position': 2921.0, 'total': 3012.0}))

    def test_a_watched_row_and_a_watched_record_need_no_write(self):
        self.assertFalse(self._differs(
            {'id': 1, 'watched': 1, 'position': 0.0, 'total': 0.0},
            {'watched': 1, 'position': 2921.0, 'total': 3012.0}))

    def test_a_bookmark_left_on_a_watched_row_is_cleared_once(self):
        # Left behind by an older build or by a re-watch: a watched row must not
        # carry a resume, so it is cleared even though the state compares equal.
        self.assertTrue(self._differs(
            {'id': 1, 'watched': 1, 'position': 2921.0, 'total': 3012.0},
            {'watched': 1, 'position': 0.0, 'total': 0.0}))

    def test_an_unwatched_row_is_still_marked_watched(self):
        self.assertTrue(self._differs(
            {'id': 1, 'watched': 0, 'position': 0.0, 'total': 0.0},
            {'watched': 1, 'position': 0.0, 'total': 0.0}))

    def test_a_real_resume_still_travels(self):
        self.assertTrue(self._differs(
            {'id': 1, 'watched': 0, 'position': 0.0, 'total': 0.0},
            {'watched': 0, 'position': 430.062, 'total': 2921.557}))

    def test_a_re_watch_point_travels_too(self):
        # A watched row stopped in the middle: the point is real and is written.
        self.assertTrue(self._differs(
            {'id': 1, 'watched': 1, 'position': 0.0, 'total': 0.0},
            {'watched': 1, 'position': 1200.0, 'total': 3012.0}))
