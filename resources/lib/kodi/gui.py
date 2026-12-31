# resources/lib/kodi/gui.py
from __future__ import annotations
#
#     Copyright (C) 2016 Taifxx
#     Copyright (C) 2026 Day-Anger
#
#    This program is free software: you can redistribute it and/or modify
#    it under the terms of the GNU General Public License as published by
#    the Free Software Foundation, either version 3 of the License, or
#    (at your option) any later version.
#
#    This program is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU General Public License for more details.
#
#    You should have received a copy of the GNU General Public License
#    along with this program. If not, see <http://www.gnu.org/licenses/>.
#
########## GUI:

### Import modules ...
from typing import Any
from resources.lib.constants import (
    Empty, NewLine, TAG_DLG_AUTHMANUAL, TAG_DLG_AUTHRELAY, TAG_DLG_AUTHTITLE,
    TAG_DLG_DBXP1, TAG_DLG_DBXP2, TAG_DLG_DBXP3, TAG_DLG_DBXP4, TAG_DLG_DBXP5,
    TAG_DLG_DBXPEC, TAG_DLG_GDXP1, TAG_DLG_GDXP2, TAG_DLG_GDXP3, TAG_DLG_GDXP4, TAG_MNU_CANCEL, TAG_MNU_NO, TAG_MNU_OK, TAG_MNU_YES,
    TAG_PAR_MNUCOLORFORMAT, TAG_PAR_SCRIPT_ID,
    TAG_PAR_XMLW_DROPBOX, TAG_PAR_XMLW_GDRIVE, TAG_PAR_XMLW_NOWPLAYDLG, TAG_PAR_XMLW_OKDLG,
    TAG_PAR_XMLW_RESUMEDLG, TAG_PAR_XMLW_SELDLG, TAG_PAR_XMLW_SELDLGSUB, TAG_PAR_XMLW_YESNODLG, TAG_TTL_DBXCANCEL,
    TAG_TTL_DBXKEYB, TAG_TTL_DBXOK, TAG_TTL_DBXOPEN,
    TAG_TTL_DBXTTL, TAG_TTL_GDTTL,
)
from resources.lib.utils.tools import wait
from resources.lib.utils import qr as QRGEN
from .un import addon, tla
import resources.lib.repositories.dos as DOS
import resources.lib.services.relay as RELAY
import secrets
import threading
import time
import webbrowser
import xbmc
import xbmcgui
import xbmcvfs

#: how long the dialog's relay watch waits for the phone to post the
#: code before giving up (the user can still enter it manually)
RELAY_WATCH_TIMEOUT = 300.0
RELAY_CLOSE_RETRY_SECONDS = 2.0
# how long to wait for a queued Dialog.Close to land before forcing stop()
RELAY_CLOSE_WATCHDOG = 3.0

# Kodi window IDs
_WIN_FULLSCREENVIDEO = 12005
# 12901 is WINDOW_DIALOG_VIDEO_OSD (the video OSD overlay);
# the VideoInfo dialog is 12003 (WINDOW_DIALOG_VIDEOINFO).
_WIN_DIALOG_VIDEOINFO = 12003

#: getCurrentWindowDialogId() values meaning "no modal dialog open"
#: (observed on-box convention - anything else is an open dialog,
#: whatever its kind, no per-version ID table needed)
_NO_DIALOG_IDS = frozenset({0, 9999})


def dlg_any_open() -> bool:
    """True while any modal Kodi dialog is open (e.g. the system resume
    dialog) - callers wait it out instead of guessing timings. Our own
    dialogs are never open at the caller's point."""
    try:
        return xbmcgui.getCurrentWindowDialogId() not in _NO_DIALOG_IDS
    except Exception:
        return False


### Defaults ...
def default_caption() -> str:
    """The caption a dialog gets when the caller does not name one.

    Resolved when a dialog is shown, not when the module is imported.  gui.py
    is imported by the whole addon, so a module-level `addon.name` makes the
    import itself depend on the addon being registered - and the import dies
    inside the install window, before the addon manager has the id.  A library
    module must not have side effects that need runtime state.
    """
    return addon.name


DEF_SCRIPT  = TAG_PAR_SCRIPT_ID

### Message ...
NOT_INFO    = xbmcgui.NOTIFICATION_INFO
NOT_WARNING = xbmcgui.NOTIFICATION_WARNING
NOT_ERROR   = xbmcgui.NOTIFICATION_ERROR


def msg(title, text=Empty): return xbmcgui.Dialog().notification(title, text)


def msgf(title, text=Empty, nottype=NOT_INFO): return xbmcgui.Dialog().notification(title, text, nottype)


### Dialogs ...
def dlg_ok(text1, text2=Empty, title=Empty):
    if addon.USESKINS:
        return DlgOkX(text1, text2, title if title else default_caption())
    # v19 deprecated line2/line3: pass a single multi-line message
    message = text1 if not text2 else text1 + NewLine + text2
    return xbmcgui.Dialog().ok(title if title else default_caption(), message)


def dlg_yn(text1, text2=Empty, title=Empty):
    if addon.USESKINS:
        return DlgYesNoX(text1, text2, title if title else default_caption()).yes
    # v19 deprecated line2/line3: pass a single multi-line message
    message = text1 if not text2 else text1 + NewLine + text2
    return xbmcgui.Dialog().yesno(title if title else default_caption(), message)


def dlg_in(title=Empty, default=Empty): return xbmcgui.Dialog().input(title if title else default_caption(), default)


def dlg_innum(title=Empty, default=Empty):
    return xbmcgui.Dialog().numeric(0, title if title else default_caption(), default)

#: QR image target edge, px (TV screens: keeps v11+quiet at ~3 px/module)
QR_TARGET_PX = 220


def qr_image_path(url: str) -> str:
    """Render url as a QR PNG in special://temp. Returns the path or Empty.

    Best-effort by design: any failure degrades to the text-only dialog.
    special://temp is local storage on every Kodi platform, so a plain
    binary write is correct here (no VFS sources involved).
    """
    try:
        matrix, _version = QRGEN.qr_matrix(url)
        scale = max(2, QR_TARGET_PX // (len(matrix) + 8))
        data = QRGEN.qr_png_bytes(url, scale=scale, quiet=4)
    except Exception as err:
        # reason only, never the URL (it carries an OAuth token)
        xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][gui] qr encode err: [{err}]', xbmc.LOGWARNING)
        return Empty
    try:
        path = xbmcvfs.translatePath(f'special://temp/qr_{secrets.token_hex(4)}.png')
        DOS.mkdirs(DOS.gettail(path))
        with open(path, 'wb') as qr_file:
            qr_file.write(data)
        return path
    except Exception as err:
        xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][gui] qr save err: [{err}]', xbmc.LOGWARNING)
        return Empty


def drop_qr_image(path: str) -> None:
    if not path:
        return
    if DOS.probe_relative(path, 'drop_qr_image'):
        return
    try:
        xbmcvfs.delete(path)
    except Exception:
        pass


def _auth_items(bases: list[str]) -> list[str]:
    """Choice items: one relay base per address, manual last, cancel
    last of all (Back/Esc also cancels via dlg_sel returning -1)."""
    items = [f'{addon.tlraw(TAG_DLG_AUTHRELAY)}: {base}' for base in bases]
    items.append(addon.tlraw(TAG_DLG_AUTHMANUAL))
    items.append(addon.tlraw(TAG_MNU_CANCEL))
    return items


def _dlg_dropbox_pages(shown_url, relay) -> tuple[str, bool]:
    """Return (code, cancelled).

    `cancelled` is True when the user dismissed the dialog on purpose.
    That is not a failure and must never raise the "check the code" page -
    only a completed run that received no code is an error.
    """
    qr_path = qr_image_path(shown_url)
    try:
        result = DlgDropboxX(url=shown_url, qr=qr_path, relay=relay).result
        if not result : return Empty, True
        if result == 4:
            # code arrived on the phone while page 1 was open
            return relay.wait_code(0), False
        if result == 1:
            if relay is not None:
                code = relay.wait_code(0)
                if code:
                    return code, False  # submitted on the phone: skip typing
            webbrowser.open(shown_url)
            code = Empty
            while True: 
                if relay is not None:
                    code = relay.wait_code(0)
                    if code:
                        return code, False
                result, code = DlgDropboxX(2, code, relay=relay).rescode
                if not result  : return Empty, True
                if result == 4 : return code, False  # relay code arrived while page 2 was open
                if result == 1 : code = dlg_in()
                if result == 3 : 
                    if not code : code = addon.tlraw(TAG_DLG_DBXPEC) 
                    else        : return code, False
        return Empty, True  # unreachable: the loop only exits via return
    finally:
        drop_qr_image(qr_path)


def _dlg_dropbox_relay(authorize_url: str, relay: RELAY.AuthRelay) -> str:
    """Relay path: per-address choice, then the usual pages. The choice
    is always shown - with no bases it is a single Manual item, so the
    user sees that the relay found nothing usable instead of wondering
    where the choice went. The live relay stays up for fast pickup even
    on manual entry."""
    bases = relay.reachable_bases()
    if not bases:
        xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][gui] relay found no candidate addresses, manual mode',
                 xbmc.LOGINFO)
    items = _auth_items(bases)
    choice = dlg_sel(items, title=addon.tlraw(TAG_DLG_AUTHTITLE), itm_pos=0)
    # the index only: an item string carries the relay address
    xbmc.log(
        f'[{TAG_PAR_SCRIPT_ID}][gui] relay choice index {choice} of '
        f'{len(items)} ({len(bases)} relay candidate(s))', xbmc.LOGINFO,
    )
    if choice < 0 or choice == len(items) - 1:
        return Empty, True  # user cancelled the choice
    if choice < len(bases):
        return _dlg_dropbox_pages(bases[choice], relay)
    return _dlg_dropbox_pages(authorize_url, relay)

# dlg_selNoSkin removed - dead code (zero callers)


def dlg_sel (sargs: list, title=Empty, lnmsg=Empty, itm_pos=0) -> int:
    if not title:
        title = default_caption()
    if addon.USESKINS:
        if lnmsg:
            return DlgSelX(lnmsg, title, sargs).position
        else:
            return DlgSelXSub(title, sargs, set_itm_pos=itm_pos).position
    else:
        return xbmcgui.Dialog().select(title, sargs, preselect=itm_pos)


def dlg_resume (sargs: list, title=Empty) -> int:
    _title = title if title else default_caption()
    if addon.USESKINS:
        return DlgSelXSub(_title, sargs, xml_file=TAG_PAR_XMLW_RESUMEDLG).position
    return xbmcgui.Dialog().select(_title, sargs)
    

def dlg_selmul (sargs: list, sel_mark: str, title=Empty, sel_def: list | None = None, reset_itm=Empty) -> list:
    if not title : title = default_caption()
    marks_list = dict()
    res_list   = []
    sel_appr   = 0  
    
    if reset_itm:
        sargs = [reset_itm] + sargs
        sel_appr = 1 
    
    if sel_def:
        for idx, itm in enumerate(sargs):
            if itm in sel_def : marks_list.update({idx:sel_mark}); res_list.append(idx-sel_appr) 
    
    idx = 0 
    
    while idx != -1:
        sargs_list = []
        for aidx, arg in enumerate(sargs) : sargs_list.append(marks_list.get(aidx, Empty) + arg)
        
        idx = dlg_sel(sargs_list, title, itm_pos=idx)  
        if idx == len(sargs_list) - 1 : idx = -1
        elif idx == 0 and reset_itm:
            is_unselect = bool(marks_list)
            marks_list.clear()
            res_list = []
            if not is_unselect:
                for sidx, itm in enumerate(sargs[1:-1]): 
                    marks_list.update({sidx+1:sel_mark})
                    res_list.append(sidx)  
         
        if idx != -1 :
            if idx == 0 and reset_itm : continue
            if  marks_list.get (idx, False):
                res_list.remove(idx-sel_appr)
                marks_list.pop (idx)
            else:
                res_list.append(idx-sel_appr)
                marks_list.update({idx:sel_mark})
             
    return res_list

### Actions ...
# conok removed - dead code (zero callers)





def back(): return xbmc.executebuiltin('Action(Back)', True)


def refresh(): return xbmc.executebuiltin('Container.Refresh')


def open_set(): return xbmc.executebuiltin(f'Addon.OpenSettings({DEF_SCRIPT})', False)


def go_target(link): return xbmc.executebuiltin(f'container.update({link})')


def go_window(window: str = 'Videos'):
    """Switch to a window without touching its content."""
    return xbmc.executebuiltin(f'ActivateWindow({window})')


def go_target_window(link, window: str = 'Videos'):
    """Open a link in a named window.

    Container.Update is delivered to the window that is current when the
    builtin is dispatched.  Right after a modal dialog of this addon has
    closed, that is still the dialog - the message is swallowed and the
    container never moves.  ActivateWindow does not depend on the current
    window, so it is the reliable way out of a dialog.
    """
    return xbmc.executebuiltin(f'ActivateWindow({window}, "{link}")')


def close_dlgs(): return xbmc.executebuiltin('Dialog.Close(all, true)')


def lib_update (path=Empty, wait=True) -> None:

    if path : uscr = f'UpdateLibrary(video, {path})'
    else    : uscr = 'UpdateLibrary(video)'
    try:
        # A sync does not wait for the scan: the walk of a big library takes
        # minutes, and the run has to release the cloud lock before that.
        xbmc.executebuiltin(uscr, wait)
    except Exception as e:
        xbmc.log(f'[{TAG_PAR_SCRIPT_ID}] lib_update.Exception [{e}]', xbmc.LOGWARNING)
    
def lib_clean (path=Empty) -> None:
    if path : uscr = f'CleanLibrary(video, {path})' 
    else    : uscr = 'CleanLibrary(video)' 
    try:
        xbmc.executebuiltin(uscr, True)
    except Exception as e:
        xbmc.log(f'[{TAG_PAR_SCRIPT_ID}] lib_clean.Exception [{e}]', xbmc.LOGWARNING)

### Service ...
# serviceOn removed - dead code (zero callers; act_startsrv uses
# GUI.Thrd(srv.service) directly)


### Player ...
def stop_play(): return xbmc.executebuiltin('PlayerControl(Stop)', True)


def focus_payer(): return xbmc.executebuiltin('ActivateWindow(fullscreenvideo)')


def focus_payer_c(): return xbmc.executebuiltin('ActivateWindow(videoset)')

# PlayMedia removed - dead code (zero callers)

    
#### NEW GUI ...

### Dialogs tmpl ...
class CAltDTmpl:
    def __init__(self, xml_file: str, modal: bool = True, def_skin: bool = False) -> None:
        skin = 'Default' if def_skin else addon.SKIN
        # a temporary without a saved reference dies in GC right
        # after show(); all callers are modal
        self._CAltDTmpl(xml_file, addon.path, skin, parent=self).doModal()
        
    
    ## Reload interface ...
    def onInit(self, xml) -> None: xml.re_init()
    def onClick(self, control_id, xml) -> None: xml.re_click(control_id)
    def onAction(self, action, xml) -> None: xml.re_action(action)
    def onFocus(self, control_id, xml) -> None: xml.re_focus(control_id)
    def start(self, xml) -> None: xml.show()
    
    class _CAltDTmpl(xbmcgui.WindowXMLDialog):
        def __init__(self, *args, **kwargs) -> None:
            self.parent: Any = kwargs.pop('parent', None)
            # Forward xml_filename/scriptPath/skin to the real WindowXMLDialog.
            # Previous code dropped them (WindowXMLDialog.__init__(self) with no args)
            # вЂ“ it happened to work via C++ fallback but is fragile and hides the
            # intended skin file. Forwarding makes DialogHelp and all CAltDTmpl
            # dialogs explicit about which XML they load.
            try:
                xbmcgui.WindowXMLDialog.__init__(self, *args, **kwargs)
            except TypeError as e:
                # Fallback for the old zero-arg call if Kodi's wrapper is strict
                import xbmc as _xbmc
                _xbmc.log(f"[{TAG_PAR_SCRIPT_ID}][gui] WindowXMLDialog.__init__ forward failed {e} args={args} kwargs={kwargs}", _xbmc.LOGWARNING)
                xbmcgui.WindowXMLDialog.__init__(self) 
        
        def stop(self) -> None: self.close()
        def start(self) -> None: self.parent.start(self)
        def onInit(self) -> None: self.parent.onInit(self)
        def onClick(self, control_id) -> None: self.parent.onClick(control_id, self)
        def onAction(self, action) -> None: self.parent.onAction(action, self)
        def onFocus(self, control_id) -> None: self.parent.onFocus(control_id, self)
        
        def re_action(self, action) -> None: xbmcgui.WindowXMLDialog.onAction(self, action)
        def re_click(self, control_id) -> None: xbmcgui.WindowXMLDialog.onClick(self, control_id)
        def re_focus(self, control_id) -> None: xbmcgui.WindowXMLDialog.onFocus(self, control_id)
        def re_init(self) -> None: xbmcgui.WindowXMLDialog.onInit(self)

### Dialogs ...
class DlgSelX (CAltDTmpl):
    def __init__(self, lnmsg: str, caption: str, sargs: list) -> None:
        self.caption  = caption
        self.sargs    = sargs
        self.lnmsg    = lnmsg     
        self.position = -1
        CAltDTmpl.__init__(self, xml_file=TAG_PAR_XMLW_SELDLG)
    
    def onInit(self, xml) -> None:
        xml.getControl(100).setLabel(self.caption)
        xml.getControl(200).addItems(self.sargs)
        if not addon.DIMBCKG : xml.getControl(90).setVisible(False)
        if self.lnmsg != Empty:
            _label = (TAG_PAR_MNUCOLORFORMAT % (addon.COLOR, self.lnmsg)
                      if addon.COLORIZE else self.lnmsg)
            xml.getControl(150).setLabel(_label)
        xml.setFocusId(200)

    def onClick(self, control_id, xml) -> None: 
        self.position = xml.getControl(200).getSelectedPosition()
        xml.getControl(2).setVisible(False)
        self.resetback(xml)
        xml.stop()
    
    def onAction(self, action, xml) -> None:
        ## ESC, BackSpace action ...
        nav_back = [10, 92]
        ## Left, Right action ...
        nav_l = 1     
        nav_r = 2
        
        c_id = action.getId() 
        if c_id in nav_back : self.position = len(self.sargs) - 1 
        # nav keys on an empty control: there is no item to select
        elif c_id == nav_l and xml.getControl(200).size() : xml.getControl(200).selectItem(0) 
        elif c_id == nav_r and xml.getControl(200).size() : xml.getControl(200).selectItem(xml.getControl(200).size()-1)
        self.resetback(xml)
        xml.re_action(action)
    
    def resetback(self, xml) -> None:
        if self.position == len(self.sargs) - 1 : xml.getControl(1).setVisible(False)


class DlgSelXSub (CAltDTmpl):
    def __init__(self, caption: str, sargs: list, xml_file: str = TAG_PAR_XMLW_SELDLGSUB, set_itm_pos: int = 0) -> None:
        self.caption  = caption
        self.sargs    = sargs     
        self.position = -1
        self.set_itm_pos = set_itm_pos
        CAltDTmpl.__init__(self, xml_file=xml_file)
    
    def onInit(self, xml) -> None:
        _label = (TAG_PAR_MNUCOLORFORMAT % (addon.COLOR, self.caption)
                  if addon.COLORIZE else self.caption)
        xml.getControl(100).setLabel(_label)
        xml.getControl(200).addItems(self.sargs)
        if not addon.DIMBCKG : xml.getControl(90).setVisible(False)
        size = xml.getControl(200).size()
        # selectItem() is 0-based and the callers pass a 0-based index
        # (dlg_selmul re-uses the returned position as the next itm_pos).
        # The old "+1" put the cursor on the SECOND entry, so a one-item
        # list - a show with a single source - started with "Back"
        # selected and OK did nothing.
        setpos = min(max(self.set_itm_pos, 0), size - 1)
        xml.setFocusId(200)
        # an empty list has no item to select
        if size: xml.getControl(200).selectItem(setpos)    
            
    def onClick(self, control_id, xml) -> None: 
        self.position = xml.getControl(200).getSelectedPosition()
        xml.stop()
    
    def onAction(self, action, xml) -> None:
        ## ESC, BackSpace action ...
        nav_back = [10, 92]
        ## Left, Right action ...
        nav_l = 1     
        nav_r = 2
        
        c_id = action.getId() 
        if c_id in nav_back : self.position = len(self.sargs) - 1
        # same empty-control guard as DlgSelX.onAction above
        elif c_id == nav_l and xml.getControl(200).size() : xml.getControl(200).selectItem(0) 
        elif c_id == nav_r and xml.getControl(200).size() : xml.getControl(200).selectItem(xml.getControl(200).size()-1)
        xml.re_action(action)


class DlgOkX (CAltDTmpl):
    def __init__(self, text1: str, text2: str, caption: str) -> None:
        self.caption  = caption
        self.text     = text1+NewLine+text2 if text2 else text1      
        CAltDTmpl.__init__(self, xml_file=TAG_PAR_XMLW_OKDLG)
    
    def onInit(self, xml) -> None:
        _label = (TAG_PAR_MNUCOLORFORMAT % (addon.COLOR, self.caption)
                  if addon.COLORIZE else self.caption)
        xml.getControl(100).setLabel(_label)
        xml.getControl(200).setText(self.text)
        # the caption of the button comes from the addon own string:
        # a skin has no language files, so $LOCALIZE of a skin finds
        # nothing and the button stays empty
        try:
            xml.getControl(250).setLabel(tla(TAG_MNU_OK))
        except Exception as err:
            xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][gui] ok button label err: [{err}]',
                     xbmc.LOGWARNING)
        if not addon.DIMBCKG : xml.getControl(90).setVisible(False)


    def onClick(self, control_id, xml) -> None: 
        xml.stop()       


class DlgYesNoX (CAltDTmpl):
    def __init__(self, text1: str, text2: str, caption: str) -> None:
        self.caption  = caption 
        self.text     = text1+NewLine+text2 if text2 else text1
        self.yes: bool = False      
        CAltDTmpl.__init__(self, xml_file=TAG_PAR_XMLW_YESNODLG)
    
    def onInit(self, xml) -> None:
        _label = (TAG_PAR_MNUCOLORFORMAT % (addon.COLOR, self.caption)
                  if addon.COLORIZE else self.caption)
        xml.getControl(100).setLabel(_label)
        xml.getControl(200).setText(self.text)
        xml.getControl(250).setLabel(addon.tlraw(TAG_MNU_NO))
        xml.getControl(260).setLabel(addon.tlraw(TAG_MNU_YES))
        if not addon.DIMBCKG : xml.getControl(90).setVisible(False)
            
    def onClick(self, control_id, xml) -> None:
        if control_id == 261 : self.yes = True  
        xml.stop()


def dlg_dropbox(opr: int = 0, authorize_url=Empty) -> str:
    ## NOTE: authorize_url contains an OAuth token - never log it
    if opr == 0:
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}][gui] dropbox pairing dialog requested',
            xbmc.LOGINFO,
        )
        relay = RELAY.AuthRelay(authorize_url, advertise=addon.RELAYHOST,
                                skin=addon.SKIN)
        try:
            if relay.start():
                code, cancelled = _dlg_dropbox_relay(authorize_url, relay)
            else:
                xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][gui] relay bind failed, manual mode', xbmc.LOGWARNING)
                code, cancelled = _dlg_dropbox_pages(authorize_url, None)
            # never the code itself, only whether one came back
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][gui] dropbox pairing dialog closed, '
                f'code={bool(code)} len={len(code) if code else 0} '
                f'cancelled={cancelled}', xbmc.LOGINFO,
            )
            if not code and not cancelled:
                # the run completed but no code arrived: the phone never
                # reached the relay.  That IS a failure - unlike a cancel.
                DlgDropboxX(4)
            return code
        finally:
            relay.stop()
    elif opr == 1 : DlgDropboxX(3)
    elif opr == 2 : DlgDropboxX(4)
    elif opr == 3 : DlgDropboxX(5)
    
    return Empty


class DlgDropboxX (CAltDTmpl):
    def __init__(self, page: int = 1, code=Empty, url=Empty, qr=Empty,
                 relay=None) -> None:
        self.result  = 0
        # rescode is written by onClick; default it so a dialog closed
        # without a click (ESC/Back) does not AttributeError on .rescode
        self.rescode: tuple[int, str] = (0, Empty)
        self.page    = page
        self.code    = code
        self.url     = url
        self.qr      = qr
        self.relay   = relay
        self._watch_thread: threading.Thread | None = None
        self._window_id = 0
        self._pending_relay_code = Empty
        self.caption = addon.tlraw(TAG_TTL_DBXTTL)
        if   self.page == 1: 
            self.text = addon.tlraw(TAG_DLG_DBXP1) % (NewLine, NewLine, NewLine)
            self.b0   = addon.tlraw(TAG_TTL_DBXCANCEL)
            self.b1   = addon.tlraw(TAG_TTL_DBXOPEN)
            self.b2   = Empty
            self.b3   = Empty
        elif self.page == 2:
            self.text = addon.tlraw(TAG_DLG_DBXP2) % (NewLine)
            self.b0   = addon.tlraw(TAG_TTL_DBXCANCEL)
            self.b1   = addon.tlraw(TAG_TTL_DBXKEYB)
            self.b2   = Empty
            self.b3   = addon.tlraw(TAG_TTL_DBXOK)
        elif self.page == 3:
            self.text = addon.tlraw(TAG_DLG_DBXP3) % (NewLine)
            self.b0   = addon.tlraw(TAG_TTL_DBXOK)
            self.b1   = Empty
            self.b2   = Empty
            self.b3   = Empty
        elif self.page == 4:
            self.text = addon.tlraw(TAG_DLG_DBXP4) % (NewLine)
            self.b0   = addon.tlraw(TAG_TTL_DBXOK)
            self.b1   = Empty
            self.b2   = Empty
            self.b3   = Empty
        elif self.page == 5:
            self.text = addon.tlraw(TAG_DLG_DBXP5) % (NewLine)
            self.b0   = addon.tlraw(TAG_TTL_DBXOK)
            self.b1   = Empty
            self.b2   = Empty
            self.b3   = Empty
     
        CAltDTmpl.__init__(self, xml_file=TAG_PAR_XMLW_DROPBOX, def_skin=False)
    
    def onInit(self, xml):
        xml.getControl(100).setLabel(self.caption)
        xml.getControl(200).setText(self.text)
        xml.getControl(701).setText(self.code)
        xml.getControl(702).setText(self.url)
        
        xml.getControl(250).setLabel(self.b0)
        xml.getControl(260).setLabel(self.b1)
        xml.getControl(270).setLabel(self.b2)
        xml.getControl(280).setLabel(self.b3)
        # button 271 (ex Copy/Paste) is dead on every page: hiding it also
        # hides label 270 via Control.IsVisible(271) in the skin
        xml.getControl(271).setVisible(False)
        try:
            qr_ctl = xml.getControl(703)
            if self.page == 1 and self.qr:
                qr_ctl.setImage(self.qr)
            else:
                qr_ctl.setVisible(False)
        except Exception as err:
            # visible cause: getControl/setImage failures are silent by
            # default, which leaves a blank QR square with no trace in
            # the log (path carries no secret: temp dir + random name)
            xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][gui] qr image err: [{err}] [{self.qr}]',
                     xbmc.LOGWARNING)

        if self.page != 1:
            xml.getControl(702).setVisible(False)
        
        if self.page != 2: 
            xml.getControl(281).setVisible(False)
            xml.getControl(701).setVisible(False)
            
        if self.page == 3:
            xml.getControl(271).setVisible(False)
            xml.getControl(261).setVisible(False)
            xml.getControl(20).setVisible(False)
            xml.getControl(22).setVisible(False)
            xml.getControl(23).setVisible(False)
            
        if self.page == 4:
            xml.getControl(271).setVisible(False)
            xml.getControl(261).setVisible(False)
            xml.getControl(20).setVisible(False)
            xml.getControl(21).setVisible(False)
            xml.getControl(23).setVisible(False)
        
        if self.page == 5:
            xml.getControl(271).setVisible(False)
            xml.getControl(261).setVisible(False)
            xml.getControl(20).setVisible(False)
            xml.getControl(21).setVisible(False)
            xml.getControl(22).setVisible(False)
        
        if self.page < 3:
            xml.getControl(21).setVisible(False)
            xml.getControl(22).setVisible(False)
            xml.getControl(23).setVisible(False)

        # Capture the native window id on the UI thread.  The relay worker
        # uses Kodi's queued Dialog.Close built-in instead of touching the
        # WindowXMLDialog object from a worker.
        try:
            self._window_id = int(xbmcgui.getCurrentWindowDialogId())
        except (AttributeError, TypeError, ValueError):
            self._window_id = 0
        self._start_relay_watch(xml)

    def _start_relay_watch(self, xml) -> None:
        """Watch the relay in the background: when the phone posts the
        code, close this dialog with result 4 so the caller returns it
        without any button press. Pages 1 and 2 only - the relay is
        pointless on the success/error pages. The thread is daemon and
        wakes on relay.stop() (event set there), so it never lingers."""
        relay = getattr(self, 'relay', None)
        if relay is None or self.page not in (1, 2):
            return

        def _watch() -> None:
            code = relay.wait_code(RELAY_WATCH_TIMEOUT)
            if not code:
                return
            try:
                try:
                    current_window = int(xbmcgui.getCurrentWindowDialogId())
                except (AttributeError, TypeError, ValueError):
                    current_window = 0
                if self._window_id not in _NO_DIALOG_IDS:
                    close_deadline = time.monotonic() + RELAY_CLOSE_RETRY_SECONDS
                    while (current_window != self._window_id
                           and time.monotonic() < close_deadline):
                        time.sleep(0.05)
                        try:
                            current_window = int(xbmcgui.getCurrentWindowDialogId())
                        except (AttributeError, TypeError, ValueError):
                            current_window = 0
                if (self._window_id not in _NO_DIALOG_IDS
                        and current_window == self._window_id):
                    self.code = code
                    self.result = 4
                    self.rescode = (4, code)
                    xbmc.log(
                        f'[{TAG_PAR_SCRIPT_ID}][gui] relay code arrived, closing '
                        f'dialog {self._window_id} via Dialog.Close', xbmc.LOGINFO,
                    )
                    # executebuiltin is dispatched by Kodi's main loop; unlike
                    # WindowXMLDialog.stop(), it is safe from this worker.
                    xbmc.executebuiltin(
                        'Dialog.Close(%d,true)' % self._window_id)
                    # Watchdog: a queued Dialog.Close can leave the modal
                    # loop running after the window is already gone (seen on
                    # Android 21.3), and that parks the whole pairing with the
                    # relay still bound.  `result` is already set, so force
                    # the dialog down unconditionally once the deadline
                    # passes - waiting on the window id here would be exactly
                    # wrong, because the id is already gone in that case.
                    time.sleep(RELAY_CLOSE_WATCHDOG)
                    xbmc.log(
                        f'[{TAG_PAR_SCRIPT_ID}][gui] forcing stop() on dialog '
                        f'{self._window_id} to release the modal loop',
                        xbmc.LOGWARNING,
                    )
                    try:
                        xml.stop()
                    except Exception:
                        pass  # already torn down - the flow is unblocked anyway
                elif self._window_id in _NO_DIALOG_IDS:
                    self.code = code
                    self.result = 4
                    self.rescode = (4, code)
                    xbmc.log(
                        f'[{TAG_PAR_SCRIPT_ID}][gui] relay code arrived, no '
                        f'native dialog id ({self._window_id}), using stop()',
                        xbmc.LOGINFO,
                    )
                    # Lightweight test doubles and older Kodi wrappers may
                    # not expose a native dialog id.  Keep their historical
                    # behavior; a real Kodi dialog takes the queued path above.
                    xml.stop()
                else:
                    # Do not consume the code for an unrelated active dialog;
                    # a later user click on this dialog can still submit it.
                    xbmc.log(
                        f'[{TAG_PAR_SCRIPT_ID}][gui] relay code arrived but the '
                        f'dialog id does not match (ours {self._window_id}, '
                        f'current {current_window}); holding it for a click',
                        xbmc.LOGWARNING,
                    )
                    self._pending_relay_code = code
            except Exception:
                pass  # dialog already closed by the user

        self._watch_thread = threading.Thread(target=_watch, daemon=True)
        self._watch_thread.start()
        
            
    def onClick(self, control_id, xml):
        stop = True

        if control_id == 261 : self.result = 1
        if control_id == 271 : pass  # Copy/Paste left with pyperclip
        if control_id == 281 : self.result = 3
        if control_id == 251 : pass  # reserved button, intentionally ignored

        if stop:
            pending = getattr(self, '_pending_relay_code', Empty)
            if control_id == 251:
                self._pending_relay_code = Empty
                self.rescode = (0, xml.getControl(701).getText())
            elif pending:
                self.result = 4
                self.rescode = (4, pending)
                self._pending_relay_code = Empty
            else:
                self.rescode = (self.result, xml.getControl(701).getText())
            xml.stop()
        

def dlg_gdrive(opr: int = 0, authorize_url=Empty, user_code=Empty) -> str:
    ## NOTE: authorize_url contains an OAuth token - never log it
    if opr == 0:
        qr_path = qr_image_path(authorize_url)
        try:
            result = DlgGDriveX(code=user_code, url=authorize_url, qr=qr_path).result
            if not result : return Empty
            if result == 1:
                webbrowser.open(authorize_url)
                return '1'  # truthy: start polling
        finally:
            drop_qr_image(qr_path)
    elif opr == 1 : DlgGDriveX(2)
    elif opr == 2 : DlgGDriveX(3)
    elif opr == 3 : DlgGDriveX(4)
    return Empty


class DlgGDriveX (CAltDTmpl):
    def __init__(self, page: int = 1, code=Empty, url=Empty, qr=Empty) -> None:
        self.result  = 0
        self.page    = page
        self.code    = code
        self.url     = url
        self.qr      = qr
        self.caption = addon.tlraw(TAG_TTL_GDTTL)
        if   self.page == 1:
            self.text = addon.tlraw(TAG_DLG_GDXP1) % (NewLine, NewLine)
            self.b0   = addon.tlraw(TAG_TTL_DBXCANCEL)
            self.b1   = addon.tlraw(TAG_TTL_DBXOPEN)
            self.b2   = Empty
            self.b3   = Empty
        elif self.page == 2:
            self.text = addon.tlraw(TAG_DLG_GDXP2) % (NewLine)
            self.b0   = addon.tlraw(TAG_TTL_DBXOK)
            self.b1   = Empty
            self.b2   = Empty
            self.b3   = Empty
        elif self.page == 3:
            self.text = addon.tlraw(TAG_DLG_GDXP3) % (NewLine)
            self.b0   = addon.tlraw(TAG_TTL_DBXOK)
            self.b1   = Empty
            self.b2   = Empty
            self.b3   = Empty
        elif self.page == 4:
            self.text = addon.tlraw(TAG_DLG_GDXP4) % (NewLine)
            self.b0   = addon.tlraw(TAG_TTL_DBXOK)
            self.b1   = Empty
            self.b2   = Empty
            self.b3   = Empty

        CAltDTmpl.__init__(self, xml_file=TAG_PAR_XMLW_GDRIVE, def_skin=False)

    def onInit(self, xml):
        xml.getControl(100).setLabel(self.caption)
        xml.getControl(200).setText(self.text)
        xml.getControl(701).setText(self.code)
        xml.getControl(702).setText(self.url)

        xml.getControl(250).setLabel(self.b0)
        xml.getControl(260).setLabel(self.b1)
        xml.getControl(270).setLabel(self.b2)
        xml.getControl(280).setLabel(self.b3)
        # button 271 (ex Copy) is dead on every page: hiding it also
        # hides label 270 via Control.IsVisible(271) in the skin
        xml.getControl(271).setVisible(False)
        try:
            qr_ctl = xml.getControl(703)
            if self.page == 1 and self.qr:
                qr_ctl.setImage(self.qr)
            else:
                qr_ctl.setVisible(False)
        except Exception as err:
            # visible cause: getControl/setImage failures are silent by
            # default, which leaves a blank QR square with no trace in
            # the log (path carries no secret: temp dir + random name)
            xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][gui] qr image err: [{err}] [{self.qr}]',
                     xbmc.LOGWARNING)

        if self.page == 1:
            # URL + user code: Open/Copy/Cancel, code shown below the text
            xml.getControl(281).setVisible(False)
            xml.getControl(21).setVisible(False)
            xml.getControl(22).setVisible(False)
            xml.getControl(23).setVisible(False)
        else:
            xml.getControl(702).setVisible(False)
            if self.page == 2:
                # success
                xml.getControl(701).setVisible(False)
                xml.getControl(281).setVisible(False)
                xml.getControl(261).setVisible(False)
                xml.getControl(271).setVisible(False)
                xml.getControl(20).setVisible(False)
                xml.getControl(22).setVisible(False)
                xml.getControl(23).setVisible(False)
            elif self.page == 3:
                # error
                xml.getControl(701).setVisible(False)
                xml.getControl(281).setVisible(False)
                xml.getControl(261).setVisible(False)
                xml.getControl(271).setVisible(False)
                xml.getControl(20).setVisible(False)
                xml.getControl(21).setVisible(False)
                xml.getControl(23).setVisible(False)
            elif self.page == 4:
                # disconnected
                xml.getControl(701).setVisible(False)
                xml.getControl(281).setVisible(False)
                xml.getControl(261).setVisible(False)
                xml.getControl(271).setVisible(False)
                xml.getControl(20).setVisible(False)
                xml.getControl(21).setVisible(False)
                xml.getControl(22).setVisible(False)

    def onClick(self, control_id, xml):
        if control_id == 261 : self.result = 1
        if control_id == 271 : pass  # Copy left with pyperclip
        if control_id == 251 : pass  # reserved button, intentionally ignored
        xml.stop()


class DlgNowPlayX (CAltDTmpl):
    # Owner-reported bug: a stalled playback (error / blocked by copyright
    # holder) left the player in a half-playing state (isPlaying()=True,
    # dead screen) -> stop_if never fired and the "Now playing" window hung
    # forever; the NEXT episode's window could not replace it (the old
    # modal dialog stayed on top) and the user saw the FIRST episode's
    # info. Registry: a new instance closes the previous one first.
    _active_xml: Any = None

    def __init__(self, text: str, img=Empty, showtime: int = 5, pretime: int = 0, stop_if=None) -> None:
        self.text     = text
        self.showtime = showtime
        self.pretime  = pretime
        self.img      = img
        self.stop_if   = stop_if
        self.focusp   = False      
        wait(self.pretime)
        # close a previous (possibly hung) instance before opening a new one
        self._close_previous()
        cwndd = xbmcgui.getCurrentWindowDialogId()
        cwnd  = xbmcgui.getCurrentWindowId()
        if cwndd == _WIN_DIALOG_VIDEOINFO : back() 
        if cwnd  == _WIN_FULLSCREENVIDEO : CAltDTmpl.__init__(self, xml_file=TAG_PAR_XMLW_NOWPLAYDLG, modal=True)

    @classmethod
    def _close_previous(cls) -> None:
        prev = cls._active_xml
        if prev is not None:
            try:
                prev.stop()
            except Exception:
                pass  # already closed
            cls._active_xml = None

    def onInit(self, xml):
        DlgNowPlayX._active_xml = xml
        xml.getControl(200).setText(self.text)
        if self.img : xml.getControl(300).setImage(self.img)     
        Thrd(self.time_bomb, xml, self.showtime, self.stop_if) 
    
    def time_bomb(self, xml, showtime: int, stop_if) -> None:
        wtime: float = 0
        while True:
            if wtime > showtime : break
            if stop_if is not None and not stop_if() : break   
            wait(0.5); wtime += 0.5
            
        # only stop if this instance is still the active one (a newer
        # instance has already replaced us and owns the window)
        if DlgNowPlayX._active_xml is xml:
            DlgNowPlayX._active_xml = None
            xml.stop()
    
    def onAction(self, action, xml):
        aid  = action.getId()
        cwnd = xbmcgui.getCurrentWindowId()
        if aid in [100, 101] : xml.stop()
        if cwnd == _WIN_FULLSCREENVIDEO : focus_payer_c()
    
    def __del__(self):
        cwnd = xbmcgui.getCurrentWindowDialogId()
        if cwnd == _WIN_DIALOG_VIDEOINFO : back() 
        

class Thrd(threading.Thread):
    def __init__(self, t, *args) -> None:
        # threading.Thread
        # daemon=True - a non-daemon worker thread keeps the
        # Python interpreter alive on addon unload (Kodi waits for it);
        # daemon threads die with the process, normal operation is
        # unaffected (the service joins/waits explicitly where needed)
        threading.Thread.__init__(self, target=t, args=args, daemon=True)
        self.start()
        
