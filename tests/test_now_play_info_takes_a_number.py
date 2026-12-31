# tests/test_now_play_info_takes_a_number.py
"""The now-playing info line must survive a rating that is not a number.

a playback run dies with ``TypeError: must be real number, not str``
at call.py:627.
The template takes ``%.1f`` for the rating, and ``CMedInfo`` leaves the rating
empty when the played file is not a library row - the format raised and the run
died before playback control began.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import json
import os
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmc
import xbmcaddon
from resources.lib.constants import (
    TAG_DLG_NPDIRL, TAG_DLG_NPINFO, TAG_DLG_NPINFPBT, TAG_DLG_NPINFRAT,
    TAG_DLG_NPINFSRC, TAG_TYP_MOV,
)
from resources.lib.kodi.un import LIB
from resources.lib.models import call
from resources.lib.utils import tools

# the string as it stands in resources/language/.../strings.po (#30122)
TEMPLATE = ('%s (%s)**[COLOR ##COLOR##]%s[/COLOR] %.1f**'
            '[COLOR ##COLOR##]%s[/COLOR] %s**[COLOR ##COLOR##]%s[/COLOR] %s')


class NowPlayInfoCase(helpers.AddonTestCase):
    def _play(self, rating=None):
        xbmcaddon._set_localized({
            TAG_DLG_NPINFO: TEMPLATE,
            TAG_DLG_NPINFRAT: 'Rating:',
            TAG_DLG_NPINFSRC: 'Source:',
            TAG_DLG_NPINFPBT: 'Playback type:',
            TAG_DLG_NPDIRL: 'direct link',
        })
        os.makedirs(LIB.mov, exist_ok=True)
        with open(os.path.join(LIB.mov, 'Movie.strm'), 'w',
                  encoding='utf-8') as stream:
            stream.write('plugin://test')

        if rating is not None:
            xbmc._jsonrpc_responses['VideoLibrary.GetMovies'] = json.dumps({
                'jsonrpc': '2.0',
                'result': {'movies': [{
                    'file': os.path.join(LIB.mov, 'Movie.strm'),
                    'thumbnail': 'img', 'title': 'Movie', 'year': 2020,
                    'rating': rating, 'genre': ['Drama'], 'plot': 'P',
                    'country': ['US'], 'director': ['D'], 'originaltitle': 'OT',
                    'writer': ['W'], 'studio': ['S'], 'mpaa': 'PG', 'votes': 100,
                    'cast': [{'name': 'A', 'role': 'R'}],
                    'art': {'poster': 'poster.jpg'}, 'movieid': 5,
                }]}, 'id': 1,
            })

        seen = []

        def fake_now_play(text, *_a, **_k):
            seen.append(text)

        with mock.patch.object(call, 'wait'), \
             mock.patch.object(type(call.addon), 'PBMETHOD',
                               new_callable=mock.PropertyMock,
                               return_value='Classic only'), \
             mock.patch.object(call.CPlayer, 'wait_openlink', return_value=True), \
             mock.patch.object(call.CPlayer, 'wait_buffering'), \
             mock.patch.object(call.CPlayer, 'isPlaying',
                               side_effect=[True, False]), \
             mock.patch.object(call.CPlayer, 'getPlayingFile',
                               return_value='plugin://test'), \
             mock.patch.object(call, 'now_play', fake_now_play):
            try:
                call.call_strm(str(TAG_TYP_MOV), 'plugin://test', 'Movie.strm')
            except TypeError as err:
                self.fail(f'the info line raised: {err}')

        self.assertTrue(seen, 'the info line was never built')
        return seen[0]

    def test_a_file_not_in_the_library_still_builds_the_info_line(self):
        # nothing registered for GetMovies -> the row is not matched -> the
        # rating is the empty string the model defaults to
        self.assertIn(' 0.0', self._play())

    def test_a_real_rating_is_still_shown(self):
        self.assertIn(' 7.5', self._play(7.5))

    def test_a_rating_carried_as_a_string_is_shown_as_a_number(self):
        self.assertIn(' 7.5', self._play('7.5'))


class FloatDegradationCase(helpers.AddonTestCase):
    def test_non_numeric_degrades_to_zero(self):
        for value in (None, '', '   ', 'unknown'):
            self.assertEqual(tools.flte(value), 0.0)

    def test_numbers_and_numeric_strings_pass_through(self):
        self.assertEqual(tools.flte(7.5), 7.5)
        self.assertEqual(tools.flte('7.5'), 7.5)
        self.assertEqual(tools.flte(7), 7.0)


if __name__ == '__main__':
    import unittest
    unittest.main()
