# tests/test_model_contract_batch.py
"""Regression tests for bounded model contracts (F13/F15)."""
from __future__ import annotations

from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmcgui

from resources.lib.constants import (
    FWrite,
    NewLine,
    TAG_ERR_INCPBTYPE,
    TAG_PAR_TVSPACK_LSEP,
    TAG_PAR_TVSPACK_SSEP,
)
from resources.lib.kodi.progress import CProgress
from resources.lib.models import call
from resources.lib.repositories import dos as DOS


class PlayersTableContractCase(helpers.AddonTestCase):
    def test_setter_rejects_out_of_range_playback_type(self):
        table = call.PlayersTable()
        for value in (0, -1, 99, "abc"):
            result = table.set_p_type("plugin://video.test/", value)
            self.assertEqual(result, TAG_ERR_INCPBTYPE)
        self.assertEqual(table.p_table, [])

    def test_load_drops_out_of_range_playback_types(self):
        probe = call.PlayersTable()
        sep1 = TAG_PAR_TVSPACK_LSEP
        sep2 = TAG_PAR_TVSPACK_SSEP + NewLine
        raw = sep2.join([
            "plugin://zero/" + sep1 + "0",
            "plugin://negative/" + sep1 + "-1",
            "plugin://large/" + sep1 + "99",
            "plugin://valid/" + sep1 + "2",
        ])
        DOS.file(probe._file_name, probe._path, raw, FWrite)

        table = call.PlayersTable("plugin://valid/show")
        self.assertEqual(table.p_table, [["plugin://valid/", "2"]])
        self.assertEqual(table.get_p_type(), 2)

    def test_failed_table_save_rolls_back_in_memory_change(self):
        table = call.PlayersTable()
        with mock.patch.object(DOS, "file", return_value=-1):
            result = table.set_p_type("plugin://video.test/", 3)
        self.assertEqual(result, -1)
        self.assertEqual(table.p_table, [])


class ProgressLifecycleCase(helpers.AddonTestCase):
    def test_hidden_progress_destructor_does_not_close_uncreated_dialog(self):
        progress = CProgress(1, bg=True)
        progress.__del__()
        self.assertFalse(
            any(call[0] == "DialogProgressBG.close" for call in xbmcgui.dialog_calls)
        )

    def test_shown_progress_destructor_closes_dialog(self):
        progress = CProgress(1, bg=True)
        progress.show("Title")
        progress.__del__()
        self.assertTrue(
            any(call[0] == "DialogProgressBG.close" for call in xbmcgui.dialog_calls)
        )


if __name__ == "__main__":
    import unittest

    unittest.main()
