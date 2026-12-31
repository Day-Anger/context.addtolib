# tests/test_ctx.py
"""Unit tests for resources/lib/services/ctx.py (script starter).

Covers:

- ``parsing_arguments()`` — action=ID / play-params / noaction dispatch.
- ``get_params()`` — link-parameter parsing (&# / =# separators).
- ``main()`` — play → call_strm, action → PlgMain(ID), noaction →
  PlgMain(load_li=items) or LFM pickle dump.
- ``pic()`` — pickle dump to the profile dir.
- ``run()`` — error notification + ``_errors_`` log + lock cleanup, with
  the exception swallowed by the outer handler.

``ctx`` imports the root ``li`` module; the container scan and the profile
are resolved on demand, not at import time (see ``TestCtxImportTime``).

Run with:  python tests/run_all.py
"""

from __future__ import annotations

import importlib
import os
import pickle
import sys
import unittest
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmc  # noqa: E402
import xbmcaddon  # noqa: E402
import xbmcgui  # noqa: E402
import context_ex  # noqa: E402
from resources.lib.constants import TAG_TTL_NM  # noqa: E402
from resources.lib.exceptions import AddonError  # noqa: E402
from resources.lib.kodi.addon import CAddon  # noqa: E402

xbmcaddon._set_localized({TAG_TTL_NM: "Add to %s"})

import resources.lib.models.call as call  # noqa: E402
import resources.lib.services.ctx as ctx  # noqa: E402


class TestCtxImportTime(helpers.AddonTestCase):
    def test_importing_ctx_does_not_touch_the_addon(self):
        # The addon handle, the profile and the settings must not be resolved at
        # import: importing ctx would then need the addon to be registered. On box 2
        # the service died inside the install window for exactly
        # that reason, before the addon manager had the id. Importing a module
        # other modules import must be side-effect free; the failure belongs to
        # the call that needs the value, not to the import.
        saved = CAddon._addon_instance
        CAddon._addon_instance = None
        try:
            with mock.patch("xbmcaddon.Addon",
                            side_effect=RuntimeError("Unknown addon id")):
                importlib.reload(ctx)  # must not raise
                with self.assertRaises(AddonError):
                    ctx.profile()
        finally:
            CAddon._addon_instance = saved
            importlib.reload(ctx)

    def test_run_initialises_before_main(self):
        order = []
        with mock.patch.object(ctx, "init", side_effect=lambda: order.append("init")), \
             mock.patch.object(ctx, "main", side_effect=lambda: order.append("main")):
            ctx.run()
        self.assertEqual(order, ["init", "main"],
                         "the startup work belongs to the run, not to the import")


    def test_run_reports_the_failure_when_the_addon_is_unregistered(self):
        # The error handler must not depend on the addon it reports about:
        # the caption and the profile both need it, so the failure is swallowed
        # by the outer handler - no toast, no _errors_ entry, nothing in
        # kodi.log but the CAddon warning. The cause must reach kodi.log, which
        # needs no addon, and the toast must still be shown.
        saved = CAddon._addon_instance
        CAddon._addon_instance = None
        try:
            with mock.patch("xbmcaddon.Addon",
                            side_effect=RuntimeError("Unknown addon id")):
                with mock.patch("deb.addraise") as addraise:
                    ctx.run()
        finally:
            CAddon._addon_instance = saved

        cause = [c for c in xbmc.log_calls if "run failed" in c[0]]
        self.assertTrue(cause, "the root cause must reach kodi.log")
        toast = [c for c in xbmcgui.dialog_calls if c[0] == "Dialog.notification"]
        self.assertTrue(toast, "the user must still get the error toast")
        self.assertEqual(toast[0][1], ctx.MSG_PROCESS_ERROR,
                         "the handler must not need the addon to name the message")
        addraise.assert_not_called()  # no profile to write the error log to


class TestParsingArguments(helpers.AddonTestCase):
    def test_noaction_when_argv1_zero(self) -> None:
        # setup_argv() sets ["test.py", "0"]; sys.argv[2] is missing
        self.assertEqual(ctx.parsing_arguments(), ["noaction"])

    def test_action_id(self) -> None:
        with mock.patch.object(sys, "argv", ["test.py", "action=30009"]):
            self.assertEqual(ctx.parsing_arguments(), [30009])

    def test_play_from_link_params(self) -> None:
        with mock.patch.object(
            sys, "argv", ["test.py", "0", "?url=#http://x&#mode=#2"]
        ):
            self.assertEqual(
                ctx.parsing_arguments(), ["play", {"url": "http://x", "mode": "2"}]
            )

    def test_empty_argv(self) -> None:
        with mock.patch.object(sys, "argv", ["test.py"]):
            self.assertEqual(ctx.parsing_arguments(), ["noaction"])


class TestGetParams(helpers.AddonTestCase):
    def test_parses_pairs(self) -> None:
        with mock.patch.object(
            sys, "argv", ["test.py", "0", "?url=#http://x&#mode=#2"]
        ):
            self.assertEqual(ctx.get_params(), {"url": "http://x", "mode": "2"})

    def test_strips_leading_question(self) -> None:
        with mock.patch.object(sys, "argv", ["test.py", "0", "?#url=#x"]):
            self.assertEqual(ctx.get_params(), {"url": "x"})

    def test_malformed_pair_skipped(self) -> None:
        # "?a=b=c" has no "=#" separator -> pair is dropped
        with mock.patch.object(sys, "argv", ["test.py", "0", "?a=b=c"]):
            self.assertEqual(ctx.get_params(), {})

    def test_no_params_returns_empty_list(self) -> None:
        with mock.patch.object(sys, "argv", ["test.py", "0"]):
            self.assertEqual(ctx.get_params(), [])


class TestMain(helpers.AddonTestCase):
    def setUp(self) -> None:
        super().setUp()
        import context_ex

        for target, attr in (
            (context_ex, "PlgMain"),
            (call, "call_strm"),
            (ctx, "pic"),
        ):
            patcher = mock.patch.object(target, attr)
            self.addCleanup(patcher.stop)
            patcher.start()

    def test_play_dispatches_callstrm(self) -> None:
        with mock.patch.object(
            ctx, "parsing_arguments", return_value=["play", {"url": "x"}]
        ):
            ctx.main()
        call.call_strm.assert_called_once_with(url="x")

    def test_play_error_does_not_delete_foreign_lock(self) -> None:
        # Regression: a failed playback (play path never takes
        # the lock) must not remove a lock owned by a concurrently running
        # context-menu PlgMain / LFM.
        lock = os.path.join(self.profile, ctx.LOCK_FILE)
        with open(lock, "w") as f:
            f.write("0")
        with mock.patch.object(
            ctx, "parsing_arguments", return_value=["play", {"url": "x"}]
        ):
            with mock.patch.object(
                call, "call_strm", side_effect=RuntimeError("boom")
            ):
                with mock.patch("deb.addraise"):
                    ctx.run()
        self.assertTrue(os.path.exists(lock),
                        "play-path error must not delete a foreign lock")

    def test_scan_items_lazy(self) -> None:
        # Regression: the container scan must not run at import
        # time (it must not fire on every context.py invocation, including
        # every .strm playback and the service startup).
        import li
        with mock.patch.object(li, "VidItems", wraps=li.VidItems) as m:
            with mock.patch.object(ctx, "items", None):
                _ = ctx._scan_items()
                _ = ctx._scan_items()
        m.assert_called_once()  # second call hits the cache

    def test_action_dispatches_plgmain(self) -> None:
        with mock.patch.object(ctx, "parsing_arguments", return_value=[30009]):
            ctx.main()
        context_ex.PlgMain.assert_called_once_with(30009)

    def test_noaction_lfm_off_loads_items(self) -> None:
        self.set_setting("uselfm", False)
        with mock.patch.object(ctx, "parsing_arguments", return_value=["noaction"]):
            ctx.main()
        context_ex.PlgMain.assert_called_once_with(load_li=ctx.items)
        ctx.pic.assert_not_called()

    def test_noaction_lfm_on_picks_items(self) -> None:
        self.set_setting("uselfm", True)
        self.set_setting("srvstatusv", True)
        self.set_setting("usesrv", True)
        with mock.patch.object(ctx, "parsing_arguments", return_value=["noaction"]):
            ctx.main()
        ctx.pic.assert_called_once_with(ctx.ITD_FILE, ctx.items)
        context_ex.PlgMain.assert_not_called()

    def test_noaction_lfm_partial_settings_loads_items(self) -> None:
        # uselfm on but srvstatusv off -> normal load path
        self.set_setting("uselfm", True)
        self.set_setting("srvstatusv", False)
        with mock.patch.object(ctx, "parsing_arguments", return_value=["noaction"]):
            ctx.main()
        context_ex.PlgMain.assert_called_once_with(load_li=ctx.items)
        ctx.pic.assert_not_called()


class TestPic(helpers.AddonTestCase):
    def test_pic_writes_pickle(self) -> None:
        obj = {"a": 1}
        ctx.pic("test_dump", obj)
        with open(os.path.join(self.profile, "test_dump"), "rb") as f:
            self.assertEqual(pickle.load(f), obj)

    def test_pic_atomic_no_tmp_left(self) -> None:
        # Regression: pic() must write via .tmp + os.replace so
        # the LFM poller never sees a half-written dump; no .tmp remains.
        ctx.pic("test_dump", {"a": 1})
        self.assertFalse(
            os.path.exists(os.path.join(self.profile, "test_dump.tmp")))
        self.assertTrue(
            os.path.exists(os.path.join(self.profile, "test_dump")))

    def test_pic_replaces_existing_dump(self) -> None:
        # a stale .tmp from a killed run must not survive the next write
        stale = os.path.join(self.profile, "test_dump.tmp")
        with open(stale, "wb") as f:
            f.write(b"garbage")
        ctx.pic("test_dump", {"b": 2})
        with open(os.path.join(self.profile, "test_dump"), "rb") as f:
            self.assertEqual(pickle.load(f), {"b": 2})
        self.assertFalse(os.path.exists(stale))


class TestRun(helpers.AddonTestCase):
    def test_run_swallows_main_error(self) -> None:
        with mock.patch.object(ctx, "main", side_effect=RuntimeError("boom")):
            with mock.patch("deb.addraise") as addraise:
                ctx.run()
        # error notification recorded
        self.assertTrue(any(
            c[0] == "Dialog.notification" and c[3] == xbmcgui.NOTIFICATION_ERROR
            for c in xbmcgui.dialog_calls
        ))
        addraise.assert_called_once()
        # lock file deleted
        self.assertFalse(os.path.exists(os.path.join(self.profile, ctx.LOCK_FILE)))

    def test_run_deletes_existing_lock(self) -> None:
        lock = os.path.join(self.profile, ctx.LOCK_FILE)
        with open(lock, "w") as f:
            f.write("x")
        with mock.patch.object(ctx, "main", side_effect=RuntimeError("boom")):
            with mock.patch("deb.addraise"):
                ctx.run()
        self.assertFalse(os.path.exists(lock))


if __name__ == "__main__":
    unittest.main()