# tests/test_kodi_time_survives_a_broken_datetime.py
"""A library date string must be read even when the interpreter's strptime is dead.

``sys.modules['_strptime']``
is **None** in the addon's interpreter.  Both ``datetime.strptime`` and
``time.strptime`` import that module on every call, so every call raised
``TypeError: 'NoneType' object is not callable``.  ``_kodi_time`` swallowed the
error and answered 0.0, so every row marker and every play stamp came out 0.0
and the watch sync had nothing to compare: a removed tick came back, a new one
did not travel.

The fix is not a try/except around a foreign module - the shape Kodi sends is
fixed width, so it is parsed by hand.  These tests hold that in place: the
values stay correct with the module poisoned, and garbage still reads as 0.0.

``tools.parse_cloud_mtime`` still goes through ``datetime`` and is degraded on
such a box (0.0, which downstream reads as "modified" - the safe direction);
``IsoAgeCase`` pins that documented behaviour.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import sys
import time
from datetime import datetime as real_datetime, timedelta, timezone
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.sync as sync_mod


def _epoch(text: str) -> float:
    """The expected stamp, computed without strptime (it may be dead here)."""
    return time.mktime((
        int(text[0:4]), int(text[5:7]), int(text[8:10]),
        int(text[11:13]), int(text[14:16]), int(text[17:19]),
        0, 0, -1,
    ))


def _poisoned_strptime():
    """Exactly the live state of the box: the module entry is None."""
    return mock.patch.dict(sys.modules, {'_strptime': None})


class KodiTimeCase(helpers.AddonTestCase):
    def test_parses_a_kodi_date_string_as_local_time(self):
        value = '2026-11-10 17:13:05'
        self.assertEqual(sync_mod._kodi_time(value), _epoch(value))

    def test_the_value_does_not_drift_with_the_clock_or_the_zone(self):
        # same string, same answer: it must not depend on when it is asked
        value = '2026-09-26 19:51:48'
        first = sync_mod._kodi_time(value)
        self.assertEqual(first, sync_mod._kodi_time(value))
        self.assertEqual(first, _epoch(value))

    def test_empty_and_malformed_are_zero(self):
        for value in (None, '', '   ', 'not-a-date', 12345, b'2026',
                      '2026-11-10', '2026-11-10 17:13',
                      '2026-11-10T17:13:05', '2026/11/10 17:13:05',
                      '2026-13-45 99:99:99'):
            self.assertEqual(sync_mod._kodi_time(value), 0.0, value)

    def test_reads_the_date_with_the_strptime_module_poisoned(self):
        # the live fault: every strptime call raised TypeError and the marker
        # was 0.0 - a 0.0 marker is "no evidence", so changes could not travel
        value = '2026-11-10 17:13:05'
        with _poisoned_strptime():
            self.assertEqual(sync_mod._kodi_time(value), _epoch(value))

    def test_the_row_marker_is_not_zero_with_a_poisoned_interpreter(self):
        details = {'dateadded': '2026-09-26 19:51:48',
                   'lastplayed': '2026-11-26 18:51:57'}
        with _poisoned_strptime():
            self.assertEqual(sync_mod._row_added(details),
                             _epoch('2026-09-26 19:51:48'))
            self.assertEqual(sync_mod._play_stamp(details),
                             _epoch('2026-11-26 18:51:57'))

    def test_a_row_stamped_only_at_add_time_has_no_play_stamp(self):
        # Kodi writes lastplayed = dateadded for a row that was only added
        details = {'dateadded': '2026-09-26 19:51:48',
                   'lastplayed': '2026-09-26 19:51:48'}
        with _poisoned_strptime():
            self.assertEqual(sync_mod._row_added(details),
                             _epoch('2026-09-26 19:51:48'))
            self.assertEqual(sync_mod._play_stamp(details), 0.0)

    def test_unreadable_dates_are_still_zero_with_a_poisoned_interpreter(self):
        with _poisoned_strptime():
            self.assertEqual(sync_mod._kodi_time(None), 0.0)
            self.assertEqual(sync_mod._kodi_time('garbage'), 0.0)
            self.assertEqual(sync_mod._row_added({}), 0.0)
            self.assertEqual(sync_mod._play_stamp({}), 0.0)


class IsoAgeCase(helpers.AddonTestCase):
    def test_survives_a_broken_datetime_class(self):
        # a past stamp, so the None here can only come from the broken parser.
        # The stamp is parsed by tools.parse_cloud_mtime (Dropbox answers
        # server_modified, Drive answers modifiedTime with millis), so that is
        # the class the guard has to cover.
        from resources.lib.utils import tools as tools_mod
        stamp = (real_datetime.now(timezone.utc) - timedelta(hours=2)
                 ).strftime('%Y-%m-%dT%H:%M:%SZ')
        broken = mock.Mock(spec=[])
        broken.strptime = None
        with mock.patch.object(tools_mod, '_datetime_cls', broken):
            self.assertIsNone(sync_mod._iso_age_seconds(
                {'server_modified': stamp}))
        with mock.patch.object(tools_mod, '_datetime_cls', broken):
            self.assertIsNone(sync_mod._iso_age_seconds(
                {'modifiedTime': stamp}))

    def test_does_not_resolve_the_class_at_call_time(self):
        # a stamp in the past: a future one reads as a clock skew and gives None
        from resources.lib.utils import tools as tools_mod
        stamp = (real_datetime.now(timezone.utc) - timedelta(hours=2)
                 ).strftime('%Y-%m-%dT%H:%M:%SZ')
        with mock.patch.dict(sys.modules, {'datetime': None}):
            self.assertGreater(tools_mod.parse_cloud_mtime(stamp), 0.0)
            self.assertGreater(sync_mod._iso_age_seconds(
                {'server_modified': stamp}), 0.0)

    def test_a_real_stamp_is_still_measured(self):
        stamp = (real_datetime.now(timezone.utc) - timedelta(hours=2)
                 ).strftime('%Y-%m-%dT%H:%M:%SZ')
        self.assertAlmostEqual(sync_mod._iso_age_seconds({'server_modified': stamp}),
                               7200.0, delta=30)


if __name__ == '__main__':
    import unittest
    unittest.main()
