# tests/test_parse_cloud_mtime.py
"""A cloud timestamp must never take the sync action down.

the background sync aborted five times with
``TypeError: 'NoneType' object is not callable`` raised from
``parse_cloud_mtime`` - something in the interpreter left
``datetime.datetime.strptime`` unusable.  The addon's own files were
byte-identical to the repository, so the parser has to survive whatever the
host does to the datetime module.
"""
from __future__ import annotations

from datetime import datetime as real_datetime
from datetime import timezone as real_timezone
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib.utils import tools


class ParseCloudMtimeCase(helpers.AddonTestCase):
    def test_parses_a_dropbox_timestamp(self):
        expected = real_datetime(
            2023, 5, 22, 19, 13, 31, tzinfo=real_timezone.utc
        ).timestamp()
        self.assertAlmostEqual(
            tools.parse_cloud_mtime('2023-05-22T19:13:31Z'), expected, places=0,
        )

    def test_parses_millis_and_lowercase_z(self):
        for value in ('2023-05-22T19:13:31.123Z',
                      '2023-05-22T19:13:31z',
                      '2023-05-22T19:13:31'):
            self.assertGreater(tools.parse_cloud_mtime(value), 0.0)

    def test_unparseable_is_zero_not_an_error(self):
        for value in (None, '', '   ', 'not-a-date', 12345, b'2023'):
            self.assertEqual(tools.parse_cloud_mtime(value), 0.0)

    def test_survives_a_broken_datetime_class(self):
        # exactly what the box did: strptime turned into a non-callable
        broken = mock.Mock(spec=[])
        broken.strptime = None
        with mock.patch.object(tools, '_datetime_cls', broken):
            self.assertEqual(tools.parse_cloud_mtime('2023-05-22T19:13:31Z'), 0.0)

    def test_does_not_resolve_the_class_at_call_time(self):
        # the class is bound at import, so a mutated datetime module cannot
        # change our behaviour between calls
        with mock.patch.object(tools, 'datetime', None):
            self.assertGreater(tools.parse_cloud_mtime('2023-05-22T19:13:31Z'), 0.0)
