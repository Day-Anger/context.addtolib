# tests/mock_kodi/xbmcaddon.py
"""Mock of the Kodi ``xbmcaddon`` module for standalone unit tests.

``Addon(id=...)`` returns an instance backed by a shared settings dict
(``_settings``) and addon-info dict (``_addon_info``). Tests configure
defaults via ``xbmcaddon._set_settings({...})`` / ``_set_addon_info({...})``
and reset state via ``_reset_all()``.

``getLocalizedString`` returns the numeric id as a string by default
(so ``tl()`` falls back to the raw tag), or a mapped value if the test
registers one in ``_localized``.
"""

from __future__ import annotations
from typing import Any, Dict, List


# --- shared state ---------------------------------------------------------
_addon_info: Dict[str, str] = {
    "id": "context.addtolib",
    "name": "Add to Lib",
    "version": "2.0.0",
    "author": "Taifxx",
    "path": "special://home/addons/context.addtolib/",
    "profile": "special://profile/addon_data/context.addtolib/",
    "icon": "icon.png",
    "fanart": "fanart.jpg",
}
_settings: Dict[str, Any] = {}
_localized: Dict[int, str] = {}

# recorded setSetting calls: (key, value)
set_setting_calls: List[tuple] = []


def _set_addon_info(info: Dict[str, str]) -> None:
    _addon_info.update(info)


def _set_settings(settings: Dict[str, Any]) -> None:
    _settings.clear()
    _settings.update(settings)


def _set_localized(mapping: Dict[int, str]) -> None:
    _localized.clear()
    _localized.update(mapping)


def _reset_all() -> None:
    _addon_info.clear()
    _addon_info.update({
        "id": "context.addtolib",
        "name": "Add to Lib",
        "version": "2.0.0",
        "author": "Taifxx",
        "path": "special://home/addons/context.addtolib/",
        "profile": "special://profile/addon_data/context.addtolib/",
        "icon": "icon.png",
        "fanart": "fanart.jpg",
    })
    _settings.clear()
    _localized.clear()
    set_setting_calls.clear()


class Settings:
    """Dict-backed settings with Kodi-style typed getters."""

    def getBool(self, key: str) -> bool:
        value = _settings.get(key, False)
        if isinstance(value, str):
            return value.lower() in ("true", "1", "yes")
        return bool(value)

    def getInt(self, key: str) -> int:
        value = _settings.get(key, 0)
        try:
            return int(value)
        except (TypeError, ValueError):
            return 0

    def getString(self, key: str) -> str:
        value = _settings.get(key, "")
        return str(value)

    def setSetting(self, key: str, value: Any) -> None:
        _settings[key] = value
        set_setting_calls.append((key, value))


class Addon:
    """Mirrors ``xbmcaddon.Addon(id=...)`` — instantiate directly."""

    def __init__(self, id: str = "", *args, **kwargs) -> None:
        self._id = id or _addon_info.get("id", "")
        self._settings_obj = Settings()

    def getAddonInfo(self, id: str) -> str:
        return _addon_info.get(id, "")

    def getSetting(self, key: str) -> str:
        # real Kodi: the legacy accessor answers the raw value for every
        # setting type, including the `path` ones Settings.getString refuses
        # on Kodi 22
        value = _settings.get(key, "")
        return str(value)

    def getLocalizedString(self, id: int) -> str:
        if id in _localized:
            return _localized[id]
        return str(id)

    def getSettings(self) -> Settings:
        return self._settings_obj

    def setSetting(self, id: str, value: Any) -> None:
        self._settings_obj.setSetting(id, value)
