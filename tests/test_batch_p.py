# tests/test_batch_p.py
"""Regression tests for Batch-P (rename uniqueness, get_uniqname, empty-dialog guards).

Run with:  python tests/run_all.py
"""

from __future__ import annotations

import os
import unittest

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib.constants import TAG_PAR_TVSPACK_FILE
from resources.lib.kodi import gui as GUI
from resources.lib.models.ctvsobj import TVS
from resources.lib.utils.tools import get_uniqname


class _FakeControl:
    def __init__(self):
        self.items = []
        self.calls = []

    def setLabel(self, *args):
        self.calls.append(("setLabel",) + args)

    def addItems(self, items):
        self.items = list(items)

    def setVisible(self, *args):
        self.calls.append(("setVisible",) + args)

    def size(self):
        return len(self.items)

    def selectItem(self, pos):
        self.calls.append(("selectItem", pos))

    def getSelectedPosition(self):
        return 0


class _FakeXml:
    def __init__(self):
        self.controls = {}
        self.calls = []

    def getControl(self, cid):
        if cid not in self.controls:
            self.controls[cid] = _FakeControl()
        return self.controls[cid]

    def setFocusId(self, cid):
        self.calls.append(("setFocusId", cid))

    def re_action(self, action):
        self.calls.append(("re_action", action))


class _FakeAction:
    def __init__(self, cid):
        self._cid = cid

    def getId(self):
        return self._cid


def _selects(xml):
    ctrl = xml.controls.get(200)
    if ctrl is None:
        return []
    return [c for c in ctrl.calls if c[0] == "selectItem"]


class BatchPRenameUniqCase(helpers.AddonTestCase):
    """rename keeps the append_* uniqueness invariant."""

    def _make_tvs(self, name="Show"):
        return TVS(TAG_PAR_TVSPACK_FILE,
                   os.path.join(self.profile, "LIB", "TV Shows", name), False)

    def test_rensource_onto_taken_name_suffixes(self):
        tvs = self._make_tvs()
        tvs.append_source("A", "a")
        tvs.append_source("B", "b")
        tvs.rensource("A", "B")
        self.assertEqual(
            sorted(s["src_name"] for s in tvs._sources), ["B", "B - 1"])

    def test_rensource_noop_keeps_name(self):
        tvs = self._make_tvs()
        tvs.append_source("A", "a")
        tvs.rensource("A", "A")
        self.assertEqual([s["src_name"] for s in tvs._sources], ["A"])

    def test_renfsource_onto_taken_name_suffixes(self):
        tvs = self._make_tvs()
        tvs.append_fsource("F", "fl1", 0)
        tvs.append_fsource("G", "fl2", 0)
        tvs.renfsource("F", "G")
        self.assertEqual(
            sorted(f["fsrc_name"] for f in tvs._folsources), ["G", "G - 1"])

    def test_renfsource_noop_keeps_name(self):
        tvs = self._make_tvs()
        tvs.append_fsource("F", "fl1", 0)
        tvs.renfsource("F", "F")
        self.assertEqual([f["fsrc_name"] for f in tvs._folsources], ["F"])


class BatchPUniqnameCase(helpers.AddonTestCase):
    """set-based rewrite keeps exact get_uniqname semantics."""

    def test_free_name_passes_through(self):
        self.assertEqual(get_uniqname("x", ["a", "b"]), "x")

    def test_empty_seq_passes_through(self):
        self.assertEqual(get_uniqname("a", []), "a")

    def test_single_collision_suffixes(self):
        self.assertEqual(get_uniqname("a", ["a"]), "a - 1")

    def test_double_collision_skips_taken(self):
        self.assertEqual(get_uniqname("a", ["a", "a - 1"]), "a - 2")


class BatchPEmptyDialogCase(helpers.AddonTestCase):
    """no selectItem(-1) on empty custom-dialog controls."""

    def test_sub_oninit_empty_selects_nothing(self):
        dlg = GUI.DlgSelXSub("cap", [])
        xml = _FakeXml()
        dlg.onInit(xml)
        self.assertEqual(_selects(xml), [])

    def test_sub_oninit_nonempty_still_selects(self):
          dlg = GUI.DlgSelXSub("cap", ["a", "b"])
          xml = _FakeXml()
          dlg.onInit(xml)
          # selectItem() is 0-based: the cursor starts on the FIRST entry.
          # The old "+1" started on the second one, so a one-item list
          # (a show with a single source) began with the cancel entry
          # selected and OK did nothing.
          self.assertEqual(_selects(xml), [("selectItem", 0)])

    def test_sub_oninit_clamps_the_position(self):
          for pos, expect in ((0, 0), (1, 1), (5, 1), (-1, 0)):
              dlg = GUI.DlgSelXSub("cap", ["a", "b"])
              dlg.set_itm_pos = pos
              xml = _FakeXml()
              dlg.onInit(xml)
              self.assertEqual(_selects(xml), [("selectItem", expect)])

    def test_selx_onaction_empty_nav_keys_select_nothing(self):
        for nav in (1, 2):
            dlg = GUI.DlgSelX("m", "c", [])
            xml = _FakeXml()
            dlg.onAction(_FakeAction(nav), xml)
            self.assertEqual(_selects(xml), [])

    def test_selx_onaction_nonempty_nav_keys_work(self):
        dlg = GUI.DlgSelX("m", "c", ["a", "b"])
        xml = _FakeXml()
        xml.getControl(200).addItems(["a", "b"])
        dlg.onAction(_FakeAction(1), xml)
        self.assertEqual(_selects(xml), [("selectItem", 0)])
        xml2 = _FakeXml()
        xml2.getControl(200).addItems(["a", "b"])
        dlg.onAction(_FakeAction(2), xml2)
        self.assertEqual(_selects(xml2), [("selectItem", 1)])

    def test_selsub_onaction_empty_nav_r_selects_nothing(self):
        dlg = GUI.DlgSelXSub("cap", [])
        xml = _FakeXml()
        dlg.onAction(_FakeAction(2), xml)
        self.assertEqual(_selects(xml), [])


if __name__ == "__main__":
    unittest.main()
