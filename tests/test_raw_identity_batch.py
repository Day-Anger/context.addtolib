# tests/test_raw_identity_batch.py
"""Regression tests for source-scoped raw episode identity (F12)."""
from __future__ import annotations

import os
from types import SimpleNamespace
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib.constants import TAG_MNU_CANCEL, TAG_PAR_TVSPACK_FILE
from resources.lib.models import ctvsobj as CTVS
import context_ex


class RawIdentityCase(helpers.AddonTestCase):
    def test_same_label_from_different_sources_is_retained(self):
        path = os.path.join(self.profile, "LIB", "TV Shows", "Show")
        os.makedirs(path, exist_ok=True)
        tvs = CTVS.TVS(TAG_PAR_TVSPACK_FILE, path, False)

        self.assertEqual(tvs.os_addraw("plugin://source-a", ["Same episode"]), 0)
        self.assertEqual(tvs.os_addraw("plugin://source-b", ["Same episode"]), 0)

        self.assertEqual(
            tvs._rawlist,
            [
                ["plugin://source-a", "Same episode"],
                ["plugin://source-b", "Same episode"],
            ],
        )
        loaded = CTVS.TVS(TAG_PAR_TVSPACK_FILE, path, False)
        loaded.os_getraw()
        self.assertEqual(
            loaded.get_raw_eps_for_link("plugin://source-b"), ["Same episode"]
        )

    def test_rawadd_selection_is_scoped_to_current_source(self):
        items = SimpleNamespace(
            vid_c_path="plugin://source-b",
            vid_list_items_raw=[
                ["Same episode", "plugin://a"],
                ["New episode", "plugin://b"],
            ],
        )

        def setmanually(_selected):
            return None

        items.setmanually = setmanually
        obj = context_ex.PlgMain.__new__(context_ex.PlgMain)
        obj.items = items
        obj.TVS = mock.Mock(lib_name="Show", lib_path=self.profile)
        obj.TVS.get_raw_eps.return_value = ["Same episode"]
        obj.TVS.get_raw_eps_for_link.return_value = []
        obj.TVS.os_addraw.return_value = 0
        obj.use_changer = False
        obj.lib_update = mock.Mock()
        obj.mnu_tvsu = mock.Mock(return_value=TAG_MNU_CANCEL)

        with mock.patch("context_ex.sub_menue", return_value=[0, 1]) as menu:
            result = obj.mnu_rawadd(update=True)

        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertEqual(menu.call_args.kwargs["multi_sel_def_list"], [0, 1])
        obj.TVS.os_addraw.assert_called_once_with(
            "plugin://source-b", ["Same episode", "New episode"]
        )
        self.assertTrue(obj.use_changer)
