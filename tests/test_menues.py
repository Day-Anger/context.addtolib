# tests/test_menues.py
"""Unit tests for resources/lib/kodi/menues.py (TagMenue, SimpleMenue, sub_menue)."""

from __future__ import annotations

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmcaddon
from resources.lib.constants import TAG_MNU_BACKMAIN
from resources.lib.kodi import menues


def _set_localized():
    # sub_menue translates names via tl(); register the tags used in tests
    xbmcaddon._set_localized({
        menues.TAG_MNU_QL: "]",
        menues.TAG_MNU_QR: "[",
        TAG_MNU_BACKMAIN: "Cancel",
    })


class TestSubMenue(helpers.AddonTestCase):
    def setUp(self):
        super().setUp()
        _set_localized()

    def test_multidef_computed_before_default_reorder(self):
        # Regression: multi_sel_def_list indices refer to the ORIGINAL
        # positions; computing multiDef after the default pop/insert mapped
        # them onto the shifted list -> wrong rows pre-marked in mnu_updman.
        names = ["A", "B", "C", "D"]
        vals = ["a", "b", "c", "d"]
        captured = {}

        import resources.lib.kodi.gui as GUI
        def fake_dlg_selmul(sargs, sel_mark, title=None, sel_def=None, reset_itm="", **kw):
            captured["names"] = list(sargs)
            captured["sel_def"] = list(sel_def or [])
            return []  # cancel
        orig = GUI.dlg_selmul
        GUI.dlg_selmul = fake_dlg_selmul
        try:
            menues.sub_menue(
                names, vals, default="c", multi_sel=True,
                multi_sel_def_list=[1, 3],  # original positions of B and D
            )
        finally:
            GUI.dlg_selmul = orig

        # default 'c' moved to defidx=0 -> displayed order: [C, A, B, D]
        self.assertEqual(captured["names"][0], "[C]")
        self.assertEqual(captured["names"][1:4], ["A", "B", "D"])
        # preselect must still reference B and D (original idx 1 and 3),
        # NOT A and D (shifted idx 1 and 3)
        self.assertEqual(captured["sel_def"], ["B", "D"])

    def test_submenue_does_not_mutate_caller_lists(self):
        # Regression: sub_menue must not alias the caller's
        # names list; the cancel append mutates it.
        names = ["A", "B"]
        vals = ["a", "b"]
        import resources.lib.kodi.gui as GUI
        orig = GUI.dlg_sel
        GUI.dlg_sel = lambda *a, **k: -1  # cancel
        try:
            menues.sub_menue(names, vals)
        finally:
            GUI.dlg_sel = orig
        self.assertEqual(names, ["A", "B"])  # untouched

    def test_simplemenue_does_not_mutate_caller_names(self):
        names = ["A", "B"]
        m = menues.SimpleMenue(
            mnu_names=names, mnu_vals=["a", "b"],
            cancel_name="X", cancel_val="x",
        )
        import resources.lib.kodi.gui as GUI
        orig = GUI.dlg_sel
        GUI.dlg_sel = lambda *a, **k: -1
        try:
            m.show()
        finally:
            GUI.dlg_sel = orig
        self.assertEqual(names, ["A", "B"])  # no phantom Cancel appended


class TestTagMenue(helpers.AddonTestCase):
    """Characterization tests: page_limit counts ALL dialog rows
    (content + next/back/cancel), so a limit of 3 yields 1 content row
    per page — original behavior, kept as is."""

    def _make(self, items, page_limit=3):
        return menues.TagMenue(
            *items,
            cancel_tag="cancel", back_tag="back", next_tag="next",
            vis_cond=set(), page_limit=page_limit,
        )

    def test_pagination_single_page(self):
        # 1 item, limit 3: [item, cancel] fits one page
        m = self._make([{"pos": 1, "tag": "one", "hideCond": {}}])
        self.assertEqual(m._mnu_pages, [["one", "cancel"]])

    def test_pagination_multi_page(self):
        m = self._make([
            {"pos": i, "tag": f"t{i}", "hideCond": {}} for i in range(1, 8)
        ], page_limit=3)
        self.assertGreater(len(m._mnu_pages), 1)
        self.assertIn("cancel", m._mnu_pages[0])
        self.assertNotIn("cancel", m._mnu_pages[1])
        for page in m._mnu_pages[1:]:
            self.assertIn("back", page)
        # all 7 items distributed exactly once
        flat = [t for page in m._mnu_pages for t in page
                if t not in ("next", "back", "cancel")]
        self.assertEqual(sorted(flat), [f"t{i}" for i in range(1, 8)])

    def test_pagination_empty_menu(self):
        m = self._make([])
        self.assertEqual(m._mnu_pages, [])
        # show() on empty menu returns cancel
        page, result = m.show()
        self.assertEqual(result, "cancel")

    def test_hidecond_filters_items(self):
        # hideCond semantics (original): the item is HIDDEN when vis_cond
        # contains any (or, for tuples, all) of its condition tokens;
        # {} = never hidden. OR-logic per token, AND inside tuples.
        m2 = menues.TagMenue(
            {"pos": 1, "tag": "always", "hideCond": {}},
            {"pos": 2, "tag": "hidden-one", "hideCond": {"yes"}},
            {"pos": 3, "tag": "shown", "hideCond": {"no"}},
            cancel_tag="cancel", back_tag="back", next_tag="next",
            vis_cond={"yes"}, page_limit=3,
        )
        flat = [t for page in m2._mnu_pages for t in page]
        self.assertIn("always", flat)
        self.assertIn("shown", flat)
        self.assertNotIn("hidden-one", flat)

    def _make_ref(self, n_normal, refpage, page_limit=8):
        items = [{"pos": i, "tag": f"t{i}", "hideCond": {}}
                 for i in range(3, 3 + n_normal)]
        items.append({"pos": 1, "tag": "help", "hideCond": {}, "refPage": refpage})
        items.append({"pos": 2, "tag": "set", "hideCond": {}, "refPage": refpage})
        return menues.TagMenue(
            *items,
            cancel_tag="cancel", back_tag="back", next_tag="next",
            vis_cond=set(), page_limit=page_limit,
        )

    def test_fit_with_ref_stays_single_page(self):
        # 5 normal + 2 ref = 7 content slots of 7: one page, pair intact,
        # regardless of refPage (splitting the pair would be wrong)
        m = self._make_ref(5, refpage=1)
        self.assertEqual(m._mnu_pages,
                         [["t3", "t4", "t5", "t6", "t7",
                           "help", "set", "cancel"]])

    def test_ref_pair_stays_atomic_on_overflow(self):
        # 6 normal + 2 ref, refPage 1: help must not leak onto page 0
        # while set spills alone onto page 1 (the reported split)
        m = self._make_ref(6, refpage=1)
        self.assertEqual(len(m._mnu_pages), 2)
        holders = [i for i, page in enumerate(m._mnu_pages)
                   for t in ("help", "set") if t in page]
        self.assertEqual(holders, [1, 1])
        self.assertIn("next", m._mnu_pages[0])
        self.assertIn("back", m._mnu_pages[1])

    def test_ref_only_menu_shows_single_page(self):
        # degenerate: no normal items at all - the pair must still show
        # (an empty page list would hide both items)
        m = self._make_ref(0, refpage=1)
        self.assertEqual(m._mnu_pages, [["help", "set", "cancel"]])
