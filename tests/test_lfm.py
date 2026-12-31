# tests/test_lfm.py
"""Unit tests for lfm_service.py (Launch-from-memory sub-service).

Covers:

- ``starter()`` — PlgMain(import_li=ITD_FILE), li_dump cleanup, and the
  error path (STRARTF removal + error notification + ``_errors_`` log +
  re-raise).
- ``service()`` — monitor loop, external abort, report flag, starter
  invocation when the li_dump file appears, start/end log lines.

``xbmc.Monitor`` is controlled via ``_abort_after``; ``starter`` is
mocked so the loop is deterministic.

Run with:  python tests/run_all.py
"""

from __future__ import annotations

import os
import unittest
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmc  # noqa: E402
import xbmcaddon  # noqa: E402
import xbmcgui  # noqa: E402
from resources.lib.constants import TAG_TTL_NM  # noqa: E402

# lfm_service computes ``adnname`` at import time via
# ``tl(TAG_TTL_NM) % addon.name`` — the localized string must contain a
# %s placeholder (the mock returns the numeric tag otherwise).
xbmcaddon._set_localized({TAG_TTL_NM: "Add to %s"})

import context_ex as context  # noqa: E402
import lfm_service  # noqa: E402


class TestStarter(helpers.AddonTestCase):
    def setUp(self) -> None:
        super().setUp()
        patcher = mock.patch.object(context, "PlgMain")
        self.addCleanup(patcher.stop)
        patcher.start()

    def test_starter_success_deletes_dump(self) -> None:
        dump = os.path.join(self.profile, lfm_service.ITD_FILE)
        with open(dump, "w") as f:
            f.write("x")
        lfm_service.starter()
        context.PlgMain.assert_called_once_with(import_li=lfm_service.ITD_FILE)
        self.assertFalse(os.path.exists(dump))

    def test_starter_success_without_dump(self) -> None:
        lfm_service.starter()
        context.PlgMain.assert_called_once_with(import_li=lfm_service.ITD_FILE)

    def test_starter_error_notifies_no_reraise(self) -> None:
        # Regression: a single PlgMain failure must NOT kill the
        # LFM thread (10s blind window + toast noise); starter logs, notifies
        # and returns.
        with mock.patch.object(
            context.PlgMain, "side_effect", RuntimeError("boom")
        ):
            with mock.patch("deb.addraise") as addraise:
                lfm_service.starter()  # must not raise
        self.assertTrue(any(
            c[0] == "Dialog.notification" and c[3] == xbmcgui.NOTIFICATION_ERROR
            for c in xbmcgui.dialog_calls
        ))
        addraise.assert_called_once()

    def test_starter_error_removes_strartf(self) -> None:
        strartf = os.path.join(self.profile, context.TAG_PAR_STRARTF)
        with open(strartf, "w") as f:
            f.write("x")
        with mock.patch.object(
            context.PlgMain, "side_effect", RuntimeError("boom")
        ):
            with mock.patch("deb.addraise"):
                lfm_service.starter()  # must not raise
        self.assertFalse(os.path.exists(strartf))


class TestService(helpers.AddonTestCase):
    def setUp(self) -> None:
        super().setUp()
        self._orig_starter = lfm_service.starter
        lfm_service.starter = mock.Mock()
        xbmc.Monitor._abort_after = 2

    def tearDown(self) -> None:
        lfm_service.starter = self._orig_starter
        xbmc.Monitor._reset()
        super().tearDown()

    def _notifications(self) -> list:
        return [c for c in xbmcgui.dialog_calls if c[0] == "Dialog.notification"]

    def test_service_external_abort_stops(self) -> None:
        lfm_service.service(lambda: True, report=True)
        texts = [c[2] for c in self._notifications()]
        self.assertIn(lfm_service.MSG_START_VISUAL, texts)
        self.assertIn(lfm_service.MSG_END_VISUAL, texts)
        lfm_service.starter.assert_not_called()

    def test_service_report_false_no_start_notification(self) -> None:
        lfm_service.service(lambda: True, report=False)
        texts = [c[2] for c in self._notifications()]
        self.assertNotIn(lfm_service.MSG_START_VISUAL, texts)
        self.assertIn(lfm_service.MSG_END_VISUAL, texts)

    def test_service_runs_starter_when_dump_exists(self) -> None:
        dump = os.path.join(self.profile, lfm_service.ITD_FILE)
        with open(dump, "w") as f:
            f.write("x")
        lfm_service.service(lambda: True, report=False)
        lfm_service.starter.assert_called_once()

    def test_service_logs_start_and_end(self) -> None:
        lfm_service.service(lambda: True, report=False)
        msgs = [m for m, _ in xbmc.log_calls]
        self.assertTrue(any(lfm_service.MSG_START in m for m in msgs))
        self.assertTrue(any(lfm_service.MSG_END in m for m in msgs))


if __name__ == "__main__":
    unittest.main()