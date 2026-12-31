# tests/test_batch_z.py
"""Batch Z: N-73 (get_title_f alias deduplication), N-248 (SimpleMenue.show idempotency),
N-126 (Comps '' sentinel), N-78 (setResolvedUrl HANDLE guard), M-24 (is_wait abort).

Run with:  python tests/run_all.py
"""

from __future__ import annotations

import os
from types import SimpleNamespace
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmc
import xbmcaddon

import li
from resources.lib import common
from resources.lib.constants import (
    TAG_ERR_OK,
    TAG_PAR_TVSPACK_FILE,
    TAG_PAR_TVSPACK_SSEP,
    TAG_TTL_NM,
)
from resources.lib.kodi import menues
from resources.lib.kodi.addon import CAddon
from resources.lib.kodi.comps import Comps
from resources.lib.models import li2_ as LI2
from resources.lib.models import call
from resources.lib.models import ctvsobj as CTVS
from resources.lib.repositories import dos as DOS
from resources.lib.services import srv
from resources.lib.utils import tools
import lfm_service
import resources.lib.kodi.gui as GUI
import xbmcgui


class BatchZTitleAliasCase(helpers.AddonTestCase):
    def test_li_get_title_f_matches_get_title(self):
        xbmc._infolabels["Container.CurrentItem"] = "0"
        xbmc._infolabels["ListitemNoWrap(0).Label"] = "Show"
        self.assertEqual(li.get_title_f(), "Show")
        self.assertEqual(li.get_title_f(), li.get_title())

    def test_li2_get_title_f_matches_get_title(self):
        xbmc._infolabels["Container.CurrentItem"] = "0"
        xbmc._infolabels["ListitemNoWrap(0).Label"] = "Show"
        self.assertEqual(LI2.get_title_f(), "Show")
        self.assertEqual(LI2.get_title_f(), LI2.get_title())


class BatchZShowIdempotentCase(helpers.AddonTestCase):
    def test_show_twice_no_cancel_duplication(self):
        seen = []

        def fake_dlg_sel(names, *rest):
            seen.append(list(names))
            return 0

        orig = GUI.dlg_sel
        GUI.dlg_sel = fake_dlg_sel
        try:
            m = menues.SimpleMenue(["A", "B"], ["a", "b"], "Cancel", -1)
            first = m.show()
            second = m.show()
        finally:
            GUI.dlg_sel = orig
        self.assertEqual(first, "a")
        self.assertEqual(second, "a")
        self.assertEqual(seen[0], seen[1])
        self.assertEqual(len(seen[0]), 3)  # A, B + single Cancel
        self.assertEqual(m._mnu_vals, ["a", "b"])  # instance lists untouched
        self.assertEqual(m._mnu_names, ["A", "B"])

    def test_show_twice_multi_no_cancel_duplication(self):
        seen = []

        def fake_dlg_selmul(sargs, sel_mark, title=None, sel_def=None, reset_itm="", **kw):
            seen.append(list(sargs))
            return [0]

        orig = GUI.dlg_selmul
        GUI.dlg_selmul = fake_dlg_selmul
        try:
            m = menues.SimpleMenue(
                ["A", "B"], ["a", "b"], "Cancel", -1, mnu_multi_sel=True,
            )
            first = m.show()
            second = m.show()
        finally:
            GUI.dlg_selmul = orig
        self.assertEqual(first, ["a"])
        self.assertEqual(second, ["a"])
        self.assertEqual(seen[0], seen[1])
        self.assertEqual(len(seen[0]), 3)


class BatchZCompsSentinelCase(helpers.AddonTestCase):
    def test_empty_string_sets_not_gets(self):
        c = Comps()
        c("a")
        self.assertEqual(c(), "a")
        self.assertIsNone(c(""))  # '' is a value, not the "get" spelling
        self.assertEqual(c(), "")

    def test_no_arg_still_gets(self):
        c = Comps("x")
        self.assertEqual(c(), "x")


class BatchZHANDLEGuardCase(helpers.AddonTestCase):
    def test_simplerun_skips_resolve_on_invalid_handle(self):
        with mock.patch.object(call, "HANDLE", -1), \
                mock.patch.object(call.xbmcplugin, "setResolvedUrl") as resolve, \
                mock.patch.object(call.GUI, "msg"):
            call.simplerun("plugin://x")
        resolve.assert_not_called()

    def test_simplerun_resolves_on_valid_handle(self):
        with mock.patch.object(call, "HANDLE", 1), \
                mock.patch.object(call.xbmcplugin, "setResolvedUrl") as resolve, \
                mock.patch.object(call.GUI, "msg"):
            call.simplerun("plugin://x")
        resolve.assert_called_once()


class BatchZIsWaitAbortCase(helpers.AddonTestCase):
    def test_abort_returns_false_immediately(self):
        def fnc():
            return "a"

        with mock.patch.object(xbmc.Monitor, "abortRequested", return_value=True):
            self.assertFalse(tools.is_wait("a", fnc, 100))

    def test_ready_returns_true(self):
        def fnc():
            return "b"

        with mock.patch.object(xbmc.Monitor, "abortRequested", return_value=False):
            self.assertTrue(tools.is_wait("a", fnc, 100))

    def test_timeout_returns_false_without_sleep(self):
        def fnc():
            return "a"

        with mock.patch.object(xbmc.Monitor, "abortRequested", return_value=False), \
                mock.patch("time.sleep") as slp:
            self.assertFalse(tools.is_wait("a", fnc, -1))
        slp.assert_not_called()


class BatchZPreselectCase(helpers.AddonTestCase):
    def test_native_select_receives_itm_pos(self):
        self.set_setting("useskins", "false")
        self.dialog_return("select", 2)
        pos = GUI.dlg_sel(["a", "b", "c"], title="t", itm_pos=2)
        self.assertEqual(pos, 2)
        last = [c for c in xbmcgui.dialog_calls if c[0] == "Dialog.select"][-1]
        self.assertEqual(last[4], 2)  # preselect forwarded to native dialog


class BatchZCopyflsCase(helpers.AddonTestCase):
    def test_partial_failure_returns_false_keeps_failed(self):
        with mock.patch.object(DOS, "listdir", return_value=([], ["a", "b"])), \
                mock.patch.object(DOS, "copyf", side_effect=[True, False]), \
                mock.patch.object(DOS, "delf") as delf, \
                mock.patch.object(DOS, "rmdir", return_value=True):
            self.assertIs(DOS.copyfls("src", "dst", move=True), False)
        delf.assert_called_once_with(DOS.join("src", "a"))

    def test_full_success_returns_true(self):
        with mock.patch.object(DOS, "listdir", return_value=([], ["a", "b"])), \
                mock.patch.object(DOS, "copyf", side_effect=[True, True]), \
                mock.patch.object(DOS, "delf") as delf, \
                mock.patch.object(DOS, "rmdir", return_value=True) as rmdir:
            self.assertIs(DOS.copyfls("src", "dst", move=True), True)
        self.assertEqual(delf.call_count, 2)
        rmdir.assert_called_once_with("src")


class BatchZBadPrefixCase(helpers.AddonTestCase):
    def test_add_mov_bad_prefix_falls_back_to_plain_link(self):
        items = SimpleNamespace(vid_is_folder=False, vid_curr="My Movie", vid_link="plugin://movie")
        result = common.add_mov(items, "My Movie", "plugin://broken")
        self.assertEqual(result, TAG_ERR_OK)
        strm_path = os.path.join(self.profile, "LIB", "Movies", "my.movie.strm")
        with open(strm_path, encoding="utf-8") as f:
            self.assertEqual(f.read(), "plugin://movie")

    def test_os_create_strm_bad_prefix_falls_back_to_plain_link(self):
        sub = os.path.join(self.profile, "epstest")
        os.makedirs(sub, exist_ok=True)
        CTVS.TVS._os_create_strm(None, "e01", sub, "plugin://ep", False, "prefix-without-placeholder")
        with open(os.path.join(sub, "e01.strm"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "plugin://ep")


class BatchZLazyAdnnameCase(helpers.AddonTestCase):
    def test_get_adnname_formats_current_translation(self):
        xbmcaddon._set_localized({TAG_TTL_NM: "Add to %s"})
        import context_ex

        self.assertEqual(srv.get_adnname(), "Add to %s" % context_ex.addon.name)
        self.assertEqual(lfm_service.get_adnname(), "Add to %s" % context_ex.addon.name)


class BatchZDetvidextCase(helpers.AddonTestCase):
    def test_init_respects_detvidext_setting(self):
        # The setting is read when the entry point runs, not when the module is
        # imported: importing a library module must not need the addon to be
        # registered.
        import resources.lib.services.ctx as ctxmod

        self.set_setting("detvidext", False)
        ctxmod.init()
        self.assertFalse(li.DETVIDEXT)

        self.set_setting("detvidext", True)
        ctxmod.init()
        self.assertTrue(li.DETVIDEXT)


class BatchZJsivalCase(helpers.AddonTestCase):
    def test_jsival_scales_integer_hundredths(self):
        self.set_setting("jsival", 250)
        self.assertEqual(CAddon().JSIVAL, 2.5)


class BatchZDetvidextFallbackCase(helpers.AddonTestCase):
    def test_broken_settings_fall_back_to_default_true(self):
        import resources.lib.services.ctx as ctxmod

        with mock.patch.object(xbmcaddon.Settings, "getBool", side_effect=TypeError("boom")):
            ctxmod.init()  # must not raise - the run depends on it
        self.assertTrue(li.DETVIDEXT)
        ctxmod.init()
        self.assertTrue(li.DETVIDEXT)


class BatchZSettingsHealCase(helpers.AddonTestCase):
    def _init_ctx(self):
        import resources.lib.services.ctx as ctxmod

        ctxmod.init()
        return ctxmod

    def test_blank_settings_file_removed(self):
        sp = os.path.join(self.profile, "settings.xml")
        os.makedirs(os.path.dirname(sp), exist_ok=True)
        with open(sp, "wb") as f:
            f.write(b"   \n  ")
        self._init_ctx()
        self.assertFalse(os.path.exists(sp))

    def test_healthy_settings_file_kept(self):
        sp = os.path.join(self.profile, "settings.xml")
        os.makedirs(os.path.dirname(sp), exist_ok=True)
        with open(sp, "wb") as f:
            f.write(b'<settings><setting id="x">y</setting></settings>')
        self._init_ctx()
        with open(sp, "rb") as f:
            self.assertTrue(f.read().strip())


class BatchZRefPageCase(helpers.AddonTestCase):
    def _make(self, items, page_limit=10):
        return menues.TagMenue(
            *items,
            cancel_tag="cancel", back_tag="back", next_tag="next",
            vis_cond=set(), page_limit=page_limit,
        )

    def test_refpage_item_never_pos_sorted_first(self):
        # 'refPage' (camelCase) is the TagMenue contract key: a ref item
        # waits for its page (or the overflow tail), it never joins the
        # pos-sorted normal flow - even with the smallest pos
        m = self._make([
            {"pos": 0, "tag": "ref", "hideCond": {}, "refPage": 5},
            {"pos": 1, "tag": "one", "hideCond": {}},
        ])
        self.assertEqual(m._mnu_pages, [["one", "ref", "cancel"]])

    def test_refpage_item_lands_on_its_page(self):
        m = self._make([
            {"pos": 0, "tag": "ref", "hideCond": {}, "refPage": 0},
            {"pos": 1, "tag": "one", "hideCond": {}},
        ])
        self.assertEqual(m._mnu_pages[0], ["one", "ref", "cancel"])


class BatchZSepInjectionCase(helpers.AddonTestCase):
    def _make_tvs(self, name="Show"):
        path = os.path.join(self.profile, "LIB", "TV Shows", name)
        os.makedirs(path, exist_ok=True)
        return CTVS.TVS(TAG_PAR_TVSPACK_FILE, path, False)

    def test_append_source_strips_pack_markers(self):
        tvs = self._make_tvs()
        tvs.append_source("Evil" + TAG_PAR_TVSPACK_SSEP + "Name", "plugin://evil")
        self.assertEqual(tvs._sources[0]["src_name"], "EvilName")

    def test_rename_strips_pack_markers(self):
        tvs = self._make_tvs()
        tvs.append_source("Src", "plugin://src")
        tvs.rensource("Src", "New" + TAG_PAR_TVSPACK_SSEP + "Name")
        self.assertEqual(tvs._sources[0]["src_name"], "NewName")

    def test_pack_roundtrip_survives_markers(self):
        tvs = self._make_tvs()
        src_id = tvs.append_source("Evil" + TAG_PAR_TVSPACK_SSEP + "Name", "plugin://evil")
        tvs.append_episode("Ep1", "Show s01e01", "plugin://e1", src_id, season="01")
        tvs.dexport()
        reloaded = CTVS.TVS(
            TAG_PAR_TVSPACK_FILE,
            os.path.join(self.profile, "LIB", "TV Shows", "Show"),
            True,
        )
        self.assertEqual(len(reloaded._sources), 1)
        self.assertEqual(reloaded._sources[0]["src_name"], "EvilName")
        self.assertEqual(reloaded.get_eps_count(), 1)


class BatchZStarterDumpCase(helpers.AddonTestCase):
    def test_starter_keeps_fresh_dump(self):
        import context_ex

        dump = os.path.join(self.profile, lfm_service.ITD_FILE)
        with open(dump, "w") as f:
            f.write("x")

        def consume_then_rewrite(*args, **kwargs):
            with open(dump, "w") as f:
                f.write("fresh-dump-content")

        with mock.patch.object(context_ex, "PlgMain", side_effect=consume_then_rewrite):
            lfm_service.starter()
        with open(dump, encoding="utf-8") as f:
            self.assertEqual(f.read(), "fresh-dump-content")

    def test_starter_consumed_dump_needs_no_delete(self):
        import context_ex

        dump = os.path.join(self.profile, lfm_service.ITD_FILE)
        with open(dump, "w") as f:
            f.write("x")

        def consume(*args, **kwargs):
            os.remove(dump)

        with mock.patch.object(context_ex, "PlgMain", side_effect=consume):
            lfm_service.starter()  # must not raise on the vanished dump
        self.assertFalse(os.path.exists(dump))


class BatchZMenuDataCase(helpers.AddonTestCase):
    """Main-menu content data (PlgMain._main_menu_items): order and gates.

    Reads the real prod data (not a copy): if a hideCond gate or a pos
    regresses, these fail.
    """

    def _items(self):
        import context_ex

        return context_ex.PlgMain._main_menu_items()

    def _by_tag(self, tag):
        return next(i for i in self._items() if i["tag"] == tag)

    def _poss(self):
        return {i["tag"]: i["pos"] for i in self._items() if "refPage" not in i}

    def test_no_duplicate_pos(self):
        poss = [i["pos"] for i in self._items() if "refPage" not in i]
        self.assertEqual(len(poss), len(set(poss)))

    def test_deletes_last(self):
        import context_ex

        poss = self._poss()
        self.assertGreater(poss[context_ex.TAG_MNU_DELTVS], poss[context_ex.TAG_MNU_TVSMAN])
        self.assertGreater(poss[context_ex.TAG_MNU_DELMOV], poss[context_ex.TAG_MNU_DELTVS])

    def test_flow_order_add_then_manage_then_global(self):
        import context_ex

        poss = self._poss()
        cx = context_ex
        self.assertLess(poss[cx.TAG_MNU_TVS], poss[cx.TAG_MNU_MOV])  # season first
        self.assertLess(poss[cx.TAG_MNU_OPEN], poss[cx.TAG_MNU_CHKNEW])
        self.assertLess(poss[cx.TAG_MNU_CHKNEW], poss[cx.TAG_MNU_SRCMAN])
        mgmt = max(poss[cx.TAG_MNU_SRCMAN], poss[cx.TAG_MNU_UPDMAN], poss[cx.TAG_MNU_TVSMAN])
        glob = min(poss[cx.TAG_MNU_CHKNEWGL], poss[cx.TAG_MNU_VIDLIBU], poss[cx.TAG_MNU_DBSYNC])
        self.assertLess(mgmt, glob)

    def test_cross_type_gates_vid_local_only(self):
        import context_ex

        cx = context_ex
        mov = self._by_tag(cx.TAG_MNU_MOV)
        self.assertIn((cx.TAG_CON_VID, cx.TAG_CND_NOTISMOV), mov["hideCond"])
        self.assertNotIn(cx.TAG_CND_NOTISMOV, mov["hideCond"])  # EXT keeps the choice
        deltvs = self._by_tag(cx.TAG_MNU_DELTVS)
        self.assertIn((cx.TAG_CON_VID, cx.TAG_CND_ISMOV), deltvs["hideCond"])
        self.assertNotIn(cx.TAG_CON_EXT, deltvs["hideCond"])
        self.assertEqual(self._by_tag(cx.TAG_MNU_PBTYPES)["hideCond"], {})

    def test_srcman_hidden_at_notfound_all_containers(self):
        import context_ex

        cx = context_ex
        srcman = self._by_tag(cx.TAG_MNU_SRCMAN)
        # dead entry at NOTFOUND in every container: all SRCMAN sub-items
        # are hidden at NOTFOUND, so the menu would open empty
        self.assertIn(cx.TAG_CND_NOTFOUND, srcman["hideCond"])
        # VID/LOCAL gates kept (redundant with NOTFOUND but part of the contract)
        self.assertIn((cx.TAG_CON_VID, cx.TAG_CND_NOTFOUND), srcman["hideCond"])
        self.assertIn((cx.TAG_CON_LOCAL, cx.TAG_CND_NOTFOUND), srcman["hideCond"])

    def test_refpage_follows_setpage(self):
        self.set_setting("setpage", 3)
        refs = [i for i in self._items() if "refPage" in i]
        self.assertTrue(refs)
        self.assertTrue(all(i["refPage"] == 2 for i in refs))
