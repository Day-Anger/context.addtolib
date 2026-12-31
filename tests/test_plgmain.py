# tests/test_plgmain.py
"""Unit tests for context_ex.PlgMain (main-path coverage).

Covers the PlgMain orchestration layer:

- ``started()`` — double-run lock lifecycle (create / block / confirm-unlock /
  action bypass / unlock-delete).
- ``check_exilib()`` — library existence gating (missing lib → settings /
  error, ``TAG_ACT_LPRESET`` bypass).
- ``do_action()`` dispatch with explicit actions (donothing / stopsrv /
  startsrv) — exercises the real ``TagMenue`` construction and the
  ``elif action: self.result = action`` path.
- ``mnu_delmov`` / ``mnu_deltvs`` / ``mnu_pbtypes`` / ``mnu_open`` /
  ``mnu_tvsu`` — the simple menu handlers.
- ``__init__`` full lifecycle — lock → checks → menu loop (cancel) →
  unlock → object cleanup, with the menu and dbx mocked.

``PlgMain`` instances are built via ``__new__`` (no ``__init__``) so the
``CAltDTmpl`` base constructor (a real ``WindowXMLDialog``) never runs.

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
import xbmcgui

import context_ex
import resources.lib.repositories.dos as DOS
from resources.lib.utils import tools
from resources.lib.common import CSRC
from resources.lib.constants import (
    Empty,
    TAG_ACT_AUTOBACKUP,
    TAG_ACT_DONOTHING,
    TAG_ACT_LPRESET,
    TAG_ACT_SHADOWUPD,
    TAG_ACT_STARTSRV,
    TAG_ACT_STOPSRV,
    TAG_ACT_SYNC,
    TAG_ACT_WATCHSYNC,
    TAG_CFR_DEFNM,
    TAG_CFR_EXCLPLUG,
    TAG_CFR_REMSRC,
    TAG_CFR_RESTBACK,
    TAG_CON_VID,
    TAG_DLG_CURRTVS,
    TAG_DLG_EXCLADDON,
    TAG_DLG_PBTREM,
    TAG_DLG_RENM,
    TAG_ERR_DBXISLOCK,
    TAG_ERR_INCINPUT,
    TAG_ERR_NONAME,
    TAG_ERR_OK,
    TAG_ERR_OK_MTVSDEL,
    TAG_MNU_ADDEXIST,
    TAG_MNU_ADDNEW,
    TAG_MNU_ADVADD,
    TAG_MNU_BACKMAIN,
    TAG_MNU_BRWSREN,
    TAG_MNU_CANCEL,
    TAG_MNU_CHKNEW,
    TAG_MNU_DEFNMMOV,
    TAG_MNU_NEW,
    TAG_MNU_NEWNMMOV,
    TAG_MNU_PBTYPES,
    TAG_MNU_RESTORE,
    TAG_MNU_SRCMAN,
    TAG_MNU_SRCREN,
    TAG_MNU_TVS,
    TAG_MNU_TVSMAN,
    TAG_MNU_TVSREN,
    TAG_PAR_SETDEF,
    TAG_PAR_STRARTF,
    TAG_TTL_BCKNM,
    TAG_TTL_BRWSREN,
    TAG_TTL_EXITVS,
    TAG_TTL_LOCKSY,
    TAG_TTL_NM,
    TAG_TTL_SVIDDB,
    TAG_TTL_SWS,
    TAG_TTL_SYNCAUTO,
    TAG_TTL_SYNCSENDCH,
    TAG_TTL_SYNCUNLOCK,
)
from resources.lib.kodi.un import LIB

xbmcaddon._set_localized({TAG_TTL_NM: "Add to %s"})

# srv.py / lfm_service.py compute ``adnname`` at import time via
# ``tl(TAG_TTL_NM) % addon.name`` — import them here (after _set_localized)
# so the module-level import does not hit the unlocalized mock.
import resources.lib.services.srv as srv  # noqa: E402


def _localize():
    """(Re)register localized strings — AddonTestCase.setUp resets them."""
    xbmcaddon._set_localized({
        TAG_TTL_NM: "Add to %s",
        TAG_ERR_OK_MTVSDEL: "%s was removed",
        # %-formats used by confirm()/act_restback() — must match the
        # placeholder count of the real strings.po entries.
        TAG_CFR_REMSRC: "Remove %s source?",
        TAG_CFR_RESTBACK: "Restore from %s?",
        TAG_TTL_BCKNM: "%s.%s.%s %s:%s:%s (%s)",
        # errord() does tl(TAG_ERR_DBXISLOCK) % (NewLine) — needs one %s.
        TAG_ERR_DBXISLOCK: "Running sync detected%s",
        # confirm(TAG_MNU_DEFNM, name) → tl(TAG_CFR_DEFNM) % name.
        TAG_CFR_DEFNM: "Add TV Show with name %s?",
        # mnu_updman: tl(TAG_CFR_EXCLPLUG) % prefix_to_name(plugin).
        TAG_CFR_EXCLPLUG: "Exclude %s from updates?",
        # mnu_brwsren: tl(TAG_TTL_BRWSREN) % (a, b, c) — three placeholders.
        TAG_TTL_BRWSREN: "%s ( %s: %s )",
    })


class _PlgMainTestCase(helpers.AddonTestCase):
    """Base: localized strings + standard dialogs (no custom skin XML)."""

    def setUp(self):
        super().setUp()
        _localize()
        # dlgYn/dlgOk/dlgSel route to WindowXMLDialog skin dialogs when
        # useskins=True — not runnable in unit tests; use the plain mocks.
        self.set_setting("useskins", False)


def _make_plgmain(**attrs):
    """Build a PlgMain without running __init__ (no WindowXMLDialog)."""
    obj = context_ex.PlgMain.__new__(context_ex.PlgMain)
    for key, value in attrs.items():
        setattr(obj, key, value)
    return obj


class _FakeItems:
    """Minimal vidItems stand-in for PlgMain methods."""

    def __init__(self, cpath="plugin://plugin.video.filmix/movie", curr="Movie Name"):
        self.vid_c_path = cpath
        self.vid_curr = curr
        self.vid_is_folder = False
        self.vid_is_empty = False
        self.vid_link = ""
        self.vid_path = ""
        self.vid_f_path = ""
        self.vid_folder_name_def = ""
        self.vid_list_items = [["Episode 1", cpath + "/1"], ["Episode 2", cpath + "/2"]]
        self.vid_list_items_raw = [["Episode 1", cpath + "/1"], ["Episode 2", cpath + "/2"]]

    def convert_to_folder_mode(self):
        pass

    def setmanually(self, manlist):
        self.vid_list_items = [itm for idx, itm in enumerate(self.vid_list_items_raw) if idx in manlist]

    def reverse(self):
        self.vid_list_items.reverse()
        self.vid_list_items_raw.reverse()


class _FakeTVS:
    def __init__(self, lib_name="Test TVS", lib_path=""):
        self.lib_name = lib_name
        self.lib_path = lib_path
        self.lib_defname = ""
        self.seq = 0

    def get_names_and_links(self):
        return [], [], [], []

    def get_scr_numb_season_mode(self, link):
        return Empty, 0, False

    def check_new_eps(self, title):
        return [], [], [], []

    def get_eps_names_and_links_forsrc(self, link):
        return [], []

    def get_src_id(self, link):
        return 0

    def get_series_link(self, link):
        return Empty

    def set_series_link(self, link, slink):
        return False

    def get_upd(self):
        return [], []

    def os_getraw(self):
        pass

    def get_raw_link_list(self):
        return []

    def os_addraw(self, cpath, rawlist):
        pass

    def get_multiseason_list(self, link):
        return []


class _FakeDBX:
    def is_authorize(self):
        return False

    def get_local_changes(self):
        return []


class _FakeLinkTable:
    def __init__(self):
        self.added = []
        self.excluded = []
        self.removed = []
        self.chpath_calls = []

    def add(self, *args):
        self.added.append(args)

    def exclude(self, *args):
        self.excluded.append(args)

    def remove(self, *args):
        self.removed.append(args)

    def chpath(self, *args):
        self.chpath_calls.append(args)


class _FakePTable:
    def __init__(self, plugs, types):
        self._plugs = plugs
        self._types = types
        self.calls = []

    def getall(self):
        return self._plugs, self._types

    def set_p_type(self, plug, ptype):
        self.calls.append(("set", plug, ptype))

    def remove_p_type(self, plug):
        self.calls.append(("remove", plug))


def _base_attrs():
    return dict(
        items=_FakeItems(),
        TVS=_FakeTVS(lib_path=os.path.join(LIB.lib, "Test TVS")),
        dbx=_FakeDBX(),
        link_table=_FakeLinkTable(),
        src=CSRC([], [], [], []),
container=TAG_CON_VID,
        is_found=True,
        is_movie=False,
        forcetvstitle=False,
        result=Empty,
        page_num=0,
        srcm_page=0,
        tvsm_page=0,
        updt_page=0,
        use_changer=False,
        sync_alred=False,
        chkfull=False,
        path=Empty,
    )


class TestStarted(_PlgMainTestCase):
    def setUp(self):
        super().setUp()
        os.makedirs(LIB.lib, exist_ok=True)
        self.obj = _make_plgmain()
        self.lock = os.path.join(self.profile, TAG_PAR_STRARTF)

    def test_no_lock_creates_file(self):
        with mock.patch("context_ex.wait"):
            result = self.obj.started()
        self.assertTrue(result)
        self.assertTrue(os.path.exists(self.lock))
        with open(self.lock, encoding="utf-8") as f:
            self.assertEqual(f.read(), "0")

    def test_lock_count_less_than_2_blocks(self):
        with open(self.lock, "w", encoding="utf-8") as f:
            f.write("0")
        with mock.patch("context_ex.wait"):
            result = self.obj.started()
        self.assertFalse(result)
        with open(self.lock, encoding="utf-8") as f:
            self.assertEqual(f.read(), "1")
        self.assertTrue(any(c[0] == "Dialog.notification" for c in xbmcgui.dialog_calls))

    def test_lock_count_2_confirm_yes(self):
        # calln >= 2 (file content "2") reaches the confirm-unlock path
        with open(self.lock, "w", encoding="utf-8") as f:
            f.write("2")
        self.dialog_return("yesno", True)
        with mock.patch("context_ex.wait") as w:
            result = self.obj.started()
        self.assertTrue(result)
        w.assert_called_once_with(2)

    def test_lock_count_2_confirm_no(self):
        with open(self.lock, "w", encoding="utf-8") as f:
            f.write("2")
        self.dialog_return("yesno", False)
        with mock.patch("context_ex.wait"):
            result = self.obj.started()
        self.assertFalse(result)

    def test_action_returns_false(self):
        with open(self.lock, "w", encoding="utf-8") as f:
            f.write("0")
        with mock.patch("context_ex.wait"):
            result = self.obj.started(action=TAG_ACT_DONOTHING)
        self.assertFalse(result)

    def test_unlock_deletes_file(self):
        with open(self.lock, "w", encoding="utf-8") as f:
            f.write("0")
        with mock.patch("context_ex.wait"):
            result = self.obj.started(lock=False)
        self.assertTrue(result)
        self.assertFalse(os.path.exists(self.lock))


class TestCheckExilib(_PlgMainTestCase):
    def setUp(self):
        super().setUp()
        self.obj = _make_plgmain()

    def test_lib_exists(self):
        os.makedirs(LIB.lib, exist_ok=True)
        self.assertTrue(self.obj.check_exilib(Empty))

    def test_lib_missing_no_action(self):
        self.obj.mnu_set = mock.Mock()
        self.fail_mkdirs(LIB.lib)
        result = self.obj.check_exilib(Empty)
        self.assertFalse(result)
        self.obj.mnu_set.assert_called_once()

    def test_lib_missing_action_not_lpreset(self):
        self.fail_mkdirs(LIB.lib)
        result = self.obj.check_exilib(TAG_ACT_DONOTHING)
        self.assertFalse(result)

    def test_lib_missing_action_lpreset(self):
        self.fail_mkdirs(LIB.lib)
        self.assertTrue(self.obj.check_exilib(TAG_ACT_LPRESET))

    def test_init_releases_lock_when_exilib_fails(self):
        # Regression: a bad/unwritable libpath must not leave the
        # lock file behind -> "Locked. Background process running" on the
        # next context-menu run.
        self.fail_mkdirs(LIB.lib)
        context_ex.PlgMain(TAG_ACT_DONOTHING)
        lock = os.path.join(self.profile, TAG_PAR_STRARTF)
        self.assertFalse(os.path.exists(lock),
                         "lock must be released on the check_exilib early return")


class TestActStartSrv(_PlgMainTestCase):
    def setUp(self):
        super().setUp()
        os.makedirs(LIB.lib, exist_ok=True)
        self.obj = _make_plgmain(**_base_attrs())

    def test_startsrv_guard_when_running(self):
        # Regression: a second click on "Start main service"
        # while srvstatusv='true' must not spawn a second service loop
        self.set_setting("srvstatusv", True)
        with mock.patch("context_ex.GUI") as m_gui:
            result = self.obj.act_startsrv()
        self.assertEqual(result, TAG_MNU_CANCEL)
        m_gui.Thrd.assert_not_called()

    def test_startsrv_runs_when_stopped(self):
        self.set_setting("srvstatusv", False)
        with mock.patch("context_ex.GUI") as m_gui:
            result = self.obj.act_startsrv()
        self.assertEqual(result, TAG_MNU_CANCEL)
        m_gui.Thrd.assert_called_once()


class TestDoActionDispatch(_PlgMainTestCase):
    def setUp(self):
        super().setUp()
        os.makedirs(LIB.lib, exist_ok=True)
        self.obj = _make_plgmain(**_base_attrs())

    def test_action_donothing(self):
        self.obj.do_action(TAG_ACT_DONOTHING)
        self.assertEqual(self.obj.result, TAG_MNU_CANCEL)

    def test_action_stopsrv_creates_file(self):
        self.obj.do_action(TAG_ACT_STOPSRV)
        self.assertEqual(self.obj.result, TAG_MNU_CANCEL)
        self.assertTrue(os.path.exists(os.path.join(self.profile, "stopsrv")))

    def test_action_startsrv_starts_thread(self):
        with mock.patch.object(context_ex.GUI, "Thrd") as thrd:
            self.obj.do_action(TAG_ACT_STARTSRV)
        self.assertEqual(self.obj.result, TAG_MNU_CANCEL)
        thrd.assert_called_once_with(srv.service, True)

    def test_action_unknown_returns_cancel(self):
        # an unrecognized action id (e.g. a stale RunScript
        # param) must not loop forever - do_action resolves it to cancel.
        self.obj.do_action(99999)
        self.assertEqual(self.obj.result, TAG_MNU_CANCEL)


class TestMnuHandlers(_PlgMainTestCase):
    def setUp(self):
        super().setUp()
        os.makedirs(LIB.lib, exist_ok=True)
        self.obj = _make_plgmain(**_base_attrs())

    # --- mnu_delmov -----------------------------------------------------
    def test_mnu_delmov_yes(self):
        path = os.path.join(self.profile, "movie.mkv")
        with open(path, "w", encoding="utf-8") as f:
            f.write("x")
        self.obj.path = path
        self.dialog_return("yesno", True)
        result = self.obj.mnu_delmov()
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertFalse(os.path.exists(path))
        self.assertTrue(self.obj.use_changer)
        self.assertTrue(any(c[0] == "Dialog.notification" for c in xbmcgui.dialog_calls))

    def test_mnu_delmov_no(self):
        path = os.path.join(self.profile, "movie.mkv")
        with open(path, "w", encoding="utf-8") as f:
            f.write("x")
        self.obj.path = path
        self.dialog_return("yesno", False)
        result = self.obj.mnu_delmov()
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertTrue(os.path.exists(path))
        self.assertFalse(self.obj.use_changer)

    # --- mnu_deltvs -----------------------------------------------------
    def test_mnu_deltvs_yes(self):
        self.dialog_return("yesno", True)
        with mock.patch("context_ex.delete_tvs") as dltvs:
            result = self.obj.mnu_deltvs()
        self.assertEqual(result, TAG_MNU_CANCEL)
        dltvs.assert_called_once_with(self.obj.TVS)
        self.assertEqual(self.obj.link_table.excluded, [(self.obj.TVS.lib_path,)])
        self.assertTrue(self.obj.use_changer)

    def test_mnu_deltvs_no(self):
        self.dialog_return("yesno", False)
        with mock.patch("context_ex.delete_tvs") as dltvs:
            result = self.obj.mnu_deltvs()
        self.assertEqual(result, TAG_MNU_CANCEL)
        dltvs.assert_not_called()
        self.assertFalse(self.obj.use_changer)

    # --- mnu_pbtypes ----------------------------------------------------
    def test_mnu_pbtypes_cancel(self):
        ptable = _FakePTable(["plugin.video.filmix"], ["1"])
        with mock.patch("context_ex.PlayersTable", return_value=ptable), \
             mock.patch("context_ex.sub_menue", return_value=-1):
            result = self.obj.mnu_pbtypes()
        self.assertEqual(result, TAG_MNU_BACKMAIN)
        self.assertEqual(ptable.calls, [])

    def test_mnu_pbtypes_set(self):
        ptable = _FakePTable(["plugin.video.filmix"], ["1"])
        with mock.patch("context_ex.PlayersTable", return_value=ptable), \
             mock.patch("context_ex.sub_menue", side_effect=[0, 2]):
            result = self.obj.mnu_pbtypes()
        self.assertEqual(result, TAG_MNU_PBTYPES)
        self.assertEqual(ptable.calls, [("set", "plugin.video.filmix", 2)])

    def test_mnu_pbtypes_remove(self):
        from resources.lib.models.call import get_pbtypes_list
        lastel = len(get_pbtypes_list()) + 1
        ptable = _FakePTable(["plugin.video.filmix"], ["1"])
        with mock.patch("context_ex.PlayersTable", return_value=ptable), \
             mock.patch("context_ex.sub_menue", side_effect=[0, lastel]):
            result = self.obj.mnu_pbtypes()
        self.assertEqual(result, TAG_MNU_PBTYPES)
        self.assertEqual(ptable.calls, [("remove", "plugin.video.filmix")])

    # --- mnu_open -------------------------------------------------------
    def test_mnu_open_cancel(self):
        with mock.patch("context_ex.sub_menue", return_value=Empty):
            result = self.obj.mnu_open()
        self.assertEqual(result, TAG_MNU_BACKMAIN)

    def test_mnu_open_ok(self):
        with mock.patch("context_ex.sub_menue", return_value="plugin://link"), \
             mock.patch("context_ex.is_wait", return_value=True):
            result = self.obj.mnu_open()
        self.assertEqual(result, TAG_MNU_CANCEL)

    def test_mnu_open_falls_back_to_the_window(self):
        # Container.Update is delivered to the window that is current when
        # the builtin is dispatched - right after the source dialog closed
        # that is still the dialog, and the message is swallowed.  The jump
        # therefore waits for the dialog to be gone and updates the
        # container in place; if that does not move the container, the
        # window switch is the fallback.
        with mock.patch("context_ex.sub_menue", return_value="plugin://link"), \
             mock.patch("context_ex.is_wait", side_effect=[False, True]), \
             mock.patch.object(context_ex.GUI, "go_target") as gt, \
             mock.patch.object(context_ex.GUI, "go_target_window") as gtw:
            result = self.obj.mnu_open()
        self.assertEqual(result, TAG_MNU_CANCEL)
        gt.assert_called_once_with("plugin://link")
        gtw.assert_called_once_with("plugin://link")

    def test_mnu_open_opens_the_series_when_it_is_known(self):
        # the source link points to the season; the series link is the one
        # whose listing holds the seasons - Kodi resolves the ".." of a
        # listing by its path, so the query of a season link is lost on
        # the way up and the provider answers with an empty season
        with mock.patch("context_ex.sub_menue", return_value="plugin://link"), \
             mock.patch("context_ex.is_wait", return_value=True), \
             mock.patch.object(self.obj.TVS, "get_series_link",
                               return_value="plugin://series/"), \
             mock.patch.object(context_ex.GUI, "go_target") as gt:
            result = self.obj.mnu_open()
        self.assertEqual(result, TAG_MNU_CANCEL)
        gt.assert_called_once_with("plugin://series/")

    def test_mnu_open_keeps_the_season_when_the_series_is_unknown(self):
        with mock.patch("context_ex.sub_menue", return_value="plugin://link"), \
             mock.patch("context_ex.is_wait", return_value=True), \
             mock.patch.object(self.obj.TVS, "get_series_link",
                               return_value=Empty), \
             mock.patch("resources.lib.models.ctvsobj.find_series_link",
                        return_value=Empty), \
             mock.patch.object(context_ex.GUI, "go_target") as gt:
            result = self.obj.mnu_open()
        self.assertEqual(result, TAG_MNU_CANCEL)
        gt.assert_called_once_with("plugin://link")

    def test_mnu_open_updates_the_container_in_place(self):
        # the jump is made in place, so the listing keeps its parent
        # (the ".." item that goes one level up) and the history
        with mock.patch("context_ex.sub_menue", return_value="plugin://link"), \
             mock.patch("context_ex.is_wait", return_value=True), \
             mock.patch.object(context_ex.GUI, "go_target") as gt, \
             mock.patch.object(context_ex.GUI, "go_target_window") as gtw:
            result = self.obj.mnu_open()
        self.assertEqual(result, TAG_MNU_CANCEL)
        gt.assert_called_once_with("plugin://link")
        gtw.assert_not_called()

    def test_mnu_open_reports_a_dead_link(self):
        with mock.patch("context_ex.sub_menue", return_value="plugin://link"), \
             mock.patch("context_ex.is_wait", side_effect=[False, False]), \
             mock.patch.object(context_ex.GUI, "go_target"), \
             mock.patch.object(context_ex.GUI, "go_target_window"), \
             mock.patch("context_ex.errord") as err:
            result = self.obj.mnu_open()
        self.assertEqual(result, TAG_MNU_BACKMAIN)
        self.assertTrue(err.called)

    # --- mnu_tvsu -------------------------------------------------------
    def test_mnu_tvsu_ok(self):
        with mock.patch("context_ex.add_tvs", return_value=TAG_ERR_OK), \
             mock.patch.object(self.obj, "lib_update") as lupd:
            result = self.obj.mnu_tvsu()
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertEqual(
            self.obj.link_table.added,
            [(self.obj.TVS.lib_path, self.obj.items.vid_c_path)],
        )
        lupd.assert_called_once_with(path=LIB.tvsf)
        self.assertTrue(self.obj.use_changer)

    def test_mnu_tvsu_error(self):
        with mock.patch("context_ex.add_tvs", return_value=TAG_ERR_INCINPUT):
            result = self.obj.mnu_tvsu()
        self.assertEqual(result, TAG_MNU_BACKMAIN)
        self.assertEqual(self.obj.link_table.added, [])
        self.assertFalse(self.obj.use_changer)


class TestInitLifecycle(_PlgMainTestCase):
    def setUp(self):
        super().setUp()
        os.makedirs(LIB.lib, exist_ok=True)

    def test_full_lifecycle(self):
        fake_menu = mock.Mock()
        fake_menu.show.return_value = (0, TAG_MNU_CANCEL)
        fake_dbx = _FakeDBX()
        with mock.patch("context_ex.TagMenue", return_value=fake_menu), \
             mock.patch.object(context_ex.PlgMain, "dbx_sync_init", return_value=fake_dbx):
            obj = context_ex.PlgMain(load_li=_FakeItems())
        # lock file created then removed
        self.assertFalse(os.path.exists(os.path.join(self.profile, TAG_PAR_STRARTF)))
        # main menu shown once, then cancel
        fake_menu.show.assert_called_once()
        # all objects cleaned up
        for attr in ("srcm_menue", "tvsm_menue", "updtMenue", "main_menue",
                     "src", "items", "TVS", "link_table"):
            self.assertFalse(hasattr(obj, attr))

    def test_detvidext_set_on_real_module(self):
        # Regression : LI is the repositories.li2 star-import
        # shim - assigning LI.DETVIDEXT must not set an attribute on the shim
        # while isFolder() reads the global inside models.li2_, so the
        # setting was silently dead in the main menu path.
        import resources.lib.models.li2_ as LI2M
        LI2M.DETVIDEXT = False
        self.addCleanup(lambda: setattr(LI2M, "DETVIDEXT", False))
        fake_menu = mock.Mock()
        fake_menu.show.return_value = (0, TAG_MNU_CANCEL)
        fake_dbx = _FakeDBX()
        with mock.patch("context_ex.TagMenue", return_value=fake_menu), \
             mock.patch.object(context_ex.PlgMain, "dbx_sync_init", return_value=fake_dbx):
            context_ex.PlgMain(load_li=_FakeItems())
        self.assertTrue(LI2M.DETVIDEXT)


class TestMnuHandlers2(_PlgMainTestCase):
    """Second batch: mnu_updfol ... mnu_tvsstaln (TVS/source management)."""

    def setUp(self):
        super().setUp()
        os.makedirs(LIB.lib, exist_ok=True)
        self.obj = _make_plgmain(**_base_attrs())

    # --- mnu_updfol -----------------------------------------------------
    def test_mnu_updfol_ok(self):
        with mock.patch("context_ex.upd_fol_src", return_value=TAG_ERR_OK):
            result = self.obj.mnu_updfol()
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertTrue(self.obj.use_changer)

    def test_mnu_updfol_error(self):
        with mock.patch("context_ex.upd_fol_src", return_value=TAG_ERR_INCINPUT):
            result = self.obj.mnu_updfol()
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertFalse(self.obj.use_changer)
        self.assertTrue(any(c[0] == "Dialog.ok" for c in xbmcgui.dialog_calls))

    # --- mnu_rebstl -----------------------------------------------------
    def test_mnu_rebstl_ok(self):
        with mock.patch("context_ex.rebuild_link_table", return_value=TAG_ERR_OK):
            result = self.obj.mnu_rebstl()
        self.assertEqual(result, TAG_MNU_TVSMAN)
        self.assertTrue(self.obj.use_changer)

    def test_mnu_rebstl_error(self):
        with mock.patch("context_ex.rebuild_link_table", return_value=TAG_ERR_INCINPUT):
            result = self.obj.mnu_rebstl()
        self.assertEqual(result, TAG_MNU_TVSMAN)
        self.assertFalse(self.obj.use_changer)

    # --- mnu_showall ----------------------------------------------------
    def test_mnu_showall_no_tvs(self):
        with mock.patch("context_ex.get_all_tvs", return_value=([], [])):
            result = self.obj.mnu_showall()
        self.assertEqual(result, TAG_MNU_TVSMAN)

    def test_mnu_showall_cancel(self):
        with mock.patch("context_ex.get_all_tvs", return_value=(["A"], ["/a"])), \
             mock.patch("context_ex.sub_menue", return_value=Empty):
            result = self.obj.mnu_showall()
        self.assertEqual(result, TAG_MNU_TVSMAN)

    def test_mnu_showall_ok(self):
        with mock.patch("context_ex.get_all_tvs", return_value=(["A"], ["/a"])), \
             mock.patch("context_ex.sub_menue", return_value="/a"), \
             mock.patch.object(self.obj, "set_tvs") as stvs:
            result = self.obj.mnu_showall()
        self.assertEqual(result, Empty)
        stvs.assert_called_once_with("/a", True)
        self.assertEqual(self.obj.page_num, 0)
        self.assertTrue(self.obj.forcetvstitle)

    # --- mnu_restoreall -------------------------------------------------
    def test_mnu_restoreall_confirm_no(self):
        self.dialog_return("yesno", False)
        with mock.patch("context_ex.restore_all_tvs") as r:
            result = self.obj.mnu_restoreall()
        self.assertEqual(result, TAG_MNU_TVSMAN)
        r.assert_not_called()

    def test_mnu_restoreall_ok(self):
        self.dialog_return("yesno", True)
        with mock.patch("context_ex.restore_all_tvs", return_value=TAG_ERR_OK), \
             mock.patch.object(self.obj, "lib_clean") as lc, \
             mock.patch.object(self.obj, "lib_update") as lu:
            result = self.obj.mnu_restoreall()
        self.assertEqual(result, TAG_MNU_TVSMAN)
        lc.assert_called_once()
        lu.assert_called_once()
        self.assertTrue(self.obj.use_changer)

    def test_mnu_restoreall_error(self):
        self.dialog_return("yesno", True)
        with mock.patch("context_ex.restore_all_tvs", return_value=TAG_ERR_INCINPUT), \
             mock.patch.object(self.obj, "lib_clean") as lc:
            result = self.obj.mnu_restoreall()
        self.assertEqual(result, TAG_MNU_TVSMAN)
        lc.assert_not_called()
        self.assertFalse(self.obj.use_changer)

    # --- mnu_mov --------------------------------------------------------
    def test_mnu_mov_backmain(self):
        with mock.patch("context_ex.sub_menue", return_value=TAG_MNU_BACKMAIN):
            result = self.obj.mnu_mov()
        self.assertEqual(result, TAG_MNU_BACKMAIN)

    def test_mnu_mov_defname(self):
        with mock.patch("context_ex.sub_menue", return_value=TAG_MNU_DEFNMMOV), \
             mock.patch("context_ex.add_mov", return_value=TAG_ERR_OK), \
             mock.patch.object(self.obj, "lib_update") as lu:
            result = self.obj.mnu_mov()
        self.assertEqual(result, TAG_MNU_CANCEL)
        lu.assert_called_once_with(path=LIB.mov)
        self.assertTrue(self.obj.use_changer)

    def test_mnu_mov_newname(self):
        self.dialog_return("input", "New Name")
        with mock.patch("context_ex.sub_menue", return_value=TAG_MNU_NEWNMMOV), \
             mock.patch("context_ex.add_mov", return_value=TAG_ERR_OK) as am, \
             mock.patch.object(self.obj, "lib_update"):
            result = self.obj.mnu_mov()
        self.assertEqual(result, TAG_MNU_CANCEL)
        am.assert_called_once_with(self.obj.items, "New Name", mock.ANY, False)

    def test_mnu_mov_error(self):
        with mock.patch("context_ex.sub_menue", return_value=TAG_MNU_DEFNMMOV), \
             mock.patch("context_ex.add_mov", return_value=TAG_ERR_INCINPUT):
            result = self.obj.mnu_mov()
        self.assertEqual(result, TAG_MNU_BACKMAIN)
        self.assertFalse(self.obj.use_changer)

    # --- mnu_tvs --------------------------------------------------------
    def test_mnu_tvs_backmain(self):
        self.obj.is_found = False
        with mock.patch("context_ex.sub_menue", return_value=TAG_MNU_BACKMAIN):
            result = self.obj.mnu_tvs()
        self.assertEqual(result, TAG_MNU_BACKMAIN)

    def test_mnu_tvs_addnew(self):
        self.obj.is_found = False
        with mock.patch("context_ex.sub_menue", return_value=TAG_MNU_ADDNEW), \
             mock.patch("context_ex.add_tvs", return_value=TAG_ERR_OK), \
             mock.patch.object(self.obj, "lib_update") as lu:
            result = self.obj.mnu_tvs()
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertEqual(
            self.obj.link_table.added,
            [(self.obj.TVS.lib_path, self.obj.items.vid_c_path)],
        )
        lu.assert_called_once_with(path=LIB.tvsf)
        self.assertTrue(self.obj.use_changer)

    def test_mnu_tvs_addnew_noname(self):
        self.obj.is_found = False
        with mock.patch("context_ex.sub_menue", return_value=TAG_MNU_ADDNEW), \
             mock.patch("context_ex.add_tvs", return_value=TAG_ERR_NONAME), \
             mock.patch.object(self.obj, "mnu_advadd", return_value=TAG_MNU_CANCEL) as adv:
            result = self.obj.mnu_tvs()
        self.assertEqual(result, TAG_MNU_CANCEL)
        adv.assert_called_once_with(False)

    def test_mnu_tvs_addnew_error(self):
        self.obj.is_found = False
        with mock.patch("context_ex.sub_menue", return_value=TAG_MNU_ADDNEW), \
             mock.patch("context_ex.add_tvs", return_value=TAG_ERR_INCINPUT):
            result = self.obj.mnu_tvs()
        self.assertEqual(result, TAG_MNU_BACKMAIN)
        self.assertEqual(self.obj.link_table.added, [])

    def test_mnu_tvs_currtvs(self):
        with mock.patch("context_ex.sub_menue", return_value=TAG_DLG_CURRTVS), \
             mock.patch("context_ex.add_tvs", return_value=TAG_ERR_OK), \
             mock.patch.object(self.obj, "lib_update"):
            result = self.obj.mnu_tvs()
        self.assertEqual(result, TAG_MNU_CANCEL)

    def test_mnu_tvs_advadd(self):
        with mock.patch("context_ex.sub_menue", return_value=TAG_MNU_ADVADD), \
             mock.patch.object(self.obj, "mnu_advadd", return_value=TAG_MNU_CANCEL) as adv:
            result = self.obj.mnu_tvs()
        self.assertEqual(result, TAG_MNU_CANCEL)
        adv.assert_called_once_with(False)

    def test_mnu_tvs_addexist(self):
        self.obj.is_found = False
        with mock.patch("context_ex.sub_menue", side_effect=[TAG_MNU_ADDEXIST, "/path"]), \
             mock.patch("context_ex.get_all_tvs", return_value=(["A"], ["/path"])), \
             mock.patch.object(self.obj, "set_tvs") as stvs, \
             mock.patch("context_ex.add_tvs", return_value=TAG_ERR_OK), \
             mock.patch.object(self.obj, "lib_update"):
            result = self.obj.mnu_tvs()
        self.assertEqual(result, TAG_MNU_CANCEL)
        stvs.assert_called_once_with("/path", True)

    def test_mnu_tvs_addexist_cancel(self):
        self.obj.is_found = False
        with mock.patch("context_ex.sub_menue", side_effect=[TAG_MNU_ADDEXIST, Empty]), \
             mock.patch("context_ex.get_all_tvs", return_value=(["A"], ["/path"])):
            result = self.obj.mnu_tvs()
        self.assertEqual(result, TAG_MNU_BACKMAIN)

    # --- mnu_rawadd -----------------------------------------------------
    def test_mnu_rawadd_plain_preserves_existing_raw(self):
        # mnu_rawadd without update/rescan reaches os_addraw
        # with an unloaded _rawlist - the os_addraw reload must keep
        # the existing raw entries instead of silently dropping them.
        from resources.lib.constants import TAG_PAR_TVSPACK_FILE
        from resources.lib.models.ctvsobj import TVS
        path = os.path.join(self.profile, "LIB", "TV Shows", "Show")
        os.makedirs(path)
        TVS(TAG_PAR_TVSPACK_FILE, path, False).os_addraw("plugin://old", ["Old Episode"])

        self.obj.TVS = TVS(TAG_PAR_TVSPACK_FILE, path, False)  # fresh: _rawlist empty
        with mock.patch("context_ex.sub_menue", side_effect=[TAG_MNU_TVS, [0, 1]]), \
             mock.patch.object(self.obj, "mnu_tvs", return_value=TAG_MNU_CANCEL), \
             mock.patch.object(self.obj, "lib_update"):
            result = self.obj.mnu_rawadd()
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertTrue(self.obj.use_changer)

        tvs2 = TVS(TAG_PAR_TVSPACK_FILE, path, False)
        tvs2.os_getraw()
        self.assertEqual(tvs2.get_raw_eps(), ["Old Episode", "Episode 1", "Episode 2"])

    # --- mnu_delete -----------------------------------------------------
    def test_mnu_delete_cancel(self):
        with mock.patch("context_ex.get_all_tvs", return_value=(["A"], ["/a"])), \
             mock.patch("context_ex.sub_menue", return_value=Empty):
            result = self.obj.mnu_delete()
        self.assertEqual(result, TAG_MNU_TVSMAN)

    def test_mnu_delete_confirm_no(self):
        self.dialog_return("yesno", False)
        with mock.patch("context_ex.get_all_tvs", return_value=(["A"], ["/a"])), \
             mock.patch("context_ex.sub_menue", return_value="/a"), \
             mock.patch("context_ex.delete_tvs") as dt:
            result = self.obj.mnu_delete()
        self.assertEqual(result, TAG_MNU_TVSMAN)
        dt.assert_not_called()

    def test_mnu_delete_ok(self):
        self.dialog_return("yesno", True)
        with mock.patch("context_ex.get_all_tvs", return_value=(["A"], ["/a"])), \
             mock.patch("context_ex.sub_menue", return_value="/a"), \
             mock.patch("context_ex.delete_tvs", return_value=TAG_ERR_OK), \
             mock.patch.object(self.obj, "set_file") as sf, \
             mock.patch.object(self.obj, "set_tvs") as stvs, \
             mock.patch.object(self.obj, "lib_clean") as lc:
            result = self.obj.mnu_delete()
        self.assertEqual(result, TAG_MNU_TVSMAN)
        sf.assert_called_once()
        stvs.assert_any_call(Empty, True)
        self.assertEqual(self.obj.link_table.excluded, [(self.obj.TVS.lib_path,)])
        lc.assert_called_once()
        self.assertTrue(self.obj.use_changer)

    def test_mnu_delete_closes_progress_before_library_dialogs(self):
        self.dialog_return("yesno", True)
        order = []

        class _Progress:
            def __init__(self, *args, **kwargs):
                pass

            def show(self, *args, **kwargs):
                pass

            def step(self, *args, **kwargs):
                pass

            def __del__(self):
                order.append("progress_closed")

        def clean(*args, **kwargs):
            order.append("lib_clean")

        with mock.patch("context_ex.CProgress", _Progress), \
             mock.patch("context_ex.get_all_tvs", return_value=(["A"], ["/a"])), \
             mock.patch("context_ex.sub_menue", return_value="/a"), \
             mock.patch("context_ex.delete_tvs", return_value=TAG_ERR_OK), \
             mock.patch.object(self.obj, "set_file"), \
             mock.patch.object(self.obj, "set_tvs"), \
             mock.patch.object(self.obj, "lib_clean", side_effect=clean), \
             mock.patch("context_ex.VideoLib") as vl:
            vl.return_value.remove_tvs.return_value = False
            result = self.obj.mnu_delete()
        self.assertEqual(result, TAG_MNU_TVSMAN)
        self.assertEqual(
            order,
            ["progress_closed", "lib_clean", "progress_closed"])

    def test_mnu_delete_error(self):
        self.dialog_return("yesno", True)
        with mock.patch("context_ex.get_all_tvs", return_value=(["A"], ["/a"])), \
             mock.patch("context_ex.sub_menue", return_value="/a"), \
             mock.patch("context_ex.delete_tvs", return_value=TAG_ERR_INCINPUT), \
             mock.patch.object(self.obj, "set_file") as sf:
            result = self.obj.mnu_delete()
        self.assertEqual(result, TAG_MNU_TVSMAN)
        sf.assert_not_called()
        self.assertFalse(self.obj.use_changer)

    # --- mnu_restore ----------------------------------------------------
    def test_mnu_restore_cancel(self):
        with mock.patch("context_ex.get_all_tvs", return_value=(["A"], ["/a"])), \
             mock.patch("context_ex.sub_menue", return_value=Empty):
            result = self.obj.mnu_restore()
        self.assertEqual(result, TAG_MNU_TVSMAN)

    def test_mnu_restore_confirm_no(self):
        self.dialog_return("yesno", False)
        with mock.patch("context_ex.get_all_tvs", return_value=(["A"], ["/a"])), \
             mock.patch("context_ex.sub_menue", return_value="/a"), \
             mock.patch("context_ex.restore_tvs") as rt:
            result = self.obj.mnu_restore()
        self.assertEqual(result, TAG_MNU_TVSMAN)
        rt.assert_not_called()

    def test_mnu_restore_ok(self):
        self.dialog_return("yesno", True)
        with mock.patch("context_ex.get_all_tvs", return_value=(["A"], ["/a"])), \
             mock.patch("context_ex.sub_menue", return_value="/a"), \
             mock.patch("context_ex.restore_tvs", return_value=TAG_ERR_OK), \
             mock.patch.object(self.obj, "set_tvs") as stvs, \
             mock.patch.object(self.obj, "lib_clean") as lc, \
             mock.patch.object(self.obj, "lib_update") as lu:
            result = self.obj.mnu_restore()
        self.assertEqual(result, TAG_MNU_RESTORE)
        stvs.assert_called_once_with("/a", True)
        lc.assert_called_once()
        lu.assert_called_once_with(path=self.obj.TVS.lib_path)
        self.assertTrue(self.obj.use_changer)

    def test_mnu_restore_error(self):
        self.dialog_return("yesno", True)
        with mock.patch("context_ex.get_all_tvs", return_value=(["A"], ["/a"])), \
             mock.patch("context_ex.sub_menue", return_value="/a"), \
             mock.patch("context_ex.restore_tvs", return_value=TAG_ERR_INCINPUT), \
             mock.patch.object(self.obj, "set_tvs") as stvs:
            result = self.obj.mnu_restore()
        self.assertEqual(result, TAG_MNU_TVSMAN)
        stvs.assert_called_once_with("/a", True)
        self.assertFalse(self.obj.use_changer)

    # --- mnu_tvsren -----------------------------------------------------
    def test_mnu_tvsren_cancel(self):
        with mock.patch("context_ex.get_all_tvs", return_value=(["A"], ["/a"])), \
             mock.patch("context_ex.sub_menue", return_value=Empty):
            result = self.obj.mnu_tvsren()
        self.assertEqual(result, TAG_MNU_TVSMAN)

    def test_mnu_tvsren_ok(self):
        self.dialog_return("input", "New Name")
        with mock.patch("context_ex.get_all_tvs", return_value=(["A"], ["/a"])), \
             mock.patch("context_ex.sub_menue", return_value="/a"), \
             mock.patch.object(self.obj, "set_tvs") as stvs, \
             mock.patch("context_ex.rename_tvs", return_value=TAG_ERR_OK), \
             mock.patch.object(self.obj, "lib_clean") as lc, \
             mock.patch.object(self.obj, "lib_update") as lu:
            result = self.obj.mnu_tvsren()
        self.assertEqual(result, TAG_MNU_TVSREN)
        stvs.assert_called_once_with("/a", True)
        self.assertEqual(
            self.obj.link_table.chpath_calls,
            [("/a", self.obj.TVS.lib_path)],
        )
        lc.assert_called_once()
        lu.assert_called_once_with(path=LIB.tvsf)
        self.assertTrue(self.obj.use_changer)

    def test_mnu_tvsren_error(self):
        self.dialog_return("input", "New Name")
        with mock.patch("context_ex.get_all_tvs", return_value=(["A"], ["/a"])), \
             mock.patch("context_ex.sub_menue", return_value="/a"), \
             mock.patch("context_ex.rename_tvs", return_value=TAG_ERR_INCINPUT):
            result = self.obj.mnu_tvsren()
        self.assertEqual(result, TAG_MNU_TVSMAN)
        self.assertEqual(self.obj.link_table.chpath_calls, [])
        self.assertFalse(self.obj.use_changer)

    # --- mnu_scrren -----------------------------------------------------
    def _src(self):
        return CSRC(["src1"], ["plugin://src1"], [], [])

    def test_mnu_scrren_cancel(self):
        self.obj.src = self._src()
        with mock.patch("context_ex.sub_menue", return_value=-1):
            result = self.obj.mnu_scrren()
        self.assertEqual(result, TAG_MNU_SRCMAN)

    def test_mnu_scrren_empty_name(self):
        self.obj.src = self._src()
        self.dialog_return("input", "")
        with mock.patch("context_ex.sub_menue", return_value=0), \
             mock.patch("context_ex.rename_src") as rs:
            result = self.obj.mnu_scrren()
        self.assertEqual(result, TAG_MNU_SRCMAN)
        rs.assert_not_called()

    def test_mnu_scrren_ok(self):
        self.obj.src = self._src()
        self.dialog_return("input", "src2")
        with mock.patch("context_ex.sub_menue", return_value=0), \
             mock.patch("context_ex.rename_src", return_value=TAG_ERR_OK) as rs:
            result = self.obj.mnu_scrren()
        self.assertEqual(result, TAG_MNU_SRCREN)
        rs.assert_called_once_with("src1", "src2", False, self.obj.TVS)
        self.assertTrue(self.obj.use_changer)

    def test_mnu_scrren_error(self):
        self.obj.src = self._src()
        self.dialog_return("input", "src2")
        with mock.patch("context_ex.sub_menue", return_value=0), \
             mock.patch("context_ex.rename_src", return_value=TAG_ERR_INCINPUT):
            result = self.obj.mnu_scrren()
        self.assertEqual(result, TAG_MNU_SRCMAN)
        self.assertFalse(self.obj.use_changer)

    # --- mnu_remsrc -----------------------------------------------------
    def test_mnu_remsrc_cancel(self):
        self.obj.src = self._src()
        with mock.patch("context_ex.sub_menue", return_value=-1):
            result = self.obj.mnu_remsrc()
        self.assertEqual(result, TAG_MNU_SRCMAN)

    def test_mnu_remsrc_confirm_no(self):
        self.obj.src = self._src()
        self.dialog_return("yesno", False)
        with mock.patch("context_ex.sub_menue", return_value=0), \
             mock.patch("context_ex.remove_src") as rms:
            result = self.obj.mnu_remsrc()
        self.assertEqual(result, TAG_MNU_SRCMAN)
        rms.assert_not_called()

    def test_mnu_remsrc_ok(self):
        self.obj.src = self._src()
        self.dialog_return("yesno", True)
        with mock.patch("context_ex.sub_menue", return_value=0), \
             mock.patch("context_ex.remove_src", return_value=TAG_ERR_OK) as rms, \
             mock.patch.object(self.obj, "lib_clean") as lc, \
             mock.patch.object(self.obj, "lib_update") as lu:
            result = self.obj.mnu_remsrc()
        self.assertEqual(result, TAG_MNU_SRCMAN)
        rms.assert_called_once_with("plugin://src1", False, self.obj.TVS, mock.ANY)
        self.assertEqual(self.obj.link_table.removed, [("plugin://src1",)])
        lc.assert_called_once()
        lu.assert_called_once_with(path=LIB.tvsf)
        self.assertTrue(self.obj.use_changer)

    def test_mnu_remsrc_closes_progress_before_library_dialogs(self):
        self.obj.src = self._src()
        self.dialog_return("yesno", True)
        order = []

        class _Progress:
            def __init__(self, *args, **kwargs):
                pass

            def show(self, *args, **kwargs):
                pass

            def step(self, *args, **kwargs):
                pass

            def __del__(self):
                order.append("progress_closed")

        def clean(*args, **kwargs):
            order.append("lib_clean")

        def update(path=None):
            order.append("lib_update")

        with mock.patch("context_ex.CProgress", _Progress), \
             mock.patch("context_ex.sub_menue", return_value=0), \
             mock.patch("context_ex.remove_src", return_value=TAG_ERR_OK), \
             mock.patch.object(self.obj, "lib_clean", side_effect=clean), \
             mock.patch.object(self.obj, "lib_update", side_effect=update), \
             mock.patch("context_ex.VideoLib") as vl:
            vl.return_value.eviscerate_tvs.return_value = False
            result = self.obj.mnu_remsrc()
        self.assertEqual(result, TAG_MNU_SRCMAN)
        self.assertEqual(
            order,
            ["progress_closed", "lib_clean", "lib_update", "progress_closed"])

    def test_mnu_remsrc_error(self):
        self.obj.src = self._src()
        self.dialog_return("yesno", True)
        with mock.patch("context_ex.sub_menue", return_value=0), \
             mock.patch("context_ex.remove_src", return_value=TAG_ERR_INCINPUT):
            result = self.obj.mnu_remsrc()
        self.assertEqual(result, TAG_MNU_SRCMAN)
        self.assertEqual(self.obj.link_table.removed, [])
        self.assertFalse(self.obj.use_changer)

    # --- mnu_join -------------------------------------------------------
    def test_mnu_join_too_few(self):
        with mock.patch("context_ex.get_all_tvs", return_value=(["A", "B"], ["/a", "/b"])), \
             mock.patch("context_ex.sub_menue", return_value=[]), \
             mock.patch("context_ex.join_tvs") as jt:
            result = self.obj.mnu_join()
        self.assertEqual(result, TAG_MNU_TVSMAN)
        jt.assert_not_called()

    def test_mnu_join_confirm_no(self):
        self.dialog_return("yesno", False)
        with mock.patch("context_ex.get_all_tvs", return_value=(["A", "B"], ["/a", "/b"])), \
             mock.patch("context_ex.sub_menue", return_value=["/a", "/b"]), \
             mock.patch("context_ex.join_tvs") as jt:
            result = self.obj.mnu_join()
        self.assertEqual(result, TAG_MNU_TVSMAN)
        jt.assert_not_called()

    def test_mnu_join_mainpaths_empty(self):
        self.dialog_return("yesno", True)
        with mock.patch("context_ex.get_all_tvs", return_value=(["A", "B"], ["/a", "/b"])), \
             mock.patch("context_ex.sub_menue", side_effect=[["/a", "/b"], Empty]), \
             mock.patch("context_ex.join_tvs") as jt:
            result = self.obj.mnu_join()
        self.assertEqual(result, TAG_MNU_TVSMAN)
        jt.assert_not_called()

    def test_mnu_join_ok_existing(self):
        self.dialog_return("yesno", True)
        with mock.patch("context_ex.get_all_tvs", return_value=(["A", "B"], ["/a", "/b"])), \
             mock.patch("context_ex.sub_menue", side_effect=[["/a", "/b"], "/a"]), \
             mock.patch("context_ex.join_tvs", return_value=(TAG_ERR_OK, "/a", "A")), \
             mock.patch.object(self.obj, "set_tvs") as stvs, \
             mock.patch.object(self.obj, "lib_clean") as lc, \
             mock.patch.object(self.obj, "lib_update") as lu:
            result = self.obj.mnu_join()
        self.assertEqual(result, TAG_MNU_TVSMAN)
        stvs.assert_called_once_with("/a", True)
        lc.assert_called_once()
        lu.assert_called_once_with(path=LIB.tvsf)
        self.assertTrue(self.obj.use_changer)

    def test_mnu_join_ok_new(self):
        self.dialog_return("yesno", True)
        self.dialog_return("input", "New TVS")
        with mock.patch("context_ex.get_all_tvs", return_value=(["A", "B"], ["/a", "/b"])), \
             mock.patch("context_ex.sub_menue", side_effect=[["/a", "/b"], TAG_MNU_NEW]), \
             mock.patch("context_ex.join_tvs",
                        return_value=(TAG_ERR_OK, "/new", "New TVS")) as jt, \
             mock.patch.object(self.obj, "set_tvs") as stvs, \
             mock.patch.object(self.obj, "lib_clean"), \
             mock.patch.object(self.obj, "lib_update"):
            result = self.obj.mnu_join()
        self.assertEqual(result, TAG_MNU_TVSMAN)
        jt.assert_called_once_with(["/a", "/b"], TAG_MNU_NEW, "New TVS", self.obj.link_table)
        stvs.assert_called_once_with("/new", True)

    def test_mnu_join_error(self):
        self.dialog_return("yesno", True)
        with mock.patch("context_ex.get_all_tvs", return_value=(["A", "B"], ["/a", "/b"])), \
             mock.patch("context_ex.sub_menue", side_effect=[["/a", "/b"], "/a"]), \
             mock.patch("context_ex.join_tvs", return_value=(TAG_ERR_INCINPUT, "", "")), \
             mock.patch.object(self.obj, "set_tvs") as stvs:
            result = self.obj.mnu_join()
        self.assertEqual(result, TAG_MNU_TVSMAN)
        stvs.assert_not_called()
        self.assertFalse(self.obj.use_changer)

    # --- mnu_addfol -----------------------------------------------------
    def test_mnu_addfol_cancel(self):
        with mock.patch("context_ex.get_all_tvs", return_value=(["A"], ["/a"])), \
             mock.patch("context_ex.sub_menue", return_value=Empty):
            result = self.obj.mnu_addfol()
        self.assertEqual(result, TAG_MNU_SRCMAN)

    def test_mnu_addfol_ok(self):
        with mock.patch("context_ex.get_all_tvs", return_value=(["A"], ["/a"])), \
             mock.patch("context_ex.sub_menue", return_value="/a"), \
             mock.patch.object(self.obj, "set_tvs") as stvs, \
             mock.patch("context_ex.add_fol_src", return_value=TAG_ERR_OK):
            result = self.obj.mnu_addfol()
        self.assertEqual(result, TAG_MNU_SRCMAN)
        stvs.assert_called_once_with("/a", True)
        self.assertEqual(
            self.obj.link_table.added,
            [(self.obj.TVS.lib_path, self.obj.items.vid_c_path)],
        )
        self.assertTrue(self.obj.use_changer)

    def test_mnu_addfol_error(self):
        with mock.patch("context_ex.get_all_tvs", return_value=(["A"], ["/a"])), \
             mock.patch("context_ex.sub_menue", return_value="/a"), \
             mock.patch.object(self.obj, "set_tvs"), \
             mock.patch("context_ex.add_fol_src", return_value=TAG_ERR_INCINPUT):
            result = self.obj.mnu_addfol()
        self.assertEqual(result, TAG_MNU_SRCMAN)
        self.assertEqual(self.obj.link_table.added, [])
        self.assertFalse(self.obj.use_changer)

    # --- mnu_help / mnu_set / mnu_vidlibu / mnu_vidlibcln / mnu_tvsstaln
    def test_mnu_help(self):
        with mock.patch("context_ex.help.ShowHelp") as sh:
            result = self.obj.mnu_help()
        self.assertEqual(result, TAG_MNU_BACKMAIN)
        sh.assert_called_once()

    def test_mnu_set(self):
        with mock.patch.object(context_ex.GUI, "open_set") as os_:
            result = self.obj.mnu_set()
        self.assertEqual(result, TAG_MNU_CANCEL)
        os_.assert_called_once()

    def test_mnu_vidlibu(self):
        with mock.patch.object(self.obj, "lib_update") as lu:
            result = self.obj.mnu_vidlibu()
        self.assertEqual(result, TAG_MNU_CANCEL)
        lu.assert_called_once_with()

    def test_mnu_vidlibcln(self):
        with mock.patch.object(self.obj, "lib_clean") as lc:
            result = self.obj.mnu_vidlibcln()
        self.assertEqual(result, TAG_MNU_CANCEL)
        lc.assert_called_once_with()

    def test_lib_clean_default_path_is_lib_lib(self):
        """lib_clean() without path must clean only the ATL library root,
        never the whole Kodi video library (other add-ons' records and
        their watched state must not be touched)."""
        self.dialog_return("yesno", True)
        with mock.patch.object(context_ex.GUI, "lib_clean") as glc:
            self.obj.lib_clean()
        glc.assert_called_once_with(LIB.lib)

    def test_lib_update_default_path_is_lib_lib(self):
        """lib_update() without path must update only the ATL library root."""
        with mock.patch.object(context_ex.GUI, "lib_update") as glu, \
             mock.patch.object(context_ex.GUI, "refresh"):
            self.obj.lib_update()
        glu.assert_called_once_with(LIB.lib)

    def test_mnu_tvsstaln(self):
        with mock.patch.object(self.obj, "mnu_advadd") as adv:
            result = self.obj.mnu_tvsstaln()
        self.assertEqual(result, TAG_MNU_CANCEL)
        adv.assert_called_once()


class TestActHandlers(_PlgMainTestCase):
    """act_* handlers: settings, backup/restore, color/skin, Dropbox, sync."""

    def setUp(self):
        super().setUp()
        os.makedirs(LIB.lib, exist_ok=True)
        self.obj = _make_plgmain(**_base_attrs())

    # --- act_lpreset / act_resettbu -------------------------------------
    def test_act_lpreset(self):
        result = self.obj.act_lpreset()
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertIn(("libpath", TAG_PAR_SETDEF), xbmcaddon.set_setting_calls)

    def test_act_resettbu(self):
        result = self.obj.act_resettbu()
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertIn(("bkuppath", TAG_PAR_SETDEF), xbmcaddon.set_setting_calls)

    # --- act_backup / act_autobackup ------------------------------------
    def test_act_backup_ok(self):
        with mock.patch("context_ex.backup", return_value=TAG_ERR_OK), \
             mock.patch("context_ex.EmgrControl") as emgr:
            result = self.obj.act_backup()
        self.assertEqual(result, TAG_MNU_CANCEL)
        emgr.return_value.set_laactt.assert_called_once_with(TAG_ACT_AUTOBACKUP)
        self.assertTrue(any(c[0] == "Dialog.notification" for c in xbmcgui.dialog_calls))

    def test_act_backup_error(self):
        with mock.patch("context_ex.backup", return_value=TAG_ERR_INCINPUT), \
             mock.patch("context_ex.EmgrControl") as emgr:
            result = self.obj.act_backup()
        self.assertEqual(result, TAG_MNU_CANCEL)
        emgr.return_value.set_laactt.assert_called_once_with(TAG_ACT_AUTOBACKUP)
        self.assertTrue(any(c[0] == "Dialog.ok" for c in xbmcgui.dialog_calls))

    def test_act_autobackup(self):
        with mock.patch("context_ex.backup", return_value=TAG_ERR_OK) as bk, \
             mock.patch("context_ex.EmgrControl") as emgr:
            result = self.obj.act_autobackup()
        self.assertEqual(result, TAG_MNU_CANCEL)
        bk.assert_called_once_with(True)
        emgr.assert_not_called()

    # --- act_remback ----------------------------------------------------
    def test_act_remback_confirm_no(self):
        self.dialog_return("yesno", False)
        with mock.patch("context_ex.remove_all_backups") as rb:
            result = self.obj.act_remback()
        self.assertEqual(result, TAG_MNU_CANCEL)
        rb.assert_not_called()

    def test_act_remback_ok(self):
        self.dialog_return("yesno", True)
        with mock.patch("context_ex.remove_all_backups", return_value=TAG_ERR_OK) as rb:
            result = self.obj.act_remback()
        self.assertEqual(result, TAG_MNU_CANCEL)
        rb.assert_called_once()

    # --- act_restback ---------------------------------------------------
    def test_act_restback_nopath(self):
        with mock.patch("context_ex.get_all_sort_backups", return_value=-1):
            result = self.obj.act_restback()
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertTrue(any(c[0] == "Dialog.ok" for c in xbmcgui.dialog_calls))

    def test_act_restback_empty(self):
        with mock.patch("context_ex.get_all_sort_backups", return_value=[]):
            result = self.obj.act_restback()
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertTrue(any(c[0] == "Dialog.notification" for c in xbmcgui.dialog_calls))

    def test_act_restback_cancel(self):
        with mock.patch("context_ex.get_all_sort_backups",
                        return_value=["atl.backup.2026-08-30.12-00-00.123.zip"]), \
             mock.patch("context_ex.sub_menue", return_value=Empty), \
             mock.patch("context_ex.restore_lib") as rl:
            result = self.obj.act_restback()
        self.assertEqual(result, TAG_MNU_CANCEL)
        rl.assert_not_called()

    def test_act_restback_confirm_no(self):
        self.dialog_return("yesno", False)
        with mock.patch("context_ex.get_all_sort_backups",
                        return_value=["atl.backup.2026-08-30.12-00-00.123.zip"]), \
             mock.patch("context_ex.sub_menue",
                        return_value="atl.backup.2026-08-30.12-00-00.123.zip"), \
             mock.patch("context_ex.restore_lib") as rl:
            result = self.obj.act_restback()
        self.assertEqual(result, TAG_MNU_CANCEL)
        rl.assert_not_called()

    def test_act_restback_ok(self):
        self.dialog_return("yesno", True)
        with mock.patch("context_ex.get_all_sort_backups",
                        return_value=["atl.backup.2026-08-30.12-00-00.123.zip"]), \
             mock.patch("context_ex.sub_menue",
                        return_value="atl.backup.2026-08-30.12-00-00.123.zip"), \
             mock.patch("context_ex.restore_lib", return_value=TAG_ERR_OK) as rl, \
             mock.patch.object(self.obj, "lib_clean") as lc, \
             mock.patch.object(self.obj, "lib_update") as lu:
            result = self.obj.act_restback()
        self.assertEqual(result, TAG_MNU_CANCEL)
        rl.assert_called_once_with("atl.backup.2026-08-30.12-00-00.123.zip")
        lc.assert_called_once()
        lu.assert_called_once()

    def test_act_restback_error(self):
        self.dialog_return("yesno", True)
        with mock.patch("context_ex.get_all_sort_backups",
                        return_value=["atl.backup.2026-08-30.12-00-00.123.zip"]), \
             mock.patch("context_ex.sub_menue",
                        return_value="atl.backup.2026-08-30.12-00-00.123.zip"), \
             mock.patch("context_ex.restore_lib", return_value=TAG_ERR_INCINPUT), \
             mock.patch.object(self.obj, "lib_clean") as lc:
            result = self.obj.act_restback()
        self.assertEqual(result, TAG_MNU_CANCEL)
        lc.assert_not_called()

    # --- act_renamer ----------------------------------------------------
    def test_act_renamer_confirm_no(self):
        self.dialog_return("yesno", False)
        with mock.patch("context_ex.src_renamer") as sr:
            result = self.obj.act_renamer()
        self.assertEqual(result, TAG_MNU_CANCEL)
        sr.assert_not_called()

    def test_act_renamer_ok(self):
        self.dialog_return("yesno", True)
        with mock.patch("context_ex.src_renamer") as sr:
            result = self.obj.act_renamer()
        self.assertEqual(result, TAG_MNU_CANCEL)
        sr.assert_called_once()

    # --- act_chcolor ----------------------------------------------------
    def _make_color_files(self):
        bs = os.path.join(self.addon_dir, "resources", "bs")
        os.makedirs(bs, exist_ok=True)
        with open(os.path.join(bs, "colors"), "w", encoding="utf-8") as f:
            f.write("darkorange\nred\n")

    def test_act_chcolor_ok(self):
        self._make_color_files()
        with mock.patch("context_ex.sub_menue", return_value="red"):
            result = self.obj.act_chcolor()
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertIn(("mnucolor", "red"), xbmcaddon.set_setting_calls)
        self.assertIn(("actcolor", "red"), xbmcaddon.set_setting_calls)
        # Regression: the legacy strings.xml rewrite is gone
        # (Kodi 21 reads strings.po only; a strings.xml containing '-1'
        # must not be written into the addon dir).
        self.assertFalse(os.path.exists(os.path.join(
            self.addon_dir, "resources", "language",
            "resource.language.en_gb", "strings.xml")))

    def test_act_chcolor_cancel(self):
        self._make_color_files()
        with mock.patch("context_ex.sub_menue", return_value=Empty):
            result = self.obj.act_chcolor()
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertNotIn(("mnucolor", "red"), xbmcaddon.set_setting_calls)
        self.assertFalse(os.path.exists(os.path.join(
            self.addon_dir, "resources", "language",
            "resource.language.en_gb", "strings.xml")))

    # --- act_reskin -----------------------------------------------------
    def _make_skins(self):
        skins = os.path.join(self.addon_dir, "resources", "skins")
        os.makedirs(os.path.join(skins, "Simple Black"), exist_ok=True)
        os.makedirs(os.path.join(skins, "White Snow"), exist_ok=True)

    def test_act_reskin_ok(self):
        self._make_skins()
        with mock.patch("context_ex.sub_menue", return_value="Simple Black"):
            result = self.obj.act_reskin()
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertIn(("skin", "Simple Black"), xbmcaddon.set_setting_calls)
        self.assertIn(("actskin", "Simple Black"), xbmcaddon.set_setting_calls)

    def test_act_reskin_cancel(self):
        self._make_skins()
        with mock.patch("context_ex.sub_menue", return_value=Empty):
            result = self.obj.act_reskin()
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertNotIn(("skin", "Simple Black"), xbmcaddon.set_setting_calls)

    # --- act_DBXConnect / act_DBXDisconnect -----------------------------
    def test_act_dbxconnect_ok(self):
        self.obj.dbx = mock.Mock()
        self.obj.dbx.authorize.return_value = True
        result = self.obj.act_DBXConnect()
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertIn(("acsstkn", "true"), xbmcaddon.set_setting_calls)

    def test_act_dbxconnect_fail(self):
        self.obj.dbx = mock.Mock()
        self.obj.dbx.authorize.return_value = False
        result = self.obj.act_DBXConnect()
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertNotIn(("acsstkn", "true"), xbmcaddon.set_setting_calls)

    def test_act_dbxdisconnect(self):
        self.obj.dbx = mock.Mock()
        with mock.patch.object(context_ex.GUI, "dlg_gdrive") as dlg:
            result = self.obj.act_DBXDisconnect()
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.obj.dbx.disable.assert_called_once()
        self.assertIn(("acsstkn", "false"), xbmcaddon.set_setting_calls)
        dlg.assert_called_once_with(3)

    # --- act_watchsync --------------------------------------------------
    def test_act_watchsync_0(self):
        self.obj.dbx = mock.Mock()
        self.obj.dbx.watch_sync.return_value = 0
        result = self.obj.act_watchsync(allreports=True)
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertTrue(self.obj.sync_alred)
        self.assertTrue(any(c[0] == "Dialog.notification" for c in xbmcgui.dialog_calls))

    def test_act_watchsync_11(self):
        self.obj.dbx = mock.Mock()
        self.obj.dbx.watch_sync.return_value = 11
        result = self.obj.act_watchsync()
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertTrue(any(c[0] == "Dialog.notification" for c in xbmcgui.dialog_calls))

    def test_act_watchsync_2(self):
        self.obj.dbx = mock.Mock()
        self.obj.dbx.watch_sync.return_value = 2
        result = self.obj.act_watchsync()
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertTrue(any(c[0] == "Dialog.notification" for c in xbmcgui.dialog_calls))

    def test_act_watchsync_minus1(self):
        self.obj.dbx = mock.Mock()
        self.obj.dbx.watch_sync.return_value = -1
        result = self.obj.act_watchsync()
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertTrue(any(c[0] == "Dialog.notification" for c in xbmcgui.dialog_calls))

    def test_act_watchsync_minus2(self):
        self.obj.dbx = mock.Mock()
        self.obj.dbx.watch_sync.return_value = -2
        result = self.obj.act_watchsync(allreports=True)
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertTrue(any(c[0] == "Dialog.ok" for c in xbmcgui.dialog_calls))

    # --- act_sync -------------------------------------------------------
    def _sync_dbx(self, mode, removed=None, added=None):
        dbx = mock.Mock()
        dbx.sync.return_value = mode
        dbx.last_removed = removed if removed is not None else []
        dbx.last_added = added if added is not None else []
        return dbx

    def test_act_sync_0(self):
        self.obj.dbx = self._sync_dbx(0)
        result = self.obj.act_sync(allreports=True)
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertTrue(self.obj.sync_alred)
        self.assertTrue(any(c[0] == "Dialog.notification" for c in xbmcgui.dialog_calls))

    def test_act_sync_2_removed(self):
        self.obj.dbx = self._sync_dbx(2, removed=["/a"])
        # The scan is for the library file the run took away - the mark is what
        # a run that wrote nothing would not leave behind. The mark is a library
        # write, so the path has to be inside the library.
        show = LIB.tvs('the.rookie')
        tools.mark_library_write(show)
        with mock.patch("context_ex.VideoLib") as vl, \
             mock.patch.object(self.obj, "lib_update") as lu:
            result = self.obj.act_sync()
        self.assertEqual(result, TAG_MNU_CANCEL)
        vl.return_value.clean_list.assert_called_once_with(["/a"], False)
        vl.return_value.os_clean_tvs.assert_called_once_with(False)
        lu.assert_called_once()

    def test_act_sync_22_removed(self):
        self.obj.dbx = self._sync_dbx(22, removed=["/a"])
        # The mark is a library write, so the path has to be inside the library.
        tools.mark_library_write(LIB.tvs('the.rookie'))
        with mock.patch.object(self.obj, "lib_clean") as lc, \
             mock.patch.object(self.obj, "lib_update") as lu:
            result = self.obj.act_sync()
        self.assertEqual(result, TAG_MNU_CANCEL)
        lc.assert_called_once()
        lu.assert_called_once()

    def test_act_sync_minus1(self):
        self.obj.dbx = self._sync_dbx(-1)
        result = self.obj.act_sync()
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertTrue(any(c[0] == "Dialog.notification" for c in xbmcgui.dialog_calls))

    def test_act_sync_minus2(self):
        self.obj.dbx = self._sync_dbx(-2)
        result = self.obj.act_sync(allreports=True)
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertTrue(any(c[0] == "Dialog.ok" for c in xbmcgui.dialog_calls))

    def test_act_sync_usechanger(self):
        self.obj.use_changer = True
        self.obj.dbx = self._sync_dbx(0)
        self.obj.dbx.get_local_changes.return_value = ["x"]
        result = self.obj.act_sync()
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.obj.dbx.create_sync_file.assert_called_once()


class TestMnuHandlers3(_PlgMainTestCase):
    """Third batch: mnu_advadd, mnu_brwsren, mnu_updman, mnu_rescanalls."""

    def setUp(self):
        super().setUp()
        os.makedirs(LIB.lib, exist_ok=True)
        # CALLURL=True (DEFAULT_SETTINGS) → real CALLURLTMPL prefix; use Empty
        self.set_setting("callurl", False)
        self.obj = _make_plgmain(**_base_attrs())

    # --- mnu_advadd -----------------------------------------------------
    def test_mnu_advadd_cancel(self):
        with mock.patch("context_ex.sub_menue", return_value=-1), \
             mock.patch("context_ex.add_tvs") as at:
            result = self.obj.mnu_advadd()
        self.assertEqual(result, TAG_MNU_BACKMAIN)
        at.assert_not_called()

    def test_mnu_advadd_start_ok(self):
        with mock.patch("context_ex.sub_menue", return_value=9), \
             mock.patch("context_ex.add_tvs", return_value=TAG_ERR_OK) as at, \
             mock.patch.object(self.obj, "lib_update") as lu:
            result = self.obj.mnu_advadd()
        self.assertEqual(result, TAG_MNU_CANCEL)
        at.assert_called_once_with(
            self.obj.items, self.obj.TVS, Empty, Empty, 0, [], folmode=False)
        self.assertEqual(
            self.obj.link_table.added,
            [(self.obj.TVS.lib_path, self.obj.items.vid_c_path)],
        )
        lu.assert_called_once_with(path=self.obj.TVS.lib_path)
        self.assertTrue(self.obj.use_changer)

    def test_mnu_advadd_start_confirm_continue(self):
        # new TVS (no lib_name) + default name → confirm required → cancel
        self.obj.TVS.lib_name = ""
        self.dialog_return("yesno", False)
        with mock.patch("context_ex.sub_menue", side_effect=[9, -1]), \
             mock.patch("context_ex.add_tvs") as at:
            result = self.obj.mnu_advadd()
        self.assertEqual(result, TAG_MNU_BACKMAIN)
        at.assert_not_called()

    def test_mnu_advadd_start_confirm_yes(self):
        self.obj.TVS.lib_name = ""
        self.dialog_return("yesno", True)
        with mock.patch("context_ex.sub_menue", side_effect=[9, -1]), \
             mock.patch("context_ex.add_tvs", return_value=TAG_ERR_OK) as at, \
             mock.patch.object(self.obj, "lib_update") as lu:
            result = self.obj.mnu_advadd()
        self.assertEqual(result, TAG_MNU_CANCEL)
        at.assert_called_once()
        lu.assert_called_once_with(path=LIB.tvsf)

    def test_mnu_advadd_choose_tvs(self):
        with mock.patch("context_ex.sub_menue", side_effect=[0, "/a", 9]), \
             mock.patch("context_ex.get_all_tvs", return_value=(["A"], ["/a"])), \
             mock.patch.object(self.obj, "set_tvs") as stvs, \
             mock.patch("context_ex.add_tvs", return_value=TAG_ERR_OK), \
             mock.patch.object(self.obj, "lib_update"):
            result = self.obj.mnu_advadd()
        self.assertEqual(result, TAG_MNU_CANCEL)
        stvs.assert_called_once_with("/a", True)

    def test_mnu_advadd_toggle_seq(self):
        with mock.patch("context_ex.sub_menue", side_effect=[1, 9]), \
             mock.patch("context_ex.add_tvs", return_value=TAG_ERR_OK), \
             mock.patch.object(self.obj, "lib_update"):
            result = self.obj.mnu_advadd()
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertEqual(self.obj.TVS.seq, 1)

    def test_mnu_advadd_name(self):
        self.dialog_return("input", "New Name")
        with mock.patch("context_ex.sub_menue", side_effect=[2, 9]), \
             mock.patch("context_ex.add_tvs", return_value=TAG_ERR_OK) as at, \
             mock.patch.object(self.obj, "lib_update"):
            result = self.obj.mnu_advadd()
        self.assertEqual(result, TAG_MNU_CANCEL)
        at.assert_called_once()

    def test_mnu_advadd_season(self):
        self.dialog_return("numeric", "3")
        with mock.patch("context_ex.sub_menue", side_effect=[4, 9]), \
             mock.patch("context_ex.add_tvs", return_value=TAG_ERR_OK) as at, \
             mock.patch.object(self.obj, "lib_update"):
            result = self.obj.mnu_advadd()
        self.assertEqual(result, TAG_MNU_CANCEL)
        at.assert_called_once()

    def test_mnu_advadd_sort(self):
        with mock.patch("context_ex.sub_menue", side_effect=[5, 9]), \
             mock.patch("context_ex.add_tvs", return_value=TAG_ERR_OK), \
             mock.patch.object(self.obj, "lib_update"):
            result = self.obj.mnu_advadd()
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertEqual(
            self.obj.items.vid_list_items,
            [["Episode 2", self.obj.items.vid_c_path + "/2"],
             ["Episode 1", self.obj.items.vid_c_path + "/1"]],
        )

    def test_mnu_advadd_mode(self):
        with mock.patch("context_ex.sub_menue", side_effect=[6, 9]), \
             mock.patch("context_ex.add_tvs", return_value=TAG_ERR_OK) as at, \
             mock.patch("context_ex.PlayersTable") as pt, \
             mock.patch.object(self.obj, "lib_update"):
            result = self.obj.mnu_advadd()
        self.assertEqual(result, TAG_MNU_CANCEL)
        at.assert_called_once()
        pt.return_value.set_p_type.assert_called_once_with(
            "plugin://plugin.video.filmix/", 3)

    def test_mnu_advadd_cornum(self):
        with mock.patch("context_ex.sub_menue", side_effect=[7, 9]), \
             mock.patch.object(self.obj, "get_cornum", return_value=[1, 2]) as gc, \
             mock.patch("context_ex.add_tvs", return_value=TAG_ERR_OK) as at, \
             mock.patch.object(self.obj, "lib_update"):
            result = self.obj.mnu_advadd()
        self.assertEqual(result, TAG_MNU_CANCEL)
        gc.assert_called_once_with([])
        at.assert_called_once()

    def test_mnu_advadd_epslist(self):
        with mock.patch("context_ex.sub_menue", side_effect=[8, [0], 9]), \
             mock.patch("context_ex.add_tvs", return_value=TAG_ERR_OK), \
             mock.patch.object(self.obj, "lib_update"):
            result = self.obj.mnu_advadd()
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertEqual(
            self.obj.items.vid_list_items,
            [["Episode 1", self.obj.items.vid_c_path + "/1"]],
        )

    # --- mnu_brwsren ----------------------------------------------------
    def test_mnu_brwsren_cancel(self):
        self.obj.src = CSRC(["src1"], ["plugin://src1"], [], [])
        with mock.patch("context_ex.sub_menue", return_value=-1):
            result = self.obj.mnu_brwsren()
        self.assertEqual(result, TAG_MNU_SRCMAN)

    def test_mnu_brwsren_ok(self):
        self.obj.src = CSRC(["src1"], ["plugin://src1"], [], [])
        self.dialog_return("input", "ep2")
        with mock.patch("context_ex.sub_menue",
                        side_effect=[0, "ep1", TAG_DLG_RENM, Empty]), \
             mock.patch.object(self.obj.TVS, "get_eps_names_and_links_forsrc",
                               return_value=(["ep1"], ["plugin://ep1"])), \
             mock.patch.object(self.obj.TVS, "get_src_id", return_value=1), \
             mock.patch("context_ex.ren_eps", return_value=TAG_ERR_OK) as re, \
             mock.patch("context_ex.VideoLib") as vl, \
             mock.patch.object(self.obj, "lib_update") as lu:
            result = self.obj.mnu_brwsren()
        self.assertEqual(result, TAG_MNU_BRWSREN)
        re.assert_called_once_with(self.obj.TVS, 1, "ep2", "ep1", Empty)
        vl.return_value.remove_episode.assert_called_once_with(
            self.obj.TVS.lib_path,
            DOS.join(self.obj.TVS.lib_path, "ep1.strm"),
        )
        lu.assert_called_once_with(path=self.obj.TVS.lib_path)
        self.assertTrue(self.obj.use_changer)

    def test_mnu_brwsren_remove_eps(self):
        self.obj.src = CSRC(["src1"], ["plugin://src1"], [], [])
        with mock.patch("context_ex.sub_menue",
                        side_effect=[0, "ep1", TAG_DLG_PBTREM, Empty]), \
             mock.patch.object(self.obj.TVS, "get_eps_names_and_links_forsrc",
                               return_value=(["ep1"], ["plugin://ep1"])), \
             mock.patch.object(self.obj.TVS, "get_src_id", return_value=1), \
             mock.patch("context_ex.remove_eps", return_value=TAG_ERR_OK) as rme, \
             mock.patch("context_ex.VideoLib") as vl, \
             mock.patch.object(self.obj, "lib_update"):
            result = self.obj.mnu_brwsren()
        self.assertEqual(result, TAG_MNU_BRWSREN)
        rme.assert_called_once_with(self.obj.TVS, 1, "ep1")
        vl.return_value.remove_episode.assert_called_once()

    def test_mnu_brwsren_typ_cancel(self):
        self.obj.src = CSRC(["src1"], ["plugin://src1"], [], [])
        with mock.patch("context_ex.sub_menue", side_effect=[0, "ep1", Empty]), \
             mock.patch.object(self.obj.TVS, "get_eps_names_and_links_forsrc",
                               return_value=(["ep1"], ["plugin://ep1"])), \
             mock.patch.object(self.obj.TVS, "get_src_id", return_value=1), \
             mock.patch("context_ex.ren_eps") as re, \
             mock.patch("context_ex.VideoLib") as vl:
            result = self.obj.mnu_brwsren()
        self.assertEqual(result, TAG_MNU_BRWSREN)
        re.assert_not_called()
        vl.return_value.remove_episode.assert_not_called()

    # --- mnu_updman -----------------------------------------------------
    def test_mnu_updman_cancel(self):
        with mock.patch("context_ex.sub_menue", return_value=-1):
            result = self.obj.mnu_updman()
        self.assertEqual(result, TAG_MNU_BACKMAIN)

    def test_mnu_updman_currtvs(self):
        self.obj.src = CSRC(["src1"], ["plugin://src1"], [], [])
        with mock.patch("context_ex.sub_menue", side_effect=[TAG_DLG_CURRTVS, [0]]), \
             mock.patch.object(self.obj.TVS, "get_upd", return_value=([], [])), \
             mock.patch("context_ex.set_upd_src", return_value=TAG_ERR_OK) as su:
            result = self.obj.mnu_updman()
        self.assertEqual(result, TAG_MNU_BACKMAIN)
        su.assert_called_once_with([], ["src1"], self.obj.TVS)
        self.assertTrue(self.obj.use_changer)

    def test_mnu_updman_exitvs(self):
        with mock.patch("context_ex.sub_menue", return_value=TAG_TTL_EXITVS), \
             mock.patch.object(self.obj, "mnu_showall",
                               return_value=TAG_MNU_TVSMAN) as ms:
            result = self.obj.mnu_updman()
        self.assertEqual(result, TAG_MNU_BACKMAIN)
        ms.assert_called_once()

    def test_mnu_updman_exclude_addon(self):
        self.dialog_return("yesno", True)
        with mock.patch("context_ex.sub_menue",
                        side_effect=[TAG_DLG_EXCLADDON,
                                     "plugin://plugin.video.filmix/"]), \
             mock.patch("context_ex.get_tvs_plugs",
                        return_value=["plugin://plugin.video.filmix/"]), \
             mock.patch("context_ex.exclude_upd_plug",
                        return_value=TAG_ERR_OK) as eu, \
             mock.patch.object(self.obj, "set_tvs") as stvs:
            result = self.obj.mnu_updman()
        self.assertEqual(result, TAG_MNU_BACKMAIN)
        eu.assert_called_once_with("plugin://plugin.video.filmix/")
        stvs.assert_called_once_with(self.obj.TVS.lib_path, self.obj.is_found)
        self.assertTrue(self.obj.use_changer)

    def test_mnu_updman_exclude_addon_confirm_no(self):
        self.dialog_return("yesno", False)
        with mock.patch("context_ex.sub_menue",
                        side_effect=[TAG_DLG_EXCLADDON,
                                     "plugin://plugin.video.filmix/"]), \
             mock.patch("context_ex.get_tvs_plugs",
                        return_value=["plugin://plugin.video.filmix/"]), \
             mock.patch("context_ex.exclude_upd_plug") as eu:
            result = self.obj.mnu_updman()
        self.assertEqual(result, TAG_MNU_BACKMAIN)
        eu.assert_not_called()

    # --- mnu_rescanalls -------------------------------------------------
    def test_mnu_rescanalls_cancel(self):
        self.obj.src = CSRC(["src1"], ["plugin://src1"], [], [])
        with mock.patch("context_ex.sub_menue", return_value=-1), \
             mock.patch("context_ex.rescan_src") as rs:
            result = self.obj.mnu_rescanalls()
        self.assertEqual(result, TAG_MNU_SRCMAN)
        rs.assert_not_called()

    def test_mnu_rescanalls_ok(self):
        self.obj.src = CSRC(["src1"], ["plugin://src1"], [], [])
        self.dialog_return("yesno", True)
        with mock.patch("context_ex.sub_menue", return_value=[0]), \
             mock.patch("context_ex.rescan_src", return_value=TAG_ERR_OK) as rs, \
             mock.patch.object(self.obj, "set_li") as sl, \
             mock.patch("context_ex.VideoLib") as vl, \
             mock.patch.object(self.obj, "lib_clean") as lc, \
             mock.patch.object(self.obj, "lib_update") as lu:
            vl.return_value.eviscerate_tvs.return_value = False
            result = self.obj.mnu_rescanalls()
        self.assertEqual(result, TAG_MNU_SRCMAN)
        rs.assert_called_once_with(self.obj.items, self.obj.TVS, Empty)
        sl.assert_called()
        vl.return_value.eviscerate_tvs.assert_called_once_with(
            self.obj.TVS.lib_path)
        lc.assert_called_once()
        lu.assert_called_once_with(path=LIB.tvsf)
        self.assertTrue(self.obj.use_changer)

    def test_mnu_rescanalls_error_collected(self):
        self.obj.src = CSRC(["src1"], ["plugin://src1"], [], [])
        self.dialog_return("yesno", True)
        with mock.patch("context_ex.sub_menue", return_value=[0]), \
             mock.patch("context_ex.rescan_src", return_value=TAG_ERR_INCINPUT), \
             mock.patch.object(self.obj, "set_li"), \
             mock.patch("context_ex.VideoLib") as vl, \
             mock.patch.object(self.obj, "lib_clean"), \
             mock.patch.object(self.obj, "lib_update"):
            vl.return_value.eviscerate_tvs.return_value = False
            result = self.obj.mnu_rescanalls()
        self.assertEqual(result, TAG_MNU_SRCMAN)
        self.assertTrue(any(c[0] == "Dialog.ok" for c in xbmcgui.dialog_calls))

    def test_mnu_rescanalls_full(self):
        self.obj.src = CSRC(["src1"], ["plugin://src1"], [], [])
        with mock.patch("context_ex.sub_menue") as sm, \
             mock.patch("context_ex.rescan_src", return_value=TAG_ERR_OK) as rs, \
             mock.patch.object(self.obj, "set_li") as sl, \
             mock.patch.object(self.obj, "lib_clean") as lc, \
             mock.patch.object(self.obj, "lib_update") as lu:
            result = self.obj.mnu_rescanalls(full=True)
        self.assertEqual(result, TAG_MNU_SRCMAN)
        sm.assert_not_called()
        rs.assert_called_once()
        sl.assert_called()
        lc.assert_not_called()
        lu.assert_not_called()


class TestChkNew(_PlgMainTestCase):
    """mnu_chknew / _mnu_chknew / mnu_chknewgl / _mnu_chknewgl."""

    def setUp(self):
        super().setUp()
        os.makedirs(LIB.lib, exist_ok=True)
        # SILENTUPD=True (DEFAULT_SETTINGS) routes _mnu_chknew through
        # nextsidx()/mnu_tvsu (real add_tvs); force the sub_menue path.
        self.set_setting("silentupd", False)
        self.obj = _make_plgmain(**_base_attrs())

    # --- _mnu_chknew ----------------------------------------------------
    def test_mnu_chknew_no_new_eps(self):
        with mock.patch("context_ex.updnow") as un, \
             mock.patch.object(self.obj.TVS, "check_new_eps",
                               return_value=([], [], [], [])):
            result = self.obj._mnu_chknew()
        self.assertEqual(result, TAG_MNU_CANCEL)
        un.assert_called_once_with(False)
        self.assertFalse(hasattr(self.obj, "usrc"))
        self.assertTrue(any(c[0] == "Dialog.notification"
                            for c in xbmcgui.dialog_calls))

    def test_mnu_chknew_cancel(self):
        with mock.patch("context_ex.updnow"), \
             mock.patch.object(self.obj.TVS, "check_new_eps",
                               return_value=(["ep1"], ["plugin://ep1"], [], [])), \
             mock.patch("context_ex.sub_menue", return_value=-1):
            result = self.obj._mnu_chknew()
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertFalse(hasattr(self.obj, "usrc"))

    def test_mnu_chknew_ok(self):
        # forced (frc) item → usrc.isf=True → updnow(True) path, no mnu_tvsu
        with mock.patch("context_ex.updnow") as un, \
             mock.patch.object(self.obj.TVS, "check_new_eps",
                               return_value=(["ep1"], ["plugin://ep1"],
                                             ["ep1"], ["plugin://ep1"])), \
             mock.patch("context_ex.sub_menue", return_value=0), \
             mock.patch.object(context_ex.GUI, "go_target"), \
             mock.patch("context_ex.is_wait", return_value=True), \
             mock.patch.object(self.obj, "set_li") as sl:
            result = self.obj._mnu_chknew()
        self.assertEqual(result, TAG_MNU_CANCEL)
        un.assert_any_call(True)
        sl.assert_called()

    def test_mnu_chknew_dedlink(self):
        # menu path (AUTOUPDSRC off) + silent processing: a folder source
        # chosen from the menu whose link is dead is retried
        # TAG_PAR_LNKRETRY times, then excluded so the next loop pass moves
        # on to the next source (no infinite loop)
        self.set_setting("silentupd", True)
        self.set_setting("autoupdsrc", False)
        with mock.patch("context_ex.updnow"), \
             mock.patch.object(self.obj.TVS, "check_new_eps",
                               return_value=([], [], ["ep1"], ["plugin://ep1"])), \
             mock.patch("context_ex.sub_menue", return_value=0), \
             mock.patch.object(self.obj, "set_li"), \
             mock.patch.object(context_ex.GUI, "go_target") as gt, \
             mock.patch("context_ex.is_wait", return_value=False):
            result = self.obj._mnu_chknew()
        self.assertEqual(result, TAG_MNU_CHKNEW)
        self.assertEqual(gt.call_count, context_ex.TAG_PAR_LNKRETRY)
        self.assertEqual(self.obj.usrc.links, [])

    def test_mnu_chknew_dedlink_retry_success(self):
        # a slow server: the first attempt times out (both mechanisms),
        # the retry lands
        self.set_setting("silentupd", True)
        self.set_setting("autoupdsrc", False)
        with mock.patch("context_ex.updnow") as un, \
             mock.patch.object(self.obj.TVS, "check_new_eps",
                               return_value=([], [], ["ep1"], ["plugin://ep1"])), \
             mock.patch("context_ex.sub_menue", return_value=0), \
             mock.patch.object(self.obj, "set_li"), \
             mock.patch.object(context_ex.GUI, "go_target") as gt, \
             mock.patch.object(context_ex.GUI, "go_target_window") as gtw, \
             mock.patch("context_ex.is_wait", side_effect=[False, False, True]):
            result = self.obj._mnu_chknew()
        self.assertEqual(result, TAG_MNU_CANCEL)
        # first attempt: the in-place update and the window switch both
        # fail to move the container; the retry lands
        self.assertEqual(gt.call_count, 2)
        self.assertEqual(gtw.call_count, 1)
        un.assert_any_call(True)

    # --- mnu_chknew -----------------------------------------------------
    def test_mnu_chknew_loop(self):
        self.set_setting("autoupdsrc", True)
        self.set_setting("silentupd", True)
        with mock.patch.object(self.obj, "_mnu_chknew",
                               side_effect=[TAG_MNU_CHKNEW, TAG_MNU_CANCEL]) as mc:
            result = self.obj.mnu_chknew()
        self.assertEqual(result, TAG_MNU_CANCEL)
        self.assertEqual(mc.call_count, 2)

    def test_mnu_chknew_else_branch(self):
        with mock.patch.object(self.obj, "_mnu_chknew",
                               return_value=TAG_MNU_CANCEL) as mc:
            result = self.obj.mnu_chknew(silent=True, shadsl=True)
        self.assertEqual(result, TAG_MNU_CANCEL)
        mc.assert_called_once_with(exsilent=True, exshadu=True, shadow=True)

    # --- mnu_chknewgl ---------------------------------------------------
    def test_mnu_chknewgl_empty(self):
        with mock.patch("context_ex.updnow"), \
             mock.patch("context_ex.global_update_check", return_value=([], [])), \
             mock.patch("context_ex.save_tvs_upd") as st, \
             mock.patch("context_ex.clear_tvs_upd") as ct, \
             mock.patch("context_ex.EmgrControl") as emgr:
            result = self.obj.mnu_chknewgl()
        self.assertEqual(result, TAG_MNU_CANCEL)
        ct.assert_called_once()
        st.assert_not_called()
        emgr.return_value.set_laactt.assert_called_once_with(TAG_ACT_SHADOWUPD)

    def test_mnu_chknewgl_ok(self):
        # AUTOUPDALL+SILENTUPD auto-select would loop forever (ups never
        # empties) — force the interactive sub_menue branch.
        self.set_setting("autoupdall", False)
        item = {"name": "A", "path": "/a", "ups": [["ep1"], ["plugin://ep1"]]}
        with mock.patch("context_ex.updnow"), \
             mock.patch("context_ex.global_update_check", return_value=([item], [])), \
             mock.patch("context_ex.sub_menue", side_effect=[0, -1]), \
             mock.patch.object(self.obj, "set_tvs") as stvs, \
             mock.patch.object(self.obj, "mnu_chknew",
                               return_value=TAG_MNU_CANCEL) as mc, \
             mock.patch("context_ex.is_upd_now", return_value=False), \
             mock.patch("context_ex.save_tvs_upd") as st, \
             mock.patch("context_ex.EmgrControl"):
            result = self.obj.mnu_chknewgl()
        self.assertEqual(result, TAG_MNU_CANCEL)
        stvs.assert_called_once_with("/a", True)
        mc.assert_called_once_with(globalupd=True, silent=False, shadsl=False)
        st.assert_called_once()

    def test_mnu_chknewgl_updreload(self):
        with mock.patch("context_ex.updnow"), \
             mock.patch("context_ex.load_tvs_upd", return_value=([], [])), \
             mock.patch.object(self.obj, "_mnu_chknewgl",
                               return_value=TAG_MNU_CANCEL) as mc, \
             mock.patch("context_ex.clear_tvs_upd") as ct, \
             mock.patch("context_ex.EmgrControl") as emgr:
            result = self.obj.mnu_chknewgl(updreload=True)
        self.assertEqual(result, TAG_MNU_CANCEL)
        mc.assert_called_once_with(True, False, False)
        ct.assert_called_once()
        emgr.assert_not_called()


class TestDBSync(_PlgMainTestCase):
    """mnu_dbsync — Dropbox sync menu."""

    def setUp(self):
        super().setUp()
        os.makedirs(LIB.lib, exist_ok=True)
        self.obj = _make_plgmain(**_base_attrs())
        self.obj.dbx = mock.Mock()

    def test_mnu_dbsync_sviddb_auto(self):
        with mock.patch("context_ex.sub_menue",
                        side_effect=[TAG_TTL_SVIDDB, TAG_TTL_SYNCAUTO]), \
             mock.patch.object(self.obj, "act_sync") as as_, \
             mock.patch("context_ex.EmgrControl") as emgr:
            result = self.obj.mnu_dbsync()
        self.assertEqual(result, TAG_MNU_CANCEL)
        as_.assert_called_once_with(upload=False, download=False, allreports=True,
                                    confirmed=False)
        emgr.return_value.set_laactt.assert_called_once_with(TAG_ACT_SYNC)

    def test_mnu_dbsync_sws_sendch(self):
        with mock.patch("context_ex.sub_menue",
                        side_effect=[TAG_TTL_SWS, TAG_TTL_SYNCSENDCH]), \
             mock.patch.object(self.obj, "act_watchsync") as aw, \
             mock.patch("context_ex.EmgrControl") as emgr:
            result = self.obj.mnu_dbsync()
        self.assertEqual(result, TAG_MNU_CANCEL)
        aw.assert_called_once_with(upload=False, download=False, allreports=True)
        emgr.return_value.set_laactt.assert_called_once_with(TAG_ACT_WATCHSYNC)
        self.obj.dbx.create_watched_info.assert_called_once_with(
            standalone_progress=True)

    def test_mnu_dbsync_locksy(self):
        self.obj.dbx.just_lock.return_value = 0
        self.dialog_return("yesno", True)
        with mock.patch("context_ex.sub_menue", return_value=TAG_TTL_LOCKSY):
            result = self.obj.mnu_dbsync()
        self.assertEqual(result, TAG_MNU_BACKMAIN)
        self.obj.dbx.just_lock.assert_called_once()

    def test_mnu_dbsync_locksy_noconnect(self):
        self.obj.dbx.just_lock.return_value = -1
        self.dialog_return("yesno", True)
        with mock.patch("context_ex.sub_menue", return_value=TAG_TTL_LOCKSY):
            result = self.obj.mnu_dbsync()
        self.assertEqual(result, TAG_MNU_BACKMAIN)
        self.assertTrue(any(c[0] == "Dialog.notification"
                            for c in xbmcgui.dialog_calls))

    def test_mnu_dbsync_locksy_locked(self):
        self.obj.dbx.just_lock.return_value = -2
        self.dialog_return("yesno", True)
        with mock.patch("context_ex.sub_menue", return_value=TAG_TTL_LOCKSY):
            result = self.obj.mnu_dbsync()
        self.assertEqual(result, TAG_MNU_BACKMAIN)
        self.assertTrue(any(c[0] == "Dialog.ok" for c in xbmcgui.dialog_calls))

    def test_mnu_dbsync_locksy_no(self):
        # Regression: declining the lock confirmation must return
        # to the main menu, NOT fall through into the sync-mode submenu
        # (where "Upload" would run an unintended act_watchsync).
        self.dialog_return("yesno", False)
        with mock.patch("context_ex.sub_menue", return_value=TAG_TTL_LOCKSY):
            result = self.obj.mnu_dbsync()
        self.assertEqual(result, TAG_MNU_BACKMAIN)
        self.obj.dbx.just_lock.assert_not_called()

    def test_mnu_dbsync_unlock_nocorr(self):
        # Regression: corrReset must not stay -1 (truthy) ->
        # un_lock ran even without corruption; now it must not.
        self.obj.dbx.get_corrupted.return_value = 0
        self.obj.dbx.un_lock.return_value = True
        with mock.patch("context_ex.sub_menue", return_value=TAG_TTL_SYNCUNLOCK):
            result = self.obj.mnu_dbsync()
        self.assertEqual(result, TAG_MNU_BACKMAIN)
        self.obj.dbx.un_lock.assert_not_called()

    def test_mnu_dbsync_unlock_corrupted(self):
        self.obj.dbx.get_corrupted.return_value = 1
        self.obj.dbx.get_addon_uid.return_value = 1
        self.obj.dbx.un_lock.return_value = True
        self.dialog_return("yesno", True)
        with mock.patch("context_ex.sub_menue", return_value=TAG_TTL_SYNCUNLOCK), \
             mock.patch.object(self.obj, "act_sync") as as_, \
             mock.patch("context_ex.EmgrControl"):
            result = self.obj.mnu_dbsync()
        self.assertEqual(result, TAG_MNU_CANCEL)
        as_.assert_called_once_with(upload=True, download=False, allreports=True,
                                    confirmed=True)
        self.obj.dbx.un_lock.assert_called_once_with(reset_corr=True)

    def test_mnu_dbsync_unlock_other(self):
        self.obj.dbx.get_corrupted.return_value = 1
        self.obj.dbx.get_addon_uid.return_value = 2
        self.obj.dbx.un_lock.return_value = True
        self.dialog_return("yesno", True)
        with mock.patch("context_ex.sub_menue", return_value=TAG_TTL_SYNCUNLOCK):
            result = self.obj.mnu_dbsync()
        self.assertEqual(result, TAG_MNU_BACKMAIN)
        self.obj.dbx.un_lock.assert_called_once_with(reset_corr=True)

    def test_mnu_dbsync_other(self):
        with mock.patch("context_ex.sub_menue", return_value=TAG_MNU_CANCEL):
            result = self.obj.mnu_dbsync()
        self.assertEqual(result, TAG_MNU_BACKMAIN)


if __name__ == "__main__":
    unittest.main()
