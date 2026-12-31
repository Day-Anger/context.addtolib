# tests/test_null_resume_keeps_the_info.py
"""A null or missing `resume` degrades the position, not the whole info.

`js()` guards the parse and the presence of the key, but not the value being
null, so `mvd['resume']['position']` subscripts None and the exception leaves
the model through the blanket except of `call_strm`, which falls back to
simplerun and loses EVERY metadata of that run - title, rating, plot, cast.
The same field is guarded in the watch path (`sync.py`), so the model was the
only place that read it without checking.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import json
import os

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmc
from resources.lib.kodi.un import LIB
from resources.lib.constants import TAG_TYP_MOV, TAG_TYP_TVS
import resources.lib.models.call as call


def _show_and_episode():
    show = LIB.tvs('the.rookie')
    return show, os.path.join(show, 'the.rookie.s01e01.strm')


def _register(show_path, eps_path, details):
    xbmc._jsonrpc_responses['VideoLibrary.GetTVShows'] = json.dumps({
        'jsonrpc': '2.0',
        'result': {'tvshows': [{
            'file': show_path, 'genre': ['Drama'], 'year': 2020,
            'studio': ['S'], 'mpaa': 'PG', 'tvshowid': 7,
        }]},
        'id': 1,
    })
    xbmc._jsonrpc_responses['VideoLibrary.GetEpisodes'] = json.dumps({
        'jsonrpc': '2.0',
        'result': {'episodes': [{
            'file': eps_path, 'label': 'the.rookie s01e01', 'rating': 8.1,
            'plot': 'P', 'season': 1, 'episodeid': 9, 'votes': 50,
            'episode': 1, 'showtitle': 'the.rookie', 'writer': ['W'],
            'originaltitle': 'OT', 'director': ['D'],
            'firstaired': '2020-01-01', 'art': {}, 'cast': [],
        }]},
        'id': 1,
    })
    xbmc._jsonrpc_responses['VideoLibrary.GetSeasons'] = json.dumps({
        'jsonrpc': '2.0', 'result': {'seasons': []}, 'id': 1,
    })
    xbmc._jsonrpc_responses['VideoLibrary.GetEpisodeDetails'] = json.dumps(details)
    xbmc._jsonrpc_responses['VideoLibrary.GetMovieDetails'] = json.dumps(details)


class NullResumeCase(helpers.AddonTestCase):
    def test_a_null_resume_degrades_the_position_and_keeps_the_info(self):
        show, eps = _show_and_episode()
        _register(show, eps, {
            'jsonrpc': '2.0',
            'result': {'episodedetails': {'playcount': 0, 'resume': None}},
            'id': 1,
        })
        mi = call.CMedInfo('the.rookie', 'the.rookie.s01e01.strm', str(TAG_TYP_TVS))
        self.assertEqual(mi.title, 'the.rookie s01e01',
                         'the episode info was lost over a null resume')
        self.assertEqual(mi.rating, 8.1)
        self.assertEqual(mi.pos, 0, 'the position did not degrade to 0')

    def test_a_missing_resume_key_degrades_the_position_and_keeps_the_info(self):
        show, eps = _show_and_episode()
        _register(show, eps, {
            'jsonrpc': '2.0',
            'result': {'episodedetails': {'playcount': 2}},
            'id': 1,
        })
        mi = call.CMedInfo('the.rookie', 'the.rookie.s01e01.strm', str(TAG_TYP_TVS))
        self.assertEqual(mi.title, 'the.rookie s01e01')
        self.assertEqual(mi.w, 2)
        self.assertEqual(mi.pos, 0)

    def test_the_movie_branch_degrades_the_same_way(self):
        show, eps = _show_and_episode()
        _register(show, eps, {
            'jsonrpc': '2.0',
            'result': {'moviedetails': {'playcount': 1, 'resume': None}},
            'id': 1,
        })
        mi = call.CMedInfo('Movies', 'movie.strm', str(TAG_TYP_MOV))
        self.assertEqual(mi.pos, 0)

    def test_a_detail_answer_that_is_not_an_object_does_not_crash_the_model(self):
        show, eps = _show_and_episode()
        _register(show, eps, {
            'jsonrpc': '2.0', 'result': {'episodedetails': 'not an object'}, 'id': 1,
        })
        mi = call.CMedInfo('the.rookie', 'the.rookie.s01e01.strm', str(TAG_TYP_TVS))
        self.assertEqual(mi.pos, 0)
        self.assertEqual(mi.title, 'the.rookie s01e01')
