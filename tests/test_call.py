# tests/test_call.py
"""Unit tests for resources/lib/models/call.py (playback logic)."""

from __future__ import annotations

import json
import os
import sys
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmc
import xbmcgui
import xbmcplugin

from resources.lib.constants import (
    TAG_CND_NOACTION,
    TAG_CND_PLAY,
    TAG_PAR_ACTION,
    TAG_TYP_MOV,
    TAG_TYP_TVS,
)
from resources.lib.kodi.un import LIB
from resources.lib.models import call


class TestURLHelpers(helpers.AddonTestCase):
    def test_get_url_prefix(self):
        self.assertEqual(
            call.get_url_prefix("plugin://video.filmix/play/1"),
            "plugin://video.filmix/",
        )
        self.assertEqual(call.get_url_prefix("http://x/y"), "")

    def test_prefix_to_name(self):
        self.assertEqual(call.prefix_to_name("plugin://plugin.video.filmix/"), "Filmix")


class TestGetParams(helpers.AddonTestCase):
    def test_get_params(self):
        with mock.patch.object(
            sys, "argv", ["test.py", "0", "?action=#play&#url=#plugin://x"]
        ):
            self.assertEqual(call.get_params(), {"action": "play", "url": "plugin://x"})

    def test_get_params_addon_strm_format(self):
        # The addon's own .strm links use `?#strmtype=#...`; the `?#` prefix
        # is stripped by replace() and the leading "?" by lstrip().
        with mock.patch.object(sys, "argv", [
            "test.py", "0",
            "?#strmtype=#10003&#strmfile=#show\\show.s01e01.strm&#strmurl=#plugin://x",
        ]):
            self.assertEqual(
                call.get_params(),
                {"strmtype": "10003", "strmfile": "show\\show.s01e01.strm", "strmurl": "plugin://x"},
            )

    def test_get_params_trailing_slash_kept(self):
        # The old dead branch tried to trim a trailing "/" but its result was
        # never used; the slash is preserved.
        with mock.patch.object(
            sys, "argv", ["test.py", "0", "?strmtype=#10003&#strmurl=#plugin://x/"]
        ):
            self.assertEqual(
                call.get_params(),
                {"strmtype": "10003", "strmurl": "plugin://x/"},
            )

    def test_parse_args_action(self):
        with mock.patch.object(sys, "argv", ["test.py", TAG_PAR_ACTION + "30009"]):
            self.assertEqual(call.parse_args(), [30009])

    def test_parse_args_noaction(self):
        with mock.patch.object(sys, "argv", ["test.py", "0", ""]):
            self.assertEqual(call.parse_args(), [TAG_CND_NOACTION])

    def test_parse_args_play_calls_call_strm(self):
        # The addon's .strm format reaches call_strm with clean kwargs.
        with mock.patch.object(sys, "argv", [
            "test.py", "0",
            "?#strmtype=#10003&#strmfile=#show\\show.s01e01.strm&#strmurl=#plugin://x",
        ]):
            with mock.patch.object(call, "call_strm") as m:
                self.assertEqual(call.parse_args(), [TAG_CND_PLAY])
        m.assert_called_once_with(
            strmtype="10003", strmfile="show\\show.s01e01.strm", strmurl="plugin://x"
        )


class TestSimplerun(helpers.AddonTestCase):
    def test_simplerun(self):
        call.simplerun("plugin://x")
        self.assertEqual(len(xbmcplugin.resolved_calls), 1)
        handle, succeeded, li = xbmcplugin.resolved_calls[0]
        self.assertTrue(succeeded)
        self.assertEqual(li.getPath(), "plugin://x")
        self.assertEqual(li._properties.get("IsPlayable"), "true")


class TestSetVideoInfo(helpers.AddonTestCase):
    def test_set_video_info(self):
        li = xbmcgui.ListItem()
        call.set_video_info(
            li,
            {
                "Title": "T",
                "Genre": ["G1"],
                "Year": "2020",
                "Rating": "7.5",
                "Plot": "P",
                "Country": "C",
                "tvshowtitle": "Show",
                "director": ["D"],
                "votes": "100",
                "mpaa": "PG",
                "studio": ["S"],
                "writer": ["W"],
                "season": "1",
                "episode": "2",
                "originaltitle": "OT",
                "premiered": "2020-01-01",
                "aired": "2020-01-02",
                "date": "2020-01-03",
                "cast": ["A", "B"],
            },
        )
        tag = li.getVideoInfoTag()
        self.assertEqual(tag._values["title"], "T")
        self.assertEqual(tag._values["genre"], ["G1"])
        self.assertEqual(tag._values["year"], 2020)
        self.assertEqual(tag._values["rating"], 7.5)
        self.assertEqual(tag._values["votes"], 100)
        self.assertEqual(tag._values["season"], 1)
        self.assertEqual(tag._values["episode"], 2)
        self.assertEqual(tag._values["cast"], [("A", ""), ("B", "")])


class TestPlayersTable(helpers.AddonTestCase):
    def test_roundtrip(self):
        url = "plugin://video.filmix/play/1"
        prefix = "plugin://video.filmix/"
        pt = call.PlayersTable(url)
        self.assertEqual(pt.get_p_type(), -1)  # empty table
        pt.set_p_type(prefix, 2)
        pt2 = call.PlayersTable(url)
        self.assertEqual(pt2.get_p_type(), 2)
        pt2.set_p_type(prefix, 3)  # update existing
        pt3 = call.PlayersTable(url)
        self.assertEqual(pt3.get_p_type(), 3)
        pt3.remove_p_type(prefix)
        pt4 = call.PlayersTable(url)
        self.assertEqual(pt4.get_p_type(), -1)

    def test_getall(self):
        pt = call.PlayersTable()
        self.assertEqual(pt.getall(), ("", ""))
        pt.set_p_type("plugin://a/", 1)
        pt.set_p_type("plugin://b/", 2)
        plugs, nums = pt.getall()
        self.assertEqual(plugs, ["plugin://a/", "plugin://b/"])
        self.assertEqual(nums, ["1", "2"])


class TestCMedInfo(helpers.AddonTestCase):
    def _register_movie(self):
        mov_path = os.path.join(LIB.mov, "Movie.strm")
        xbmc._jsonrpc_responses["VideoLibrary.GetMovies"] = json.dumps(
            {
                "jsonrpc": "2.0",
                "result": {
                    "movies": [
                        {
                            "file": mov_path,
                            "thumbnail": "img",
                            "title": "Movie",
                            "year": 2020,
                            "rating": 7.5,
                            "genre": ["Drama"],
                            "plot": "P",
                            "country": ["US"],
                            "director": ["D"],
                            "originaltitle": "OT",
                            "writer": ["W"],
                            "studio": ["S"],
                            "mpaa": "PG",
                            "votes": 100,
                            "cast": [{"name": "A", "role": "R"}],
                            "art": {"poster": "poster.jpg"},
                            "movieid": 5,
                        }
                    ]
                },
                "id": 1,
            }
        )
        xbmc._jsonrpc_responses["VideoLibrary.GetMovieDetails"] = json.dumps(
            {
                "jsonrpc": "2.0",
                "result": {
                    "moviedetails": {
                        "playcount": 1,
                        "resume": {"position": 10.0, "total": 100.0},
                    }
                },
                "id": 1,
            }
        )

    def test_getmov(self):
        self._register_movie()
        mi = call.CMedInfo("Movie", "Movie.strm", TAG_TYP_MOV)
        self.assertEqual(mi.title, "Movie")
        self.assertEqual(mi.year, 2020)
        self.assertEqual(mi.fid, 5)
        self.assertEqual(mi.w, 1)
        self.assertEqual(mi.pos, 10.0)
        self.assertEqual(mi.cast, ["A"])
        self.assertEqual(mi.castandrole, [("A", "R")])
        self.assertEqual(mi.art, {"poster": "poster.jpg"})

    def test_getmov_unscanned_library_no_crash(self):
        # Regression: playing a just-added .strm before
        # VideoLibrary.Scan completes -> js() returns None -> subscripting it
        # raises TypeError into the blanket except (silent simplerun
        # fallback, losing resume/watched/metadata); it degrades to defaults.
        mi = call.CMedInfo("Movie", "Movie.strm", TAG_TYP_MOV)  # no responses registered
        self.assertEqual(mi.title, "")
        self.assertEqual(mi.fid, 0)
        self.assertEqual(mi.w, 0)

    def test_getmov_malformed_response_no_crash(self):
        # Regression : a malformed JSON-RPC response that
        # parses to a non-dict (e.g. "42") must not TypeError on
        # 'result' in value OUTSIDE the try -> crash instead of graceful
        # degradation to defaults.
        xbmc._jsonrpc_responses["VideoLibrary.GetMovies"] = "42"
        mi = call.CMedInfo("Movie", "Movie.strm", TAG_TYP_MOV)
        self.assertEqual(mi.title, "")
        self.assertEqual(mi.fid, 0)
        self.assertEqual(mi.w, 0)

    def test_runsplash_art_empty_no_crash(self):
        # Regression : art stays Empty (a str) when the library
        # lookup found nothing - runsplash must not TypeError on the dict
        # access and the whole metadata block fell into simplerun (losing
        # ALL metadata, not just the art). Now degrades to "no art".
        mi = call.CMedInfo("Movie", "Movie.strm", TAG_TYP_MOV)  # no responses registered
        self.assertEqual(mi.art, "")  # art is Empty, not a dict
        call.runsplash(mi, {})
        self.assertEqual(mi.art, "")  # untouched
        self.assertEqual(mi.img, "")

    def test_call_strm_movie_art_empty_no_simplerun(self):
        # Regression : movie not found in the library -> art
        # stays Empty (str) -> the unguarded art['icon'] = art['poster']
        # must not TypeError into the blanket except -> simplerun (losing
        # ALL metadata). Now degrades to "no art" and continues to the
        # normal playback path (wait_openlink -> dlgOk on failure).
        self.set_setting("useskins", False)  # dlgOk -> Dialog().ok -> dialog_calls
        mov_path = os.path.join(LIB.mov, "Movie.strm")
        os.makedirs(LIB.mov, exist_ok=True)
        with open(mov_path, "w") as f:
            f.write("plugin://test")
        with mock.patch.object(type(call.addon), "PBMETHOD",
                               new_callable=mock.PropertyMock,
                               return_value="Classic only"), \
             mock.patch.object(call.CPlayer, "wait_openlink", return_value=False):
            call.call_strm(str(TAG_TYP_MOV), "plugin://test", "Movie.strm")
        # reached wait_openlink -> dlgOk(TAG_ERR_DEDLINK), NOT simplerun
        self.assertTrue(any(c[0] == "Dialog.ok" for c in xbmcgui.dialog_calls))

    def test_gettvs_unscanned_library_no_crash(self):
        # Same for the TVS path: all three list queries return None.
        mi = call.CMedInfo("Show", "Show s01e01.strm", TAG_TYP_TVS)
        self.assertEqual(mi.title, "")
        self.assertEqual(mi.id, 0)
        self.assertEqual(mi.season, "")

    def test_gettvs(self):
        tvs_path = LIB.tvs("Show")
        eps_path = os.path.join(tvs_path, "Show s01e01.strm")
        xbmc._jsonrpc_responses["VideoLibrary.GetTVShows"] = json.dumps(
            {
                "jsonrpc": "2.0",
                "result": {
                    "tvshows": [
                        {
                            "file": tvs_path,
                            "genre": ["Drama"],
                            "year": 2020,
                            "studio": ["S"],
                            "mpaa": "PG",
                            "tvshowid": 7,
                        }
                    ]
                },
                "id": 1,
            }
        )
        xbmc._jsonrpc_responses["VideoLibrary.GetEpisodes"] = json.dumps(
            {
                "jsonrpc": "2.0",
                "result": {
                    "episodes": [
                        {
                            "file": eps_path,
                            "label": "Show s01e01",
                            "rating": 8.0,
                            "plot": "P",
                            "season": 1,
                            "episodeid": 9,
                            "votes": 50,
                            "episode": 1,
                            "showtitle": "Show",
                            "writer": ["W"],
                            "originaltitle": "OT",
                            "director": ["D"],
                            "firstaired": "2020-01-01",
                            "art": {"tvshow.poster": "poster.jpg"},
                            "cast": [{"name": "A", "role": "R"}],
                        }
                    ]
                },
                "id": 1,
            }
        )
        xbmc._jsonrpc_responses["VideoLibrary.GetSeasons"] = json.dumps(
            {
                "jsonrpc": "2.0",
                "result": {"seasons": [{"season": 1, "thumbnail": "sea.jpg"}]},
                "id": 1,
            }
        )
        xbmc._jsonrpc_responses["VideoLibrary.GetEpisodeDetails"] = json.dumps(
            {
                "jsonrpc": "2.0",
                "result": {
                    "episodedetails": {
                        "playcount": 0,
                        "resume": {"position": 0.0, "total": 0.0},
                    }
                },
                "id": 1,
            }
        )
        mi = call.CMedInfo("Show", "Show s01e01.strm", TAG_TYP_TVS)
        self.assertEqual(mi.id, 7)
        self.assertEqual(mi.title, "Show s01e01")
        self.assertEqual(mi.season, 1)
        self.assertEqual(mi.episode, 1)
        self.assertEqual(mi.fid, 9)
        self.assertEqual(mi.img, "sea.jpg")
        self.assertEqual(mi.w, 0)
        self.assertEqual(mi.cast, ["A"])

    def test_setpos_marks_watched(self):
        self._register_movie()
        mi = call.CMedInfo("Movie", "Movie.strm", TAG_TYP_MOV)
        mi.w = 0
        watched = mi.setpos(90.0, 100.0, wperc=80)
        self.assertEqual(watched, 1)
        self.assertTrue(
            any(
                "SetMovieDetails" in c and '"playcount": 1' in c
                for c in xbmc.jsonrpc_calls
            )
        )

    def test_setpos_watched_returns_1(self):
        self._register_movie()
        mi = call.CMedInfo("Movie", "Movie.strm", TAG_TYP_MOV)
        mi.w = 1
        self.assertEqual(mi.setpos(90.0, 100.0, wperc=80), 1)


class TestCPlayer(helpers.AddonTestCase):
    def setUp(self):
        super().setUp()
        # tools.wait() is a real time.sleep; neutralize it so the
        # DEDLPTIME loops (default 360) do not actually wait.
        patcher = mock.patch.object(call, "wait")
        self.addCleanup(patcher.stop)
        patcher.start()

    def test_wait_openlink_not_playing_times_out(self):
        player = call.CPlayer()
        self.assertFalse(player.wait_openlink("plugin://splash"))

    def test_wait_openlink_playing_breaks(self):
        player = call.CPlayer()
        player.play("plugin://real")
        self.assertTrue(player.wait_openlink("plugin://splash"))

    def test_seek(self):
        player = call.CPlayer()
        player.play("plugin://x")
        player.seek(25.0)
        self.assertEqual(player.getTime(), 25.0)

    def test_wait_buffering_not_playing(self):
        player = call.CPlayer()
        player.wait_buffering()  # not playing → 3 quick iterations

    def test_wait_buffering_stalled_times_out(self):
        # Regression: a stalled-but-"playing" stream (frozen
        # getTime, e.g. user paused within the first seconds) must not hang
        # the thread forever; now bounded by DEDLPTIME.
        player = call.CPlayer()
        player.play("plugin://x")
        # mock player: getTime() frozen at 0 while isPlaying() stays True
        calls = {"wait": 0}
        def count_wait(t):
            calls["wait"] += 1
        with mock.patch.object(call, "wait", count_wait):
            with mock.patch.object(type(call.addon), "DEDLPTIME",
                                   new_callable=mock.PropertyMock, return_value=5):
                player.wait_buffering()  # must return, not hang
        self.assertLessEqual(calls["wait"], 5 + 3)  # bounded, not infinite