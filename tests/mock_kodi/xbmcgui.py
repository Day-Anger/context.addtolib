# tests/mock_kodi/xbmcgui.py
"""Mock of the Kodi ``xbmcgui`` module for standalone unit tests.

All dialogs record their calls (``dialog_calls``) so tests can assert on
notifications, yes/no results, selections, etc. Return values are
configurable per test via the ``_dialog_returns`` dict keyed by method
name (``'yesno'``, ``'select'``, ``'input'``, ``'numeric'``, ...).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

# --- notification icons ---------------------------------------------------
NOTIFICATION_INFO = "info"
NOTIFICATION_WARNING = "warning"
NOTIFICATION_ERROR = "error"

# --- recorded calls -------------------------------------------------------
# (dialog_class, method, args) tuples
dialog_calls: List[tuple] = []
# method name -> return value (or callable(args) -> value)
_dialog_returns: Dict[str, Any] = {}


def _reset_all() -> None:
    dialog_calls.clear()
    _dialog_returns.clear()


def _next_return(method: str, args: tuple) -> Any:
    """Resolve the configured return value for a dialog method."""
    if method not in _dialog_returns:
        return None
    value = _dialog_returns[method]
    if callable(value):
        return value(*args)
    return value


class Dialog:
    """Records calls; returns configured values."""

    def notification(self, heading: str, message: str, icon: str = NOTIFICATION_INFO, time: int = 5000) -> None:
        dialog_calls.append(("Dialog.notification", heading, message, icon, time))

    def ok(self, heading: str, line1: str, line2: str = "", line3: str = "") -> bool:
        dialog_calls.append(("Dialog.ok", heading, line1, line2, line3))
        return bool(_next_return("ok", (heading, line1, line2, line3)))

    def yesno(self, heading: str, line1: str, line2: str = "", line3: str = "", nolabel: str = "", yeslabel: str = "") -> bool:
        dialog_calls.append(("Dialog.yesno", heading, line1, line2, line3, nolabel, yeslabel))
        return bool(_next_return("yesno", (heading, line1, line2, line3, nolabel, yeslabel)))

    def select(self, heading: str, list: List[str], autoclose: int = 0, preselect: int = -1) -> int:
        dialog_calls.append(("Dialog.select", heading, list, autoclose, preselect))
        # a configured 0 means "first item selected" (real Kodi); the
        # old `or -1` coerced it to cancel and inverted selection semantics
        value = _next_return("select", (heading, list, autoclose, preselect))
        return -1 if value is None else int(value)

    def multiselect(self, heading: str, list: List[str], autoclose: int = 0, preselect: List[int] = None, useDetails: bool = False) -> Optional[List[int]]:
        dialog_calls.append(("Dialog.multiselect", heading, list, autoclose, preselect, useDetails))
        return _next_return("multiselect", (heading, list, autoclose, preselect, useDetails))

    def input(self, heading: str, defaultt: str = "", type: int = 0, option: int = 0, autoclose: int = 0) -> str:
        dialog_calls.append(("Dialog.input", heading, defaultt, type, option, autoclose))
        return str(_next_return("input", (heading, defaultt, type, option, autoclose)) or "")

    def numeric(self, type: int, heading: str, defaultt: str = "") -> str:
        dialog_calls.append(("Dialog.numeric", type, heading, defaultt))
        return str(_next_return("numeric", (type, heading, defaultt)) or "")

    def browse(self, type: int, heading: str, shares: str, mask: str = "", useThumbs: bool = False, treatAsFolder: bool = False, defaultt: str = "") -> str:
        dialog_calls.append(("Dialog.browse", type, heading, shares, mask, useThumbs, treatAsFolder, defaultt))
        return str(_next_return("browse", (type, heading, shares, mask, useThumbs, treatAsFolder, defaultt)) or "")

    def browseSingle(self, type: int, heading: str, shares: str, mask: str = "", useThumbs: bool = False, treatAsFolder: bool = False, defaultt: str = "") -> str:
        dialog_calls.append(("Dialog.browseSingle", type, heading, shares, mask, useThumbs, treatAsFolder, defaultt))
        return str(_next_return("browseSingle", (type, heading, shares, mask, useThumbs, treatAsFolder, defaultt)) or "")


class DialogProgress:
    def __init__(self) -> None:
        self._created = False
        self._percent = 0

    # v19 deprecated line1/line2/line3 - single multi-line message
    def create(self, heading: str, message: str = "") -> None:
        self._created = True
        dialog_calls.append(("DialogProgress.create", heading, message))

    def update(self, percent: int, message: str = "") -> None:
        self._percent = percent
        dialog_calls.append(("DialogProgress.update", percent, message))

    def close(self) -> None:
        self._created = False
        dialog_calls.append(("DialogProgress.close",))

    def iscanceled(self) -> bool:
        return bool(_next_return("progress_iscanceled", ()))


class DialogProgressBG:
    def __init__(self) -> None:
        self._created = False
        self._percent = 0

    def create(self, heading: str, message: str = "") -> None:
        self._created = True
        dialog_calls.append(("DialogProgressBG.create", heading, message))

    def update(self, percent: int, heading: str = "", message: str = "") -> None:
        self._percent = percent
        dialog_calls.append(("DialogProgressBG.update", percent, heading, message))

    def close(self) -> None:
        self._created = False
        dialog_calls.append(("DialogProgressBG.close",))


class ListItem:
    def __init__(self, label: str = "", label2: str = "", path: str = "", offscreen: bool = False) -> None:
        self._label = label
        self._label2 = label2
        self._path = path
        self._info: Dict[str, Any] = {}
        self._properties: Dict[str, str] = {}
        self._art: Dict[str, str] = {}
        self._videoinfo = InfoTagVideo()

    def setLabel(self, label: str) -> None:
        self._label = label

    def setLabel2(self, label2: str) -> None:
        self._label2 = label2

    def setPath(self, path: str) -> None:
        self._path = path

    def setInfo(self, type: str, infoLabels: Dict[str, Any]) -> None:
        self._info = dict(infoLabels)

    def setProperty(self, key: str, value: str) -> None:
        self._properties[key] = value

    def setArt(self, art: Any, value: str = "") -> None:
        # real Kodi API: setArt(dict) - the (key, value) form is kept for
        # callers that pass a single key
        if isinstance(art, dict):
            self._art.update(art)
        else:
            self._art[art] = value

    def getVideoInfoTag(self) -> "InfoTagVideo":
        return self._videoinfo

    def getLabel(self) -> str:
        return self._label

    def getPath(self) -> str:
        return self._path


class InfoTagVideo:
    def __init__(self) -> None:
        self._values: Dict[str, Any] = {}

    def setDbId(self, dbid: int, type: str) -> None:
        self._values["dbid"] = dbid
        self._values["dbtype"] = type

    def setTitle(self, title: str) -> None:
        self._values["title"] = title

    def setPlot(self, plot: str) -> None:
        self._values["plot"] = plot

    def setPlotOutline(self, plotoutline: str) -> None:
        self._values["plotoutline"] = plotoutline

    def setOriginalTitle(self, title: str) -> None:
        self._values["originaltitle"] = title

    def setYear(self, year: int) -> None:
        self._values["year"] = year

    def setSeason(self, season: int) -> None:
        self._values["season"] = season

    def setEpisode(self, episode: int) -> None:
        self._values["episode"] = episode

    def setRating(self, rating: float) -> None:
        self._values["rating"] = rating

    def setVotes(self, votes: str) -> None:
        self._values["votes"] = votes

    def setDuration(self, duration: int) -> None:
        self._values["duration"] = duration

    def setGenre(self, genre: str) -> None:
        self._values["genre"] = genre

    def setGenres(self, genres: List[str]) -> None:
        self._values["genre"] = genres

    def setCountries(self, countries: List[str]) -> None:
        self._values["country"] = countries

    def setDirectors(self, directors: List[str]) -> None:
        self._values["director"] = directors

    def setStudios(self, studios: List[str]) -> None:
        self._values["studio"] = studios

    def setWriters(self, writers: List[str]) -> None:
        self._values["writer"] = writers

    def setMpaa(self, mpaa: str) -> None:
        self._values["mpaa"] = mpaa

    def setDateAdded(self, date: str) -> None:
        self._values["dateadded"] = date

    def setFirstAired(self, aired: str) -> None:
        self._values["firstaired"] = aired

    def setTvShowTitle(self, title: str) -> None:
        self._values["tvshowtitle"] = title

    def setDirector(self, director: str) -> None:
        self._values["director"] = director

    def setWriter(self, writer: str) -> None:
        self._values["writer"] = writer

    def setCast(self, cast: List[Any]) -> None:
        # Kodi 21 expects xbmc.Actor objects; store a plain (name, role)
        # representation so tests can assert on values.
        self._values["cast"] = [
            (a.name, a.role) if hasattr(a, "name") else a for a in cast
        ]

    def setIMDBNumber(self, imdbnumber: str) -> None:
        self._values["imdbnumber"] = imdbnumber

    def setPremiered(self, premiered: str) -> None:
        self._values["premiered"] = premiered

    def setPlaycount(self, playcount: int) -> None:
        self._values["playcount"] = playcount

    def setResumePoint(self, time: float, totaltime: float) -> None:
        self._values["resume"] = (time, totaltime)


class WindowXMLDialog:
    """Base for the addon's custom dialogs (CAltDTmpl)."""

    def __init__(self, xmlFilename: str, scriptPath: str, defaultSkin: str = "Default", defaultRes: str = "720p", *args, **kwargs) -> None:
        self._xml = xmlFilename
        self._scriptPath = scriptPath
        self._stopped = False

    def doModal(self) -> None:
        pass

    def close(self) -> None:
        self._stopped = True

    def show(self) -> None:
        pass


def getCurrentWindowId() -> int:
    return 10000


def getCurrentWindowDialogId() -> int:
    return 0