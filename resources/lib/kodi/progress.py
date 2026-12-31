# resources/lib/kodi/progress.py
from __future__ import annotations
#
#     Copyright (C) 2016 Taifxx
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
########## PROGRESS:

### Import modules ...
from resources.lib.constants import Empty
import xbmcgui

class CProgress:
    # The home screen redraws on every update of the bar, so the bar is not
    # refreshed on every step.  A background bar is drawn on the home screen
    # itself and a scan of a big library updates it dozens of times - the
    # tiles flicker for the whole run, so it is refreshed at most every
    # couple of seconds.  A modal bar stepped on every file (a deletion)
    # redraws the home screen the same way - it is limited to half a second.
    # A "live" bar (a sync the user started himself) was refreshed on EVERY
    # step: the apply phase of the watched sync steps once per record, so 958
    # records with the write interval of 0.05 s are 20 redraws a second, and
    # every redraw repaints the window the user is looking at - the add-on
    # tiles strobed for the whole run.  A live bar moves at one second per
    # redraw: the bar still visibly moves, the window does not blink.
    BG_UPDATE_INTERVAL = 2.0
    MODAL_UPDATE_INTERVAL = 0.5
    LIVE_UPDATE_INTERVAL = 1.0

    def __init__(self, maxnum: int = 0, bg: bool = True,
                 live: bool = False, throttle: bool = False) -> None:
        if bg : self._pbar   = xbmcgui.DialogProgressBG()
        else  : self._pbar   = xbmcgui.DialogProgress()
        self._maxnum = maxnum
        self._curnum: float = 0
        self._show   = False
        self.bg      = bg
        self._last_update: float = 0.0
        self._last_perc: int = -1
        self._last_mes: str = Empty
        self._live   = live
        self._throttle = throttle

    def show(self, title: str, text: str = Empty) -> None:
        # nothing to do - a window with a bar that never moves is worse
        # than no window at all
        if not self._maxnum:
            self._show = False
            return
        self._show = True
        if self.bg : text = title
        # v19 deprecated the line1 parameter of create()/update() -
        # pass the single multi-line message parameter
        self._pbar.create(title, text)
        self.update(0)

    def step(self, mes: str = Empty, stepv: float = 1) -> None:
        if not self._show : return
        # maxnum=0 (e.g. an empty library) must not divide: the first step
        # would raise ZeroDivisionError, and callers do not promise to exit
        # before stepping
        if not self._maxnum : return
        self._curnum += stepv
        perc = int(round(float(self._curnum) / self._maxnum * 100, 0))
        if perc > 100:
            perc = 100
        self.update(perc, mes)

    def update(self, perc: int, mes: str = Empty) -> None:
        if not self._show : return
        if perc < 100:
            # the home screen redraws with every update - the tiles flicker
            # for the whole run, so limit the redraws; the last update
            # (100%) always goes.  The background bar is throttled to one
            # update every couple of seconds; a "live" background bar
            # (a user-started sync) moves at the same rate a modal bar is
            # allowed to, not at the rate of the steps it is given.
            import time
            interval = 0.0
            if self.bg and self._live:
                interval = self.LIVE_UPDATE_INTERVAL
            elif self.bg and not self._live:
                interval = self.BG_UPDATE_INTERVAL   # 2.0
            elif not self.bg and self._throttle:
                interval = self.MODAL_UPDATE_INTERVAL
            # an update that shows the same thing still repaints the window,
            # and the window is what the user is looking at
            if perc == self._last_perc and mes == self._last_mes:
                return
            now = time.time()
            if interval and now - self._last_update < interval:
                return
            self._last_update = now
            self._last_perc, self._last_mes = perc, mes
        self._pbar.update(perc, mes)

    def is_canceled(self) -> bool:
        # the foreground bar is the only one with a Cancel button: its state
        # is the one the caller can poll
        if not self._show : return False
        if self.bg : return False  # DialogProgressBG has no cancel button
        return self._pbar.iscanceled()
    
    def __del__(self) -> None:
        # Guard against a partially-constructed instance (the same pattern
        # as CZIP.__del__, D16) and a hidden auto-backup progress: Kodi's
        # DialogProgressBG.close() rejects an uncreated handle.
        if hasattr(self, '_pbar'):
            if getattr(self, '_show', False):
                self._pbar.close()
            del self._pbar
