# lfm_service.py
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
########## LAUNCHING FROM MEMORY SERVICE:

### Import modules ...
import context_ex as context
import resources.lib.services.ctx as cstart
import deb
import os
import xbmc, xbmcvfs
from typing import Callable

### Define ...
ITD_FILE = cstart.ITD_FILE
error_file = cstart.error_file

# adnname is built lazily on first use (same crash shape as PBTYPES_LIST):
# building it at import time via tl() crashed the service on import
# when a translation was missing.
def get_adnname() -> str:
    try:
        return context.tl(context.TAG_TTL_NM) % (context.addon.name)
    except TypeError:
        # missing/broken translation (no placeholder): degrade to the plain name
        return context.addon.name

### Messages ...
MSG_START = 'Launching from memory service started ...'
MSG_END   = 'Launching from memory service stopped ...'
  
MSG_START_VISUAL = 'LFM service started'
MSG_END_VISUAL   = 'LFM service stopped'

MSG_PROCESS_ERROR = 'Process ERROR'


### Base functions ...
def log(event):
    xbmc.log(f'[{context.addon.id}] >> {event}', xbmc.LOGINFO)


def starter() -> None:
    # No re-raise: one PlgMain(import_li) failure (a race on li_dump, a
    # corrupt tvs.pack, a DOS error) must not kill the LFM thread - the loop
    # in service() catches per poll and keeps polling, so the blind window is
    # one poll and there is no toast.
    dump_path = context.DOS.join(context.addon.profile, ITD_FILE)
    try:
        before = (os.path.getmtime(dump_path), os.path.getsize(dump_path))
    except OSError:
        before = None
    previous_background = getattr(context, 'is_background', lambda: False)()
    set_background = getattr(context, 'set_background', None)
    if callable(set_background):
        set_background(True)
    try:
        context.PlgMain(import_li=ITD_FILE)
    except Exception as err:
        # kodi.log gets the failure too: msgf is a transient toast and
        # _errors_ lives in the profile, neither is in the main log
        log(f'starter failed: [{err}]')
        lock_path = context.DOS.join(context.addon.profile, context.TAG_PAR_STRARTF)
        owner_path = context.DOS.join(context.addon.profile, context.TAG_PAR_STRARTF_OWNER)
        release = getattr(context.PlgMain, 'release_lock_if_owned', None)
        released = (release(lock_path, owner_path,
                             getattr(context.PlgMain, 'last_lock_token', ''))
                    if callable(release) else False)
        if released is not True and not context.DOS.exists(owner_path):
            context.DOS.delf(lock_path)
        context.GUI.msgf(get_adnname(), MSG_PROCESS_ERROR, context.GUI.NOT_ERROR)
        deb.addraise(context.DOS.join(context.addon.profile, error_file))
          
    finally:
        if callable(set_background):
            set_background(previous_background)
        ## If user try double run ...
        ## (delete only the generation we consumed: a dump rewritten while
        ## PlgMain ran is fresh input for the next poll, not garbage)
        try:
            after = (os.path.getmtime(dump_path), os.path.getsize(dump_path))
        except OSError:
            after = None
        if after is not None and after == before:
            context.DOS.delf(dump_path)


### Main ...
def service(external_abort: Callable[[], bool], report: bool) -> None:
    ## Load monitor ...
    monitor = xbmc.Monitor()
    
    ## Log start ...
    log(MSG_START)
    if report : context.GUI.msg(get_adnname(), MSG_START_VISUAL)
    
    ## Start service ...
    while not monitor.abortRequested():
    
        ## Check starter (per-poll try/except, a single PlgMain
        ## failure must kill the poll loop - the main service restarts LFM) ...
        if xbmcvfs.exists(context.DOS.join(context.addon.profile, ITD_FILE)) :
            try:
                starter()
            except Exception:
                # already logged + notified + written to _errors_ by starter
                pass
        
        ## Check exit ...
        if monitor.waitForAbort(1) or external_abort() : break        
    
    ## End service (log end) ...    
    log(MSG_END)
    # No "stopped" toast when Kodi itself is shutting down
    if not monitor.abortRequested():
        context.GUI.msg(get_adnname(), MSG_END_VISUAL)

