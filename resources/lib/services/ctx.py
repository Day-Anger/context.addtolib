# resources/lib/ctx.py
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
########## ADDON STARTER (logic of context.py entry point):

### Import modules ...
import li
from resources.lib.constants import TAG_PAR_SCRIPT_ID, TAG_TTL_SERVICE_ERROR
from resources.lib.exceptions import AddonError
from resources.lib.kodi.addon import CAddon
from resources.lib.kodi.un import tl
# the container scan is deferred: running it at import time costs a scan on
# EVERY context.py invocation, including the play path (every .strm
# playback) and the service startup, where its result is never used
items = None


def _scan_items():
    global items
    if items is None:
        items = li.VidItems()
    return items

### Import next modules ...
import os, pickle, sys
import xbmcvfs

### Define ...
LOCK_FILE  = 'lock_started'
PAR_ACTION = 'action='
Empty      = ''

MSG_PROCESS_ERROR = 'Process ERROR'

COLOR_FORMAT = '[COLOR %s]%s[/COLOR]'

ITD_FILE   = 'li_dump'
error_file = '_errors_'


def _process_error_message() -> str:
    try:
        value = tl(TAG_TTL_SERVICE_ERROR)
        if isinstance(value, str) and value and not value.isdigit():
            return value
    except (AddonError, AttributeError, TypeError, ValueError):
        pass
    return MSG_PROCESS_ERROR

# set by Main() ONLY on paths that actually start PlgMain (which
# takes the lock); run() must not delete a lock owned by another process
lock_touched = False

### Get standalone info ...
addon = CAddon()


def profile() -> str:
    """The addon profile, resolved when it is needed.

    An import must not need the addon to be registered.  This module is
    imported by the entry points and by the LFM sub-service, and resolving the
    profile at import kills the service inside the install window, before the
    addon manager has the id - the same fault as gui.py.

    normpath() as before: translatePath() keeps the trailing separator of a
    profile path, and the callers here join names onto it.
    """
    return os.path.normpath(addon.profile)


def _heal_settings_file() -> None:
    # Self-heal a torn settings file: a blank settings.xml (0 bytes after a
    # kill mid-flush) makes Kodi fail the WHOLE settings load, and every typed
    # getter throws afterwards - the addon is dead until the file is replaced.
    # A blank file holds no values, so removing it loses nothing: Kodi
    # rebuilds defaults on the next access.  Non-blank garbage is left alone.
    try:
        with open(os.path.join(profile(), 'settings.xml'), 'rb') as settings_file:
            head = settings_file.read(64)
    except OSError:
        return
    if not head.strip():
        try:
            os.remove(os.path.join(profile(), 'settings.xml'))
        except OSError:
            pass


def init() -> None:
    """The startup work the entry point does, not the import.

    Reading settings and deleting a torn settings file are runtime actions:
    they belong to the run, not to importing the module.
    """
    _heal_settings_file()
    # context-menu scans honour the setting like the PlgMain scans do
    # (context_ex sets LI2M.DETVIDEXT from addon.DETVIDEXT) - the old
    # hardcoded True silently ignored users who disabled detvidext.
    # Guarded: unreadable settings (corrupt profile file) must not kill the
    # run. Fallback is the old hardcoded True (settings default).
    try:
        li.DETVIDEXT = addon.settings.getBool('detvidext')
    except Exception:
        li.DETVIDEXT = True

### Base functions ...
def pic(filename, p_object):
    # Atomic write: the LFM poller checks xbmcvfs.exists() every
    # second; a plain open() makes the file visible BEFORE the dump completes
    # -> UnpicklingError on the reader side. Write to .tmp, then os.replace
    # (the addon profile is always local, so os.replace is safe here).
    tmp = os.path.join(profile(), filename + '.tmp')
    dst = os.path.join(profile(), filename)
    with open(tmp, 'wb') as file:
        pickle.dump(p_object, file)
    os.replace(tmp, dst)


### Arguments Parsing ...
def parsing_arguments():
    try    : argv1 = sys.argv[1]
    except IndexError: argv1 = Empty
        
    try:
        argv1 = int(argv1.replace(PAR_ACTION, Empty)) if argv1 and argv1.startswith(PAR_ACTION) else Empty
    except ValueError:
        argv1 = Empty  # stale non-numeric RunScript action=
    if argv1 : return [argv1] 
     
    kwargs = get_params()
    if not kwargs : return ['noaction'] 
    return ['play', kwargs] 
    

### Get add-on params (as link) ...    
def get_params():
    param=[]
    try    : paramstring=sys.argv[2]
    except IndexError: paramstring=Empty
    if len(paramstring)>=2:
        cleanedparams=paramstring.replace('?#','')
        pairsofparams=cleanedparams.split('&#')
        param={}
        for pairs in pairsofparams:
            splitparams={}
            splitparams=pairs.split('=#')
            if (len(splitparams))==2:
                param[splitparams[0].lstrip('?')]=splitparams[1]
                            
    return param


### Main function ...
def main():
    global lock_touched

    lock_touched = False
    _settings = addon.settings
    loadad_from_memory = _settings.getBool('uselfm') and \
        _settings.getBool('srvstatusv') and _settings.getBool('usesrv')

    ## Parsing arguments and start addon ...
    addon_args = parsing_arguments()
    if addon_args[0] == 'play':
        from resources.lib.models.call import call_strm
        call_strm(**addon_args[1])

    elif addon_args[0] != 'noaction':
        lock_touched = True  # PlgMain may take ownership
        import context_ex
        context_ex.PlgMain(addon_args[0])

    else:
        if not loadad_from_memory:
            lock_touched = True  # PlgMain may take ownership
            import context_ex
            context_ex.PlgMain(load_li=_scan_items())
        else:
            pic(ITD_FILE, _scan_items())


### Run main with error handling ...
def run():
    global lock_touched
    # None means main() itself was replaced/failed before it could publish
    # ownership; retain the legacy cleanup for embedders that monkeypatch it.
    lock_touched = None
    try:
        try:
            init()
            main()
        except Exception as err:
            import xbmc, xbmcgui, deb, os
            # The handler must not depend on the addon it is reporting about.
            # When the failure IS the addon lookup (the id is not registered
            # yet), the caption below raised again and the outer handler
            # swallowed everything: no toast, no _errors_ entry, and nothing in
            # kodi.log but the CAddon warning. The cause goes to kodi.log
            # first - that path needs no addon.
            xbmc.log(f'[{TAG_PAR_SCRIPT_ID}] run failed: {err}', xbmc.LOGERROR)
            try:
                title = COLOR_FORMAT % (addon.settings.getString('mnucolor'), addon.name)
            except Exception:
                title = MSG_PROCESS_ERROR
            xbmcgui.Dialog().notification(title, _process_error_message(), xbmcgui.NOTIFICATION_ERROR)
            should_delete = lock_touched is None
            if lock_touched:
                try:
                    import context_ex
                    should_delete = getattr(context_ex.PlgMain, 'last_lock_owned', False) is not False
                except Exception:
                    should_delete = False
            # Delete only a lock this PlgMain instance actually owns; a
            # failed playback or a foreign PlgMain lock must survive.
            try:
                if should_delete:
                    lf = os.path.join(profile(), LOCK_FILE)
                    owner_path = lf + '.owner'
                    if lock_touched:
                        try:
                            import context_ex
                            released = context_ex.PlgMain.release_lock_if_owned(
                                lf, owner_path,
                                getattr(context_ex.PlgMain, 'last_lock_token', ''))
                            if not released and not os.path.exists(owner_path):
                                if os.path.exists(lf): xbmcvfs.delete(lf)
                        except Exception:
                            if os.path.exists(owner_path):
                                pass
                            elif os.path.exists(lf):
                                xbmcvfs.delete(lf)
                    elif os.path.exists(lf) and not os.path.exists(owner_path):
                        xbmcvfs.delete(lf)
                deb.addraise(os.path.join(profile(), error_file))
            except Exception:
                # The profile is not reachable without the addon, so neither is
                # the error log. kodi.log already holds the cause - do not let
                # the reporting path hide it by failing here.
                pass
            raise
    except Exception:
        # error already logged and notified above
        pass
