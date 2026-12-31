# tests/test_batch_s.py
"""Regression tests for Batch-S (menu-flow fixes + emgr/pagination guards).

Run with:  python tests/run_all.py
"""

from __future__ import annotations

import unittest
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import context_ex
from resources.lib.common import EmgrControl
from resources.lib.constants import (
    TAG_MNU_TVSMAN,
    TAG_PAR_LAACTT,
    TAG_PAR_TVSPACK_LSEP,
)
from resources.lib.kodi import menues
from resources.lib.kodi.un import addon
import resources.lib.repositories.dos as DOS


class BatchSJoinCancelCase(helpers.AddonTestCase):
    """multi_sel cancel stays silent instead of a false NOTOJOIN error."""

    def test_cancel_returns_without_error(self):
        obj = mock.Mock()
        obj.TVS.lib_path = "/x"
        with mock.patch("context_ex.get_all_tvs",
                        return_value=(["a"], ["/a"])), \
             mock.patch("context_ex.sub_menue", return_value=[]), \
             mock.patch("context_ex.errord") as m_err:
            result = context_ex.PlgMain.mnu_join(obj)
        self.assertEqual(result, TAG_MNU_TVSMAN)
        m_err.assert_not_called()


class BatchSEmgrCorruptCase(helpers.AddonTestCase):
    """corrupt laactt time degrades to 'no recent run' instead of ValueError."""

    def _write(self, text):
        import os
        os.makedirs(addon.profile, exist_ok=True)
        DOS.file(TAG_PAR_LAACTT, addon.profile, text, f_rew=True)

    def test_corrupt_time_returns_false(self):
        self._write("7" + TAG_PAR_TVSPACK_LSEP + "not-a-time")
        self.assertFalse(EmgrControl().is_emgr_exit(7, 60.0))

    def test_fresh_record_returns_true(self):
        EmgrControl().set_laactt(7)
        self.assertTrue(EmgrControl().is_emgr_exit(7, 3600.0))


class BatchSPageLimitZeroCase(helpers.AddonTestCase):
    """page_limit=0 terminates instead of hanging the pagination loop."""

    def test_zero_page_limit_paginates(self):
        m = menues.TagMenue(
            {"pos": 1, "tag": 30001, "hideCond": {}},
            cancel_tag=30002, back_tag=30003, next_tag=30004,
            vis_cond=set(), page_limit=0,
        )
        self.assertGreaterEqual(len(m._mnu_pages), 1)


if __name__ == "__main__":
    unittest.main()
