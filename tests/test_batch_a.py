# tests/test_batch_a.py
"""Regression tests for Batch-A.

Covers the fixed behavior positively (the defect is gone), not just
"nothing broke":
- corrupt ``pttable`` records are filtered on load (empty plug,
  non-numeric type, 3-field) instead of crashing playback;
- cancelling the rename dialog (``dlg_in`` -> ``''``) in ``mnu_brwsren`` /
  ``mnu_tvsren`` returns without renaming (no error toast path).

Sync one-liners (tuple order, stay_locked) have no unit-test
infrastructure (``sync``/``dropboxapi`` are excluded from coverage per
AGENTS.md); they are verified by code review + sibling consistency.

Run with:  python tests/run_all.py
"""

from __future__ import annotations

import os
import unittest
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmcaddon

import context_ex
import resources.lib.repositories.dos as DOS
from resources.lib.common import CSRC
from resources.lib.constants import (
    Empty,
    FWrite,
    NewLine,
    TAG_DLG_RENM,
    TAG_MNU_CANCEL,
    TAG_MNU_BRWSREN,
    TAG_MNU_TVSMAN,
    TAG_PAR_SYNCREQ_FILE,
    TAG_PAR_TVSPACK_LSEP,
    TAG_PAR_TVSPACK_SSEP,
    TAG_TTL_BRWSREN,
)
from resources.lib.kodi.un import LIB
from resources.lib.models import call


def _localize():
    xbmcaddon._set_localized({
        TAG_TTL_BRWSREN: "%s ( %s: %s )",
    })


class _FakeTVS:
    def __init__(self, lib_name="Test TVS", lib_path=""):
        self.lib_name = lib_name
        self.lib_path = lib_path

    def get_eps_names_and_links_forsrc(self, link):
        return [], []

    def get_src_id(self, link):
        return 0


def _make_obj(**attrs):
    obj = context_ex.PlgMain.__new__(context_ex.PlgMain)
    for key, value in attrs.items():
        setattr(obj, key, value)
    return obj


class _FakeItems:
    vid_c_path = ""


class BatchAPlgMainCase(helpers.AddonTestCase):
    def setUp(self):
        super().setUp()
        _localize()
        os.makedirs(LIB.lib, exist_ok=True)
        self.obj = _make_obj(
            items=_FakeItems(),
            TVS=_FakeTVS(lib_path=os.path.join(LIB.lib, "Test TVS")),
            use_changer=False,
        )


class TestPttableCorruptFilter(helpers.AddonTestCase):
    """load_table drops corrupt records instead of crashing."""

    def _write_raw(self, text):
        probe = call.PlayersTable()
        DOS.file(probe._file_name, probe._path, text, FWrite)

    def test_filters_empty_plug_non_numeric_and_3field(self):
        lsep = TAG_PAR_TVSPACK_LSEP
        ssep = TAG_PAR_TVSPACK_SSEP + NewLine
        self._write_raw(ssep.join([
            lsep + "5",                      # empty plug (shadowed all URLs)
            "plug" + lsep + "abc",           # non-numeric type (ValueError)
            "a" + lsep + "1" + lsep + "x",   # 3 fields
            "plugin://a/" + lsep + "2",      # well-formed survivor
        ]))
        pt = call.PlayersTable("plugin://other/x")
        self.assertEqual(pt.p_table, [["plugin://a/", "2"]])
        # no empty-plug shadowing: unknown URL misses the selector ...
        self.assertEqual(pt.get_p_type(), -1)
        # ... and the survivor still resolves without ValueError
        pt2 = call.PlayersTable("plugin://a/y")
        self.assertEqual(pt2.get_p_type(), 2)

    def test_valid_table_still_roundtrips(self):
        pt = call.PlayersTable("plugin://video.test/play")
        pt.set_p_type("plugin://video.test/", 3)
        self.assertEqual(call.PlayersTable("plugin://video.test/z").get_p_type(), 3)


class TestBrwsrenEmptyInput(BatchAPlgMainCase):
    """dlg_in cancel ('') must not rename."""

    def test_empty_name_returns_without_rename(self):
        self.obj.src = CSRC(["src1"], ["plugin://src1"], [], [])
        self.dialog_return("input", "")
        with mock.patch("context_ex.sub_menue",
                         side_effect=[0, "ep1", TAG_DLG_RENM, Empty]), \
             mock.patch.object(self.obj.TVS, "get_eps_names_and_links_forsrc",
                               return_value=(["ep1"], ["plugin://ep1"])), \
             mock.patch.object(self.obj.TVS, "get_src_id", return_value=1), \
             mock.patch("context_ex.ren_eps") as re, \
             mock.patch("context_ex.VideoLib") as vl:
            result = self.obj.mnu_brwsren()
        self.assertEqual(result, TAG_MNU_BRWSREN)
        re.assert_not_called()
        vl.return_value.remove_episode.assert_not_called()
        self.assertFalse(self.obj.use_changer)


class TestTvsrenEmptyInput(BatchAPlgMainCase):
    """dlg_in cancel ('') must not attempt rename."""

    def test_empty_name_returns_without_rename(self):
        self.dialog_return("input", "")
        with mock.patch("context_ex.get_all_tvs", return_value=(["A"], ["/a"])), \
             mock.patch("context_ex.sub_menue", return_value="/a"), \
             mock.patch.object(self.obj, "set_tvs"), \
             mock.patch("context_ex.rename_tvs") as rn:
            result = self.obj.mnu_tvsren()
        self.assertEqual(result, TAG_MNU_TVSMAN)
        rn.assert_not_called()
        self.assertFalse(self.obj.use_changer)


class TestSyncAfterAChange(BatchAPlgMainCase):
    """A change asks for a sync; the runaway per-change run is gone.

    A series is added season by season: a run after every season took the
    cloud lock ten times, and the next add kept meeting the lock of the
    previous run.  With the service running, the completed action only leaves
    a request in the profile and the service's sync action answers it once,
    after the library has been quiet.  Without the service nobody would answer
    it, so the run stays in this process - and it still does not block the
    caller.
    """

    def test_a_change_asks_the_service_for_one_run(self):
        self.obj.dbx = mock.Mock()
        self.obj.use_changer = True
        self.obj.sync_alred = False
        self.set_setting('usesrv', True)
        self.set_setting('usesync', True)
        self.set_setting('autosync', True)
        with mock.patch.object(self.obj, 'lockal_changes_now',
                               return_value=True), \
             mock.patch.object(self.obj.dbx, 'is_authorize',
                               return_value=True), \
             mock.patch.object(self.obj, '_sync_in_background') as bg, \
             mock.patch('context_ex.DOS.file', return_value=Empty) as write:
            self.obj.changer(Empty, TAG_MNU_CANCEL)
        bg.assert_not_called()
        write.assert_called_once()
        self.assertEqual(write.call_args[0][0], TAG_PAR_SYNCREQ_FILE)

    def test_a_change_with_the_timer_off_runs_the_sync_in_a_thread(self):
        # autosync off: the service never runs the sync action, so a marker
        # would wait for a manual run - the change path stays in this process
        self.obj.dbx = mock.Mock()
        self.obj.use_changer = True
        self.obj.sync_alred = False
        self.set_setting('usesrv', True)
        self.set_setting('usesync', True)
        self.set_setting('autosync', False)
        with mock.patch.object(self.obj, 'lockal_changes_now',
                               return_value=True), \
             mock.patch.object(self.obj.dbx, 'is_authorize',
                               return_value=True), \
             mock.patch.object(self.obj, '_sync_in_background') as bg, \
             mock.patch('context_ex.DOS.file') as write:
            self.obj.changer(Empty, TAG_MNU_CANCEL)
        bg.assert_called_once()
        write.assert_not_called()

    def test_a_change_without_the_service_runs_the_sync_in_a_thread(self):
        started = []

        class _Thread:
            def __init__(self, target=None, name=None, daemon=None):
                started.append(name)

            def start(self):
                return None

        self.obj.dbx = mock.Mock()
        self.obj.use_changer = True
        self.obj.sync_alred = False
        self.set_setting('usesrv', False)
        self.set_setting('usesync', True)
        self.set_setting('autosync', True)
        with mock.patch.object(self.obj, 'lockal_changes_now',
                               return_value=True), \
             mock.patch.object(self.obj.dbx, 'is_authorize',
                               return_value=True), \
             mock.patch('context_ex.threading.Thread', _Thread):
            self.obj.changer(Empty, TAG_MNU_CANCEL)
        self.assertEqual(started, ['atl-sync'])

    def test_a_request_that_cannot_be_written_still_runs_the_sync(self):
        self.obj.dbx = mock.Mock()
        self.obj.use_changer = True
        self.obj.sync_alred = False
        self.set_setting('usesrv', True)
        self.set_setting('usesync', True)
        self.set_setting('autosync', True)
        with mock.patch.object(self.obj, 'lockal_changes_now',
                               return_value=True), \
             mock.patch.object(self.obj.dbx, 'is_authorize',
                               return_value=True), \
             mock.patch.object(self.obj, '_sync_in_background') as bg, \
             mock.patch('context_ex.DOS.file', return_value=-1):
            self.obj.changer(Empty, TAG_MNU_CANCEL)
        bg.assert_called_once()


if __name__ == "__main__":
    unittest.main()
