# tests/test_gui.py
"""Unit tests for resources/lib/kodi/gui.py (dialogs + builtin actions)."""

from __future__ import annotations

import importlib
import os
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmc
import xbmcgui

from resources.lib.exceptions import AddonError
from resources.lib.kodi import gui
from resources.lib.kodi.addon import CAddon


class TestGuiImportTime(helpers.AddonTestCase):
    def test_importing_gui_does_not_touch_the_addon(self):
        # gui.py must not resolve addon.name at module level: the import
        # itself would then need the addon to be registered, and a service
        # start inside the install window dies at import, before the addon
        # manager has the id.  A library module must not have side effects
        # that need runtime state: the caption is resolved when a dialog is
        # shown, and an unregistered addon fails at that point, not at import.
        saved = CAddon._addon_instance
        CAddon._addon_instance = None
        try:
            with mock.patch('xbmcaddon.Addon',
                            side_effect=RuntimeError('Unknown addon id')):
                importlib.reload(gui)
                with self.assertRaises(AddonError):
                    gui.default_caption()
        finally:
            CAddon._addon_instance = saved
            importlib.reload(gui)

    def test_default_caption_is_the_addon_name(self):
        self.assertEqual(gui.default_caption(), 'Add to Lib')


class TestGuiMessages(helpers.AddonTestCase):
    def test_msg_notification(self):
        gui.msg("Title", "Text")
        self.assertTrue(
            any(
                c[0] == "Dialog.notification" and c[1] == "Title" and c[2] == "Text"
                for c in xbmcgui.dialog_calls
            )
        )

    def test_msgf_with_type(self):
        gui.msgf("T", "M", xbmcgui.NOTIFICATION_ERROR)
        self.assertTrue(
            any(
                c[0] == "Dialog.notification"
                and c[1] == "T"
                and c[2] == "M"
                and c[3] == xbmcgui.NOTIFICATION_ERROR
                for c in xbmcgui.dialog_calls
            )
        )


class TestGuiDialogs(helpers.AddonTestCase):
    def test_dlg_ok_no_skins(self):
        self.set_setting("useskins", False)
        self.dialog_return("ok", True)
        self.assertTrue(gui.dlg_ok("Text1", "Text2"))
        # v19 deprecated line2/line3: text2 is folded into the multi-line
        # message ("Text1\nText2")
        self.assertTrue(
            any(
                c[0] == "Dialog.ok"
                and c[1] == "Add to Lib"
                and c[2] == "Text1" + gui.NewLine + "Text2"
                for c in xbmcgui.dialog_calls
            )
        )

    def test_dlg_yn_no_skins(self):
        self.set_setting("useskins", False)
        self.dialog_return("yesno", True)
        self.assertTrue(gui.dlg_yn("Q"))
        self.assertTrue(any(c[0] == "Dialog.yesno" for c in xbmcgui.dialog_calls))

    def test_dlg_in(self):
        self.dialog_return("input", "answer")
        self.assertEqual(gui.dlg_in("Title"), "answer")

    def test_dlg_sel_no_skins(self):
        self.set_setting("useskins", False)
        self.dialog_return("select", 2)
        self.assertEqual(gui.dlg_sel(["a", "b", "c"]), 2)

    def test_dlg_selmul_no_skins_empty(self):
        self.set_setting("useskins", False)
        self.dialog_return("select", -1)
        self.assertEqual(gui.dlg_selmul(["a", "b", "c"], "*"), [])


class TestGuiBuiltins(helpers.AddonTestCase):
    def test_builtin_actions(self):
        gui.back()
        gui.refresh()
        gui.open_set()
        gui.go_target("plugin://x")
        gui.close_dlgs()
        gui.lib_update("path")
        gui.lib_clean()
        cmds = [c[0] for c in xbmc.builtin_calls]
        self.assertIn("Action(Back)", cmds)
        self.assertIn("Container.Refresh", cmds)
        self.assertIn("Addon.OpenSettings(context.addtolib)", cmds)
        self.assertIn("container.update(plugin://x)", cmds)
        self.assertIn("Dialog.Close(all, true)", cmds)
        self.assertIn("UpdateLibrary(video, path)", cmds)
        self.assertIn("CleanLibrary(video)", cmds)


class TestAuthDialogUrl(helpers.AddonTestCase):
    """Google/Dropbox auth dialogs show the authorize URL on page 1
    (control 702) and hide it on the other pages."""

    class _Ctl:
        def __init__(self):
            self.text = None
            self.visible = True
            self.image = None

        def setText(self, t):
            self.text = t

        def setLabel(self, t):
            self.label = t

        def setVisible(self, v):
            self.visible = v

        def setImage(self, path):
            self.image = path

    class _FakeXml:
        def __init__(self):
            self.ctls = {}
            self.stopped = False

        def getControl(self, cid):
            if cid not in self.ctls:
                self.ctls[cid] = TestAuthDialogUrl._Ctl()
            return self.ctls[cid]

        def stop(self):
            self.stopped = True

    def _dlg(self, cls, page, url="https://accounts.google.com/o/oauth2/device/code?user_code=ABC", qr=""):
        dlg = cls.__new__(cls)  # skip __init__ (needs a Kodi window)
        dlg.page = page
        dlg.code = "ABC"
        dlg.url = url
        dlg.qr = qr
        dlg.caption = "cap"
        dlg.text = "txt"
        dlg.b0 = dlg.b1 = dlg.b2 = dlg.b3 = ""
        return dlg

    def test_gdrive_page1_shows_url(self):
        dlg = self._dlg(gui.DlgGDriveX, 1)
        xml = self._FakeXml()
        dlg.onInit(xml)
        self.assertEqual(xml.getControl(702).text, dlg.url)
        self.assertTrue(xml.getControl(702).visible)

    def test_gdrive_page2_hides_url(self):
        dlg = self._dlg(gui.DlgGDriveX, 2)
        xml = self._FakeXml()
        dlg.onInit(xml)
        self.assertFalse(xml.getControl(702).visible)

    def test_dropbox_page1_shows_url(self):
        dlg = self._dlg(gui.DlgDropboxX, 1)
        xml = self._FakeXml()
        dlg.onInit(xml)
        self.assertEqual(xml.getControl(702).text, dlg.url)
        self.assertTrue(xml.getControl(702).visible)

    def test_dropbox_page2_hides_url(self):
        dlg = self._dlg(gui.DlgDropboxX, 2)
        xml = self._FakeXml()
        dlg.onInit(xml)
        self.assertFalse(xml.getControl(702).visible)

    def test_dropbox_page1_sets_qr_image(self):
        dlg = self._dlg(gui.DlgDropboxX, 1, qr="qr_1.png")
        xml = self._FakeXml()
        dlg.onInit(xml)
        self.assertEqual(xml.getControl(703).image, "qr_1.png")
        self.assertTrue(xml.getControl(703).visible)

    def test_dropbox_page1_hides_qr_without_path(self):
        dlg = self._dlg(gui.DlgDropboxX, 1)
        xml = self._FakeXml()
        dlg.onInit(xml)
        self.assertFalse(xml.getControl(703).visible)

    def test_dropbox_page2_hides_qr(self):
        dlg = self._dlg(gui.DlgDropboxX, 2, qr="qr_1.png")
        xml = self._FakeXml()
        dlg.onInit(xml)
        self.assertFalse(xml.getControl(703).visible)

    def test_gdrive_page1_sets_qr_image(self):
        dlg = self._dlg(gui.DlgGDriveX, 1, qr="qr_1.png")
        xml = self._FakeXml()
        dlg.onInit(xml)
        self.assertEqual(xml.getControl(703).image, "qr_1.png")
        self.assertTrue(xml.getControl(703).visible)

    def test_gdrive_page2_hides_qr(self):
        dlg = self._dlg(gui.DlgGDriveX, 2, qr="qr_1.png")
        xml = self._FakeXml()
        dlg.onInit(xml)
        self.assertFalse(xml.getControl(703).visible)


class TestRelayWatch(helpers.AddonTestCase):
    """The dialog's background relay watch: a code posted on the phone
    closes the dialog with result 4, no button press needed."""

    class _FakeRelay:
        def __init__(self, code):
            self._code = code

        def wait_code(self, timeout):
            return self._code

    def _dlg(self, page, relay):
        dlg = gui.DlgDropboxX.__new__(gui.DlgDropboxX)
        dlg.page = page
        dlg.code = ""
        dlg.url = "http://x/"
        dlg.qr = ""
        dlg.caption = "cap"
        dlg.text = "txt"
        dlg.b0 = dlg.b1 = dlg.b2 = dlg.b3 = ""
        dlg.relay = relay
        dlg._watch_thread = None
        return dlg

    def test_watch_closes_dialog_with_code(self):
        dlg = self._dlg(2, self._FakeRelay("code-42"))
        xml = TestAuthDialogUrl._FakeXml()
        dlg.onInit(xml)
        self.assertIsNotNone(dlg._watch_thread)
        dlg._watch_thread.join(2.0)
        self.assertFalse(dlg._watch_thread.is_alive())
        self.assertEqual(dlg.result, 4)
        self.assertEqual(dlg.rescode, (4, "code-42"))
        self.assertTrue(xml.stopped)

    def test_watch_not_started_without_relay(self):
        dlg = self._dlg(2, None)
        xml = TestAuthDialogUrl._FakeXml()
        dlg.onInit(xml)
        self.assertIsNone(dlg._watch_thread)

    def test_watch_not_started_on_success_page(self):
        dlg = self._dlg(3, self._FakeRelay("code-42"))
        xml = TestAuthDialogUrl._FakeXml()
        dlg.onInit(xml)
        self.assertIsNone(dlg._watch_thread)


class TestAuthItems(helpers.AddonTestCase):
    """_auth_items: one relay base per address, manual entry, cancel last."""

    def test_bases_then_manual_then_cancel(self):
        items = gui._auth_items(['http://a:1/', 'http://b:2/'])
        self.assertEqual(len(items), 4)
        self.assertTrue(items[0].endswith('http://a:1/'))
        self.assertTrue(items[1].endswith('http://b:2/'))
        self.assertEqual(items[2], gui.addon.tlraw(gui.TAG_DLG_AUTHMANUAL))
        self.assertEqual(items[3], gui.addon.tlraw(gui.TAG_MNU_CANCEL))

    def test_empty_bases_is_manual_and_cancel(self):
        items = gui._auth_items([])
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0], gui.addon.tlraw(gui.TAG_DLG_AUTHMANUAL))
        self.assertEqual(items[1], gui.addon.tlraw(gui.TAG_MNU_CANCEL))


class TestQrImageFile(helpers.AddonTestCase):
    """qr_image_path/drop_qr_image: real PNG bytes in the mock temp dir."""

    def test_roundtrip_writes_and_deletes_png(self):
        path = gui.qr_image_path('https://example.test/authorize?x=1')
        self.assertTrue(path)
        with open(path, 'rb') as f:
            self.assertEqual(f.read(8), b'\x89PNG\r\n\x1a\n')
        gui.drop_qr_image(path)
        self.assertFalse(os.path.exists(path))

    def test_failure_returns_empty(self):
        self.assertEqual(gui.qr_image_path(''), '')
        gui.drop_qr_image('')  # must not raise
        gui.drop_qr_image(os.path.join(self.profile, 'no-such.png'))


class TestDlgNowPlayRegistry(helpers.AddonTestCase):
    """Owner-reported bug: a stalled playback (error / blocked by copyright
    holder) left the "Now playing" window hung forever; the next episode's
    window could not replace it and showed the FIRST episode's info."""

    class _FakeXml:
        def __init__(self):
            self.stopped = False
        def stop(self):
            self.stopped = True
        def getControl(self, cid):
            class _Ctl:
                def setText(self, t): self.text = t
                def setImage(self, i): self.image = i
            return _Ctl()

    def setUp(self):
        super().setUp()
        dlg = gui.DlgNowPlayX
        dlg._active_xml = None  # clean registry between tests

    def tearDown(self):
        gui.DlgNowPlayX._active_xml = None
        super().tearDown()

    def test_new_instance_closes_previous_hung_window(self):
        dlg = gui.DlgNowPlayX
        old_xml = self._FakeXml()
        dlg._active_xml = old_xml  # simulate a hung window from episode 1
        # a new episode's dialog must close it before opening
        dlg._close_previous()
        self.assertTrue(old_xml.stopped)
        self.assertIsNone(dlg._active_xml)

    def test_time_bomb_does_not_touch_replaced_window(self):
        # episode 1's time_bomb fires AFTER episode 2 replaced the window:
        # it must NOT stop episode 2's window
        dlg = gui.DlgNowPlayX
        old_xml = self._FakeXml()
        new_xml = self._FakeXml()
        dlg._active_xml = new_xml
        inst = dlg.__new__(dlg)  # skip __init__ (no Kodi window needed)
        inst.time_bomb(old_xml, showtime=0, stop_if=None)
        self.assertFalse(new_xml.stopped)  # the new window survives
        self.assertIs(old_xml.stopped, False)  # old_xml.stop() not called by time_bomb

    def test_time_bomb_stops_own_window(self):
        dlg = gui.DlgNowPlayX
        own_xml = self._FakeXml()
        dlg._active_xml = own_xml
        inst = dlg.__new__(dlg)
        inst.time_bomb(own_xml, showtime=0, stop_if=None)
        self.assertTrue(own_xml.stopped)
        self.assertIsNone(dlg._active_xml)


class TestCProgress(helpers.AddonTestCase):
    def test_step_maxnum_zero_no_crash(self):
        # Regression : CProgress(0) + step() must not
        # ZeroDivisionError - callers do not promise to exit before stepping.
        from resources.lib.kodi.progress import CProgress
        p = CProgress(0, bg=True)
        p.show("T", "M")
        p.step()  # must not raise
        p.step("more", 2)

    def test_step_normal(self):
        from resources.lib.kodi.progress import CProgress
        p = CProgress(2, bg=True)
        p.show("T", "M")
        p.step()
        p.step()
        # 2/2 -> 100%
        self.assertTrue(
            any(c[0] == "DialogProgressBG.update" and c[1] == 100
                for c in xbmcgui.dialog_calls)
        )

    def test_del_partially_constructed_no_crash(self):
        # Regression : __del__ must not AttributeError in the
        # GC when __init__ raised before self._pbar was assigned.
        from resources.lib.kodi.progress import CProgress
        p = CProgress.__new__(CProgress)  # skip __init__ entirely
        p.__del__()  # must not raise

    def test_thrd_is_daemon(self):
        # Regression : a non-daemon worker thread keeps the
        # Python interpreter alive on addon unload; daemon threads die
        # with the process.
        import threading
        from resources.lib.kodi.gui import Thrd
        started = threading.Event()

        def worker():
            started.set()

        t = Thrd(worker)
        self.assertTrue(t.daemon)
        started.wait(2)
        self.assertTrue(started.is_set())