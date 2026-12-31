# tests/test_resume_precision_is_milliseconds.py
"""A resume point is the same fact on every box, whatever double carries it.

the watch sync wrote the same two
resumes to the library on every run - 1765 (nevsky s08e01) and 2674 (avatar
s02e01) - two commits per run, each announcing VideoLibrary.OnUpdate.  The
document held 2921.5570000000002 for 1765 and the library held 2921.557: the
same 48:41.557 written by two boxes as two adjacent doubles.  Compared exactly
they never met, so the row was committed forever.

The document and every comparison now hold a resume at RESUME_PRECISION.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.sync as sync
from resources.lib.services.sync import _resume_round, _resumes_equal
from resources.lib.services.sync import _resume_text, _states_equal, _watch_state


class ResumePrecisionCase(helpers.AddonTestCase):

    def test_two_spellings_of_one_duration_are_one_state(self):
        library = {'watched': 0, 'position': 430.062, 'total': 2921.557}
        document = {'watched': 0, 'position': 430.062,
                    'total': 2921.5570000000002}
        self.assertEqual(_watch_state(library), _watch_state(document))

    def test_a_real_difference_is_still_a_difference(self):
        # a second of runtime, not a sub-millisecond rounding
        a = {'watched': 0, 'position': 430.062, 'total': 2921.557}
        b = {'watched': 0, 'position': 430.062, 'total': 2922.557}
        self.assertNotEqual(_watch_state(a), _watch_state(b))

    def test_the_play_count_is_still_the_count(self):
        a = {'watched': 1, 'position': 0.0, 'total': 2921.557}
        b = {'watched': 2, 'position': 0.0, 'total': 2921.557}
        self.assertNotEqual(_watch_state(a), _watch_state(b))

    def test_the_resume_key_ignores_sub_millisecond_noise(self):
        library = {'position': 372.716249, 'total': 1876.942}
        document = {'position': 372.716, 'total': 1876.942}
        self.assertEqual(sync.DbxSync._resume_key(library),
                         sync.DbxSync._resume_key(document))

    def test_the_document_stores_the_shared_precision(self):
        obj = object.__new__(sync.DbxSync)
        text = obj._watch_document('1.0', [], [{
            'file': 'show/ep.s01e01.strm', 'watched': 0,
            'position': 430.062, 'total': 2921.5570000000002,
        }])
        self.assertNotIn('2921.5570000000002', text)
        self.assertIn('2921.557', text)

    def test_an_unreadable_resume_is_zero_not_a_crash(self):
        self.assertEqual(_resume_round(None), 0.0)
        self.assertEqual(_resume_round(''), 0.0)
        self.assertEqual(_resume_round('nonsense'), 0.0)


class LibraryPrecisionCase(helpers.AddonTestCase):
    """What the library answers, not what the player wrote.

    The JSON-RPC schema declares `resume.position`/`resume.total` as integers,
    so a box that reads its own library back gets whole seconds while the
    document holds 430.062.  On r208 those two rows were still written every ten
    minutes (episodes 1765 and 2674), while every whole-second resume in the
    same library settled.
    """

    def test_a_fraction_and_its_whole_second_are_the_same_point(self):
        document = _watch_state({'watched': 0, 'position': 430.062,
                                 'total': 2921.557})
        library = _watch_state({'watched': 0, 'position': 430, 'total': 2921})
        self.assertTrue(_states_equal(document, library))

    def test_a_whole_second_of_progress_is_a_different_point(self):
        a = _watch_state({'watched': 0, 'position': 430, 'total': 2921})
        b = _watch_state({'watched': 0, 'position': 431, 'total': 2922})
        self.assertFalse(_states_equal(a, b))

    def test_the_count_still_decides_on_its_own(self):
        a = _watch_state({'watched': 1, 'position': 430, 'total': 2921})
        b = _watch_state({'watched': 0, 'position': 430, 'total': 2921})
        self.assertFalse(_states_equal(a, b))

    def test_the_write_decision_uses_the_same_tolerance(self):
        hit = {'position': 2921.04, 'total': 3012.32}
        rec = {'position': 2921.0, 'total': 3012.0}
        self.assertTrue(_resumes_equal(sync.DbxSync._resume_key(hit),
                                       sync.DbxSync._resume_key(rec)))
        self.assertFalse(_resumes_equal(sync.DbxSync._resume_key({'position': 3000.0}),
                                        sync.DbxSync._resume_key({'position': 2990.0})))

    def test_the_library_command_keeps_whole_seconds_whole(self):
        self.assertEqual(_resume_text(430), '430')
        self.assertEqual(_resume_text(42.0), '42.0')
        self.assertEqual(_resume_text(430.062), '430.062')
