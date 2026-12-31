# tests/test_sync_watch_records.py
"""Watch records must survive real Kodi data.

playCount is the number of times the item was finished, not a state enum: the
real library has 2466 rows with no count, 1066 with 1, 21 with 2, 1 with 3, 1
with 4.  The strict WATCH_RECORDS validator accepted only 0..4, so a box with a
count past that raised and took the whole sync action down - the legacy branch
next to it has always skipped bad records instead.  A bookmark is a separate
fact: 89 files hold one with no count, 11 hold both.
"""
from __future__ import annotations

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.sync as sync
from resources.lib import persistence


def _obj():
    obj = sync.DbxSync.__new__(sync.DbxSync)
    for name in ("separator_ws1", "separator_ws2", "separator_ws3"):
        if not hasattr(obj, name):
            setattr(obj, name, getattr(sync, name, ""))
    return obj


def _doc(rows: list) -> str:
    return persistence.encode_document('WATCH_RECORDS', 1, {'rows': rows})


class WatchRecordsCase(helpers.AddonTestCase):
    def test_play_counts_are_accepted_as_counts(self):
        # playCount is the number of times the item was played, not a state enum.
        # A count grows past the highest value this box has seen, so a record with
        # 7 is legitimate data and must not be thrown away - the old range 0..4
        # was built on a wrong reading of the field.
        rows = [
            {'id': 1, 'file': 'a/a.s01e01.strm', 'watched': 0,
             'position': 0.0, 'total': 0.0, 'ts': 0.0},
            {'id': 2, 'file': 'a/a.s01e02.strm', 'watched': 1,
             'position': 0.0, 'total': 0.0, 'ts': 0.0},
            {'id': 3, 'file': 'a/a.s01e03.strm', 'watched': 2,
             'position': 12.5, 'total': 1440.0, 'ts': 1.0},
            {'id': 4, 'file': 'a/a.s01e04.strm', 'watched': 3,
             'position': 0.0, 'total': 0.0, 'ts': 0.0},
            {'id': 5, 'file': 'a/a.s01e05.strm', 'watched': 4,
             'position': 0.0, 'total': 0.0, 'ts': 0.0},
            {'id': 6, 'file': 'a/a.s01e06.strm', 'watched': 7,
             'position': 0.0, 'total': 0.0, 'ts': 0.0},
        ]
        recs = _obj()._unpack(_doc(rows))
        self.assertEqual(
            [r['watched'] for r in recs], [0, 1, 2, 3, 4, 7],
            'a count outside the old 0..4 range was thrown away',
        )
        self.assertEqual(recs[2]['position'], 12.5)

    def test_a_negative_count_is_not_data(self):
        rows = [{'id': 1, 'file': 'a/a.s01e01.strm', 'watched': -1,
                 'position': 0.0, 'total': 0.0, 'ts': 0.0}]
        recs = _obj()._unpack(_doc(rows))
        self.assertEqual(recs, [])

    def test_one_broken_row_does_not_discard_the_rest(self):
        rows = [
            {'id': 1, 'file': 'a/a.s01e01.strm', 'watched': 1,
             'position': 0.0, 'total': 0.0, 'ts': 0.0},
            {'id': 2, 'file': 'a/a.s01e02.strm', 'watched': 2,
             'position': -5.0, 'total': 0.0, 'ts': 0.0},   # negative
            ['not', 'a', 'dict'],                            # wrong shape
            {'id': 4, 'file': '', 'watched': 1,               # empty file
             'position': 0.0, 'total': 0.0, 'ts': 0.0},
            {'id': 5, 'file': 'a/a.s01e05.strm', 'watched': 1,
             'position': 0.0, 'total': 0.0, 'ts': 0.0},
        ]
        recs = _obj()._unpack(_doc(rows))
        self.assertEqual(
            [r['id'] for r in recs], [1, 5],
            'a bad record must be skipped, never fatal - the legacy branch '
            'in the same function has always behaved this way',
        )

    def test_structurally_wrong_document_does_not_raise(self):
        # every row unusable: the caller must see an empty set, not a crash
        recs = _obj()._unpack(_doc([['a'], ['b']]))
        self.assertEqual(recs, [])

    def test_non_finite_numbers_never_reach_the_row_validator(self):
        # a hand-built document with NaN is rejected by the decoder itself;
        # the per-row isfinite() checks are only a second layer behind it
        raw = (
            'ATL-JSON\t1\tWATCH_RECORDS\t1\n'
            '{"rows":[{"id":1,"file":"a/a.s01e01.strm","watched":1,'
            '"position":NaN,"total":0.0,"ts":0.0}]}\n'
        )
        with self.assertRaises(persistence.PersistenceFormatError):
            persistence.decode_document(raw, 'WATCH_RECORDS', frozenset((1,)))

    def test_watched_is_not_coerced(self):
        # a bool is not a watched state, and a negative count is nonsense
        rows = [
            {'id': 1, 'file': 'a/a.s01e01.strm', 'watched': True,
             'position': 0.0, 'total': 0.0, 'ts': 0.0},
            {'id': 2, 'file': 'a/a.s01e02.strm', 'watched': -1,
             'position': 0.0, 'total': 0.0, 'ts': 0.0},
        ]
        self.assertEqual(_obj()._unpack(_doc(rows)), [])
