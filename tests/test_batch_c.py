# tests/test_batch_c.py
"""Regression tests for Batch-C (playback/parsing).

- manual "Classic" choice in the playback-type selector reaches the
  classic ``setResolvedUrl`` branch; selector cancel aborts cleanly
  without storing PTYPE 0 in pttable.
- ``setArt`` guarded by ``isinstance(..., dict)`` (covered via the
  classic path with unscanned library: no ``TypeError`` fallback).
- non-numeric ``action=`` degrades to noaction instead of ValueError.
- ``inte()`` is total (garbage in -> 0).

Sync one-liners have no unit-test infrastructure (see test_batch_a.py
header).

Run with:  python tests/run_all.py
"""

from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmcgui
import xbmcplugin

import resources.lib.services.ctx as ctx
from resources.lib.constants import TAG_CND_NOACTION, TAG_TYP_MOV
from resources.lib.kodi.un import LIB
from resources.lib.models import call
from resources.lib.utils.tools import inte


class BatchCInteCase(helpers.AddonTestCase):
    def test_inte_total(self):
        self.assertEqual(inte("abc"), 0)
        self.assertEqual(inte("1.5"), 0)
        self.assertEqual(inte(""), 0)
        self.assertEqual(inte(None), 0)
        self.assertEqual(inte("5"), 5)
        self.assertEqual(inte(0), 0)


class BatchCParseArgsCase(helpers.AddonTestCase):
    def test_ctx_non_numeric_action_is_noaction(self):
        with mock.patch.object(sys, "argv", ["test.py", "action=abc"]):
            self.assertEqual(ctx.parsing_arguments(), ["noaction"])

    def test_call_non_numeric_action_is_noaction(self):
        with mock.patch.object(sys, "argv", ["test.py", "action=play"]):
            self.assertEqual(call.parse_args(), [TAG_CND_NOACTION])


class BatchCClassicCase(helpers.AddonTestCase):
    """Classic playback via full call_strm with Predefined method + unscanned lib."""

    def _movie(self):
        self.set_setting("useskins", False)
        os.makedirs(LIB.mov, exist_ok=True)
        with open(os.path.join(LIB.mov, "Movie.strm"), "w") as f:
            f.write("plugin://plugin.video.test/foo")

    def test_manual_classic_plays(self):
        # PBMETHOD defaults to Predefined; empty pttable -> selector.
        self._movie()
        self.dialog_return("select", 0)  # first entry -> Classic (PTYPE 1)
        with mock.patch.object(call.CPlayer, "wait_openlink",
                               return_value=False):
            call.call_strm(str(TAG_TYP_MOV),
                          "plugin://plugin.video.test/foo", "Movie.strm")
        # classic branch reached: the MAIN item resolved (the splash
        # resolve alone does not count) ...
        main = [c for c in xbmcplugin.resolved_calls
                if c[2]._path == "plugin://plugin.video.test/foo"]
        self.assertTrue(main)
        # ... wait_openlink False -> DEDLINK dialog, not simplerun fallback
        self.assertTrue(any(c[0] == "Dialog.ok" for c in xbmcgui.dialog_calls))
        # ... and the manual choice persisted for next time
        self.assertEqual(
            call.PlayersTable("plugin://plugin.video.test/bar").get_p_type(), 1)

    def test_selector_cancel_aborts_cleanly(self):
        self._movie()
        self.dialog_return("select", -1)  # cancel -> PTYPE 0
        with mock.patch.object(call.CPlayer, "wait_openlink",
                               return_value=False):
            call.call_strm(str(TAG_TYP_MOV),
                          "plugin://plugin.video.test/foo", "Movie.strm")
        # the main listitem is never resolved (the splash resolve, if any,
        # is pre-selector behavior, not playback) ...
        main = [c for c in xbmcplugin.resolved_calls
                if c[2]._path == "plugin://plugin.video.test/foo"]
        self.assertEqual(main, [])
        # ... and cancel NOT stored: next run still opens the selector
        self.assertEqual(
            call.PlayersTable("plugin://plugin.video.test/bar").get_p_type(), -1)


if __name__ == "__main__":
    unittest.main()
