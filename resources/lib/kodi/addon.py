# resources/lib/kodi/addon.py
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
########## INFO:

### Import modules ...
import json
import os
import threading

import xbmcaddon
from resources.lib.constants import (
    SYNC_PROVIDER_DROPBOX, TAG_PAR_DBXACCESSTOKEN_FILE, TAG_PAR_DBXAPPKEY,
    TAG_PAR_GDACCESSTOKEN_FILE, TAG_PAR_GDCLIENTID, TAG_PAR_SCRIPT_ID,
    TAG_PAR_SETDEF,
)
from resources.lib.exceptions import AddonError
import xbmc
import xbmcvfs



#: jsival is stored as integer hundredths of a second
_JSIVAL_DIVISOR = 100.0


### Addon class ...
class CAddon:
    _addon_instance = None
    _settings_instance = None
    _lock = threading.Lock()  # guards the lazy singletons below

    ### Translate tag to languare string ...

    def tlraw(self, tag): return self.localize(int(tag))

    ### Addon info ...
    @property
    def addon(self):
        if CAddon._addon_instance is None:
            with CAddon._lock:
                if CAddon._addon_instance is None:
                    try:
                        CAddon._addon_instance = xbmcaddon.Addon(id=TAG_PAR_SCRIPT_ID)
                    except RuntimeError as error:
                        xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][CAddon] Error: {error}', xbmc.LOGWARNING)
                        # None would mask the root cause as
                        # AttributeError far away from here
                        raise AddonError(f'CAddon init failed: {error}')
        return CAddon._addon_instance

    @property
    def settings(self):
        if CAddon._settings_instance is None:
            # resolve OUTSIDE the lock: self.addon takes it itself, and
            # Lock is not reentrant - nesting it here would deadlock
            addon = self.addon
            with CAddon._lock:
                if CAddon._settings_instance is None:
                    CAddon._settings_instance = addon.getSettings()
        return CAddon._settings_instance

    @property
    def profile(self) -> str: return xbmcvfs.translatePath(self.addon.getAddonInfo('profile'))

    def _path_setting(self, name: str) -> str:
        """Read a `type="path"` setting, one call that works on every Kodi.

        `path` has no typed getter at all: `Settings.getString` validates the
        declared type and on Kodi 22 raises `TypeError: Invalid setting type
        "string"` (it took the whole automatic backup down), while the legacy
        `Addon.getSetting` returns the raw value on 21 and 22 alike.  `getSetting`
        is the only accessor used here on purpose - a fallback chain would hide
        a broken call instead of keeping one contract.
        """
        value = self.addon.getSetting(name)
        return value if isinstance(value, str) else ''


    def _provider_token_spec(self, provider: int) -> tuple[str, str, str]:
        if provider == SYNC_PROVIDER_DROPBOX:
            return (TAG_PAR_DBXACCESSTOKEN_FILE, 'app_key',
                    self.DBXAPPKEY.strip() or TAG_PAR_DBXAPPKEY)
        return (TAG_PAR_GDACCESSTOKEN_FILE, 'client_id',
                self.GDCLIENTID.strip() or TAG_PAR_GDCLIENTID)

    @property
    def PROVIDER_TOKEN_PRESENT(self) -> bool:
        filename, _key, _expected = self._provider_token_spec(self.SYNC_PROVIDER)
        return os.path.isfile(os.path.join(self.profile, filename))

    @property
    def ANY_PROVIDER_TOKEN_PRESENT(self) -> bool:
        return any(os.path.isfile(os.path.join(self.profile, filename))
                   for filename in (TAG_PAR_DBXACCESSTOKEN_FILE,
                                    TAG_PAR_GDACCESSTOKEN_FILE))

    def token_record_valid(self, provider: int) -> bool:
        """What the stored record of a provider says, without the settings flag.

        The record is the fact: the file is the JSON record of THIS app and it
        holds a refresh token.  The flag `acsstkn` is only the settings
        screen's memory of the connection - see `sync_flag()`.
        """
        filename, id_key, expected = self._provider_token_spec(provider)
        try:
            with open(os.path.join(self.profile, filename), encoding='utf-8') as stream:
                data = json.load(stream)
        except (OSError, TypeError, ValueError):
            return False
        return (isinstance(data, dict) and data.get(id_key) == expected
                and bool(data.get('refresh_token')))

    @property
    def PROVIDER_AUTHORIZED(self) -> bool:
        """Validate the selected provider token without exposing secrets."""
        return bool(self.ACSSTKN and self.token_record_valid(self.SYNC_PROVIDER))

    def sync_flag(self) -> bool:
        """Keep the flag of the settings screen in step with the token record.

        `acsstkn` decides what the settings screen shows - the whole sync group
        is hidden while it is false - and it is written by the connect and the
        disconnect actions only.  A box that got its token another way (the
        settings were carried over, or a build wrote the token before this flag
        existed) keeps the group hidden although it synchronizes: on that box
        the sync settings cannot be changed at all, and the timed sync of the
        service stays off, because the service gates on the flag while the
        change-triggered sync gates on the token.

        With no record for either provider there is nothing to check, so the
        flag stays as the profile stored it (the legacy contract).  What the
        provider thinks of a stored token is only known by a request, so the
        flag says no more than the record says.  It is written only when it
        differs.
        """
        if not self.ANY_PROVIDER_TOKEN_PRESENT:
            return self.ACSSTKN
        ok = self.token_record_valid(self.SYNC_PROVIDER)
        if self.ACSSTKN != ok:
            try:
                self.addon.setSetting('acsstkn', 'true' if ok else 'false')
            except Exception:
                pass  # best-effort, the same rule as the service status flag
        return ok

    @property
    def localize(self): return self.addon.getLocalizedString

    @property
    def name(self) -> str: return self.addon.getAddonInfo('name')

    @property
    def id(self) -> str: return self.addon.getAddonInfo('id')

    @property
    def author(self) -> str: return self.addon.getAddonInfo('author')

    @property
    def version(self) -> str: return self.addon.getAddonInfo('version')

    @property
    def path(self) -> str: return xbmcvfs.translatePath(self.addon.getAddonInfo('path'))

    @property
    def icon(self) -> str: return self.addon.getAddonInfo('icon')

    ### Settings ...
    @property
    def COLORIZE(self) -> bool: return self.settings.getBool('colorize')

    @property
    def ADDUPD(self) -> bool: return self.settings.getBool('addupd')

    @property
    def BGUPD(self) -> bool: return self.settings.getBool('bgupd')

    @property
    def LNKTIMEOUT(self) -> int: return self.settings.getInt('lnktimeout')

    @property
    def MNUITMNUM(self) -> int: return self.settings.getInt('mnuitmnum')

    @property
    def SETPAGE(self) -> int: return self.settings.getInt('setpage')

    @property
    def CALLURL(self) -> bool: return self.settings.getBool('callurl')

    @property
    def PLAYBCONT(self) -> bool: return self.settings.getBool('playbcont')

    @property
    def POSUPD(self) -> int: return self.settings.getInt('posupd')

    @property
    def POSSLEEP(self) -> int: return self.settings.getInt('possleep')

    @property
    def WCHF(self) -> bool: return self.settings.getBool('wchf')

    @property
    def WPERC(self) -> int: return self.settings.getInt('wperc')

    @property
    def AUTORES(self) -> bool: return self.settings.getBool('autores')

    @property
    def RESDLG(self) -> bool: return self.settings.getBool('resdlg')

    @property
    def DETVIDEXT(self) -> bool: return self.settings.getBool('detvidext')

    @property
    def WAITBSEEK(self) -> int: return self.settings.getInt('waitbseek')

    @property
    def mov_folder(self) -> str: return self.settings.getString('fldrmov')

    @property
    def tvs_folder(self) -> str: return self.settings.getString('fldrtvs')

    @property
    def SILENTUPD(self) -> bool: return self.settings.getBool('silentupd')

    @property
    def AUTOUPDSRC(self) -> bool: return self.settings.getBool('autoupdsrc')

    @property
    def AUTOUPDALL(self) -> bool: return self.settings.getBool('autoupdall')

    @property
    def NOREPAUTO(self) -> bool: return self.settings.getBool('norepauto')

    @property
    def NOREPRAWAUTO(self) -> bool: return self.settings.getBool('noreprawauto')

    @property
    def HIDEAUPD(self) -> bool: return self.settings.getBool('hideaupd')

    @property
    def ALLOWSHADOW(self) -> bool: return self.settings.getBool('allowshadow')

    @property
    def AUTIME(self) -> int: return self.settings.getInt('autime')

    @property
    def STARTUPSHAD(self) -> bool: return self.settings.getBool('startupshad')

    @property
    def COLOR(self) -> str: return self.settings.getString('mnucolor')

    @property
    def libpath(self) -> str:
        _libpath = self._path_setting('libpath')
        return _libpath if _libpath != TAG_PAR_SETDEF else self.profile

    @property
    def BKUPPATH(self) -> str:
        _bkuppath = self._path_setting('bkuppath')
        return _bkuppath if _bkuppath != TAG_PAR_SETDEF else self.profile

    @property
    def BKUPREMOLD(self) -> bool: return self.settings.getBool('bkupremold')

    @property
    def BKUPNUM(self) -> int: return self.settings.getInt('bkupnum')

    @property
    def BKUPSTARTUP(self) -> bool: return self.settings.getBool('bkupstartup')

    @property
    def BKUPAUTO(self) -> bool: return self.settings.getBool('bkupauto')

    @property
    def BKUPTIME(self) -> int: return self.settings.getInt('bkuptime')

    @property
    def HIDEBCKPRGS(self) -> bool: return self.settings.getBool('hidebckprgs')

    @property
    def USESKINS(self) -> bool: return self.settings.getBool('useskins')

    @property
    def DIMBCKG(self) -> bool: return self.settings.getBool('dimbckg')

    @property
    def SKIN(self) -> str: return self.settings.getString('skin')

    @property
    def DEDLPTIME(self) -> int: return self.settings.getInt('dedlptime')

    @property
    def PBMETHOD(self) -> str: return self.settings.getString('pbmethod')

    @property
    def USENOWPLAY(self) -> bool: return self.settings.getBool('usenowplay')

    @property
    def NOWPLAYTIME(self) -> int: return self.settings.getInt('nowplaytime')

    @property
    def FASTBCKP(self) -> bool: return self.settings.getBool('fastbckp')

    @property
    def SAVEONREST(self) -> bool: return self.settings.getBool('saveonrest')

    @property
    def ACSSTKN(self) -> bool: return self.settings.getBool('acsstkn')

    @property
    def DBXAPPKEY(self) -> str: return self.settings.getString('DBXAPPKEY')

    @property
    def GDCLIENTID(self) -> str: return self.settings.getString('GDCLIENTID')

    @property
    def GDCLIENTSECRET(self) -> str: return self.settings.getString('GDCLIENTSECRET')

    @property
    def RELAYHOST(self) -> str: return self.settings.getString('relayhost')

    @property
    def SYNC_PROVIDER(self) -> int: return self.settings.getInt('syncprovider')

    @property
    def USESYNC(self) -> bool: return self.settings.getBool('usesync')

    @property
    def STRTUPSYNC(self) -> bool: return self.settings.getBool('strtupsync')

    @property
    def AUTOSYNC(self) -> bool: return self.settings.getBool('autosync')

    @property
    def AUTOSYNCTIME(self) -> int: return self.settings.getInt('autosynctime')

    @property
    def SYLIMITTIME(self) -> int: return self.settings.getInt('sylimittime')

    @property
    def SYLIMITCOUNT(self) -> int: return self.settings.getInt('sylimitcount')

    @property
    def USEWS(self) -> bool: return self.settings.getBool('usews')


    @property
    def AUTOWS(self) -> bool: return self.settings.getBool('autows')


    @property
    def JSIVAL(self) -> float: return self.settings.getInt('jsival') / _JSIVAL_DIVISOR

    @property
    def USELFM(self) -> bool: return self.settings.getBool('uselfm')

    @property
    def USESRV(self) -> bool: return self.settings.getBool('usesrv')

    @property
    def SRVSTATUSV(self) -> bool: return self.settings.getBool('srvstatusv')

    @property
    def SRVSTATUS(self) -> str: return self.settings.getString('srvstatus')

    # getlibpath/getbckpath/getlib removed - dead code (zero callers)

