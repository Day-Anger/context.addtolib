# tests/test_batch_h.py
"""Regression tests for Batch-J.

Deferred sync code has no unit-test
infrastructure (``sync``/``dropboxapi`` are excluded from coverage per
AGENTS.md); it is verified by code review + sibling consistency.

Run with:  python tests/run_all.py
"""

from __future__ import annotations

import json
import os
import threading
import unittest
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmc
import xbmcaddon
import xbmcgui

from resources.lib.constants import TAG_TYP_MOV
from resources.lib.exceptions import AddonError
from resources.lib.kodi.addon import CAddon
from resources.lib.kodi.un import LIB
from resources.lib.models import call


class BatchHSeekedCase(helpers.AddonTestCase):
    """no duplicate resume dialog/seek when Kodi already seeked."""

    def _register_resumable(self, position=10.0, total=100.0):
        mov_path = os.path.join(LIB.mov, "Movie.strm")
        xbmc._jsonrpc_responses["VideoLibrary.GetMovies"] = json.dumps({
            "jsonrpc": "2.0",
            "result": {"movies": [{
                "file": mov_path, "thumbnail": "img", "title": "Movie",
                "year": 2020, "rating": 7.5, "genre": ["Drama"],
                "plot": "P", "country": ["US"], "director": ["D"],
                "originaltitle": "OT", "writer": ["W"], "studio": ["S"],
                "mpaa": "PG", "votes": 100,
                "cast": [{"name": "A", "role": "R"}],
                "art": {"poster": "poster.jpg"}, "movieid": 5,
            }]}, "id": 1,
        })
        xbmc._jsonrpc_responses["VideoLibrary.GetMovieDetails"] = json.dumps({
            "jsonrpc": "2.0",
            "result": {"moviedetails": {
                "playcount": 1, "resume": {"position": position, "total": total},
            }}, "id": 1,
        })

    def test_no_duplicate_resume_when_seeked(self):
        self.set_setting("useskins", False)
        self.set_setting("usenowplay", False)
        self._register_resumable()
        os.makedirs(LIB.mov, exist_ok=True)
        with open(os.path.join(LIB.mov, "Movie.strm"), "w") as f:
            f.write("plugin://test")
        with mock.patch.object(type(call.addon), "PBMETHOD",
                               new_callable=mock.PropertyMock,
                               return_value="Classic only"), \
            mock.patch.object(call.CPlayer, "wait_openlink",
                              return_value=True), \
            mock.patch.object(call.CPlayer, "wait_buffering"), \
            mock.patch.object(call.CPlayer, "isPlaying",
                              side_effect=[True, False]), \
            mock.patch.object(call.CPlayer, "getTime", return_value=10.0), \
            mock.patch.object(call.CPlayer, "getPlayingFile",
                              return_value="plugin://test"), \
            mock.patch.object(call.CPlayer, "seek") as mseek:
            call.call_strm(str(TAG_TYP_MOV), "plugin://test", "Movie.strm")
        # our own resume dialog never shown ...
        self.assertFalse(any(c[0] == "Dialog.select"
                             for c in xbmcgui.dialog_calls))
        # ... and no second seek issued
        mseek.assert_not_called()

    def test_late_kodi_seek_still_suppresses_our_dialog(self):
        # the system dialog may still be open (or the seek landing) when
        # playback starts: the settle poll must catch a late seek instead
        # of duplicating Kodi's dialog (Kodi 21.3 shifted the timing)
        self.set_setting("useskins", False)
        self.set_setting("usenowplay", False)
        self._register_resumable()
        os.makedirs(LIB.mov, exist_ok=True)
        with open(os.path.join(LIB.mov, "Movie.strm"), "w") as f:
            f.write("plugin://test")
        with mock.patch.object(type(call.addon), "PBMETHOD",
                               new_callable=mock.PropertyMock,
                               return_value="Classic only"), \
            mock.patch.object(call, "wait"), \
            mock.patch.object(call.CPlayer, "wait_openlink",
                              return_value=True), \
            mock.patch.object(call.CPlayer, "wait_buffering"), \
            mock.patch.object(call.CPlayer, "isPlaying",
                              side_effect=[True, True, True, False]), \
            mock.patch.object(call.CPlayer, "getTime",
                              side_effect=[0.0, 0.0, 10.0]) as mtime, \
            mock.patch.object(call.CPlayer, "getPlayingFile",
                              return_value="plugin://test"), \
            mock.patch.object(call.CPlayer, "seek") as mseek:
            call.call_strm(str(TAG_TYP_MOV), "plugin://test", "Movie.strm")
        self.assertFalse(any(c[0] == "Dialog.select"
                             for c in xbmcgui.dialog_calls))
        mseek.assert_not_called()
        # the guard ran (non-vacuous) and polled past the instant sample
        # to the landing seek - not a single-shot check
        self.assertEqual(mtime.call_count, 3)

    def test_open_system_dialog_waits_for_answer(self):
        # a modal dialog open at check time (the system resume dialog on
        # slow sources/readers): wait it out, then decide on post-answer
        # state instead of duplicating it
        self.set_setting("useskins", False)
        self.set_setting("usenowplay", False)
        self._register_resumable()
        os.makedirs(LIB.mov, exist_ok=True)
        with open(os.path.join(LIB.mov, "Movie.strm"), "w") as f:
            f.write("plugin://test")
        with mock.patch.object(type(call.addon), "PBMETHOD",
                               new_callable=mock.PropertyMock,
                               return_value="Classic only"), \
            mock.patch.object(call, "wait"), \
            mock.patch.object(xbmcgui, "getCurrentWindowDialogId",
                              side_effect=[10100, 10100, 0]) as mdlg, \
            mock.patch.object(call.CPlayer, "wait_openlink",
                              return_value=True), \
            mock.patch.object(call.CPlayer, "wait_buffering"), \
            mock.patch.object(call.CPlayer, "isPlaying",
                              side_effect=[True, True, True, True, True,
                                           False]), \
            mock.patch.object(call.CPlayer, "getTime",
                              side_effect=[0.0, 10.0]) as mtime, \
            mock.patch.object(call.CPlayer, "getPlayingFile",
                              return_value="plugin://test"), \
            mock.patch.object(call.CPlayer, "seek") as mseek:
            call.call_strm(str(TAG_TYP_MOV), "plugin://test", "Movie.strm")
        self.assertFalse(any(c[0] == "Dialog.select"
                             for c in xbmcgui.dialog_calls))
        mseek.assert_not_called()
        # polled the dialog state till close, then caught the post-answer
        # seek on the second settle sample
        self.assertEqual(mdlg.call_count, 3)
        self.assertEqual(mtime.call_count, 2)

    def test_slow_source_answer_then_flow_seeks(self):
        # the reported slow-source sequence: system dialog open a while,
        # answered (closes), long buffering stall at 0, then flow seeks -
        # stalled time must not count as settled, the landing seek must
        self.set_setting("useskins", False)
        self.set_setting("usenowplay", False)
        self._register_resumable(position=300.0, total=3600.0)
        os.makedirs(LIB.mov, exist_ok=True)
        with open(os.path.join(LIB.mov, "Movie.strm"), "w") as f:
            f.write("plugin://test")
        with mock.patch.object(type(call.addon), "PBMETHOD",
                               new_callable=mock.PropertyMock,
                               return_value="Classic only"), \
            mock.patch.object(call, "wait"), \
            mock.patch.object(xbmcgui, "getCurrentWindowDialogId",
                              side_effect=[10100] * 4 + [0]) as mdlg, \
            mock.patch.object(call.CPlayer, "wait_openlink",
                              return_value=True), \
            mock.patch.object(call.CPlayer, "wait_buffering"), \
            mock.patch.object(call.CPlayer, "isPlaying",
                              side_effect=[True] * 13 + [False]), \
            mock.patch.object(call.CPlayer, "getTime",
                              side_effect=[0.0] * 6 + [300.0]) as mtime, \
            mock.patch.object(call.CPlayer, "getPlayingFile",
                              return_value="plugin://test"), \
            mock.patch.object(call.CPlayer, "seek") as mseek:
            call.call_strm(str(TAG_TYP_MOV), "plugin://test", "Movie.strm")
        self.assertFalse(any(c[0] == "Dialog.select"
                             for c in xbmcgui.dialog_calls))
        mseek.assert_not_called()
        self.assertEqual(mdlg.call_count, 5)
        self.assertEqual(mtime.call_count, 7)


class BatchHMedInfoCase(helpers.AddonTestCase):
    """invalid media type fails fast; fid 0 never hits JSON-RPC."""

    def test_unknown_type_raises_addon_error(self):
        with self.assertRaises(AddonError):
            call.CMedInfo("a", "b", "99")

    def test_non_numeric_type_raises_addon_error(self):
        with self.assertRaises(AddonError):
            call.CMedInfo("a", "b", "xx")

    def test_setpos_without_fid_skips_rpc(self):
        mi = call.CMedInfo("a", "b", TAG_TYP_MOV)  # unscanned -> fid 0
        self.assertEqual(mi.fid, 0)
        with mock.patch("resources.lib.models.call.xbmc.executeJSONRPC",
                         side_effect=AssertionError("must not RPC")):
            self.assertEqual(mi.setpos(10, 100), 0)


class BatchCSingletonCase(helpers.AddonTestCase):
    """singleton init is locked and fail-loud."""

    def setUp(self):
        super().setUp()
        self._saved_addon = CAddon._addon_instance
        self._saved_settings = CAddon._settings_instance
        CAddon._addon_instance = None
        CAddon._settings_instance = None

    def tearDown(self):
        CAddon._addon_instance = self._saved_addon
        CAddon._settings_instance = self._saved_settings
        super().tearDown()

    def test_concurrent_first_access_single_instance(self):
        # Force the check-then-act overlap: the first thread blocks
        # inside fake_addon until the second one had time to pass the
        # `is None` check; old code then constructs twice.
        entered = threading.Event()
        release = threading.Event()

        def fake_addon(**kwargs):
            entered.set()
            assert release.wait(timeout=10)
            return mock.sentinel.addon

        with mock.patch.object(xbmcaddon, "Addon", side_effect=fake_addon):
            seen = []
            ts = [threading.Thread(target=lambda: seen.append(CAddon().addon))
                  for _ in range(2)]
            ts[0].start()
            self.assertTrue(entered.wait(timeout=10))
            ts[1].start()
            import time as _time
            _time.sleep(0.5)
            release.set()
            for t in ts:
                t.join(timeout=10)
            calls = xbmcaddon.Addon.call_count
        self.assertEqual(seen, [mock.sentinel.addon] * 2)
        self.assertEqual(calls, 1)

    def test_runtime_error_raises_addon_error(self):
        with mock.patch.object(xbmcaddon, "Addon",
                               side_effect=RuntimeError("no invoker")):
            with self.assertRaises(AddonError):
                CAddon().addon


if __name__ == "__main__":
    unittest.main()
