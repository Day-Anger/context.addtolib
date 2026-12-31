# tests/mock_kodi/xbmc.py
"""Mock of the Kodi ``xbmc`` module for standalone unit tests.

Faithful to the real Kodi API surface used by the addon, with call
recording so tests can assert on what the addon did (log lines,
executebuiltin calls, JSON-RPC requests, ...).

Design notes:
- ``executeJSONRPC`` matches canned responses by substring of the command
  (the addon builds JSON-RPC commands as strings). Register responses via
  ``xbmc._jsonrpc_responses[substring] = json_string``.
- ``getInfoLabel`` returns from a plain dict (exact label match).
- ``Monitor`` supports abort-after-N-waits so service loops can be tested
  without real time passing.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

# --- log levels -----------------------------------------------------------
# LOGNOTICE/LOGSEVERE were REMOVED in Kodi 19 (-> LOGINFO/LOGFATAL);
# the mock must not define them - code using them must fail in tests too
LOGDEBUG = 0
LOGINFO = 1
LOGWARNING = 3
LOGERROR = 4
LOGFATAL = 6
LOGNONE = 7

# --- playlist types -------------------------------------------------------
PLAYLIST_MUSIC = 0
PLAYLIST_VIDEO = 1

# --- window ids -----------------------------------------------------------
WINDOW_HOME = 10000
WINDOW_DIALOG_VIDEO_INFO = 12003

# --- recorded calls -------------------------------------------------------
# Every xbmc.log() call is appended here as (msg, level).
log_calls: List[tuple] = []
# Every xbmc.executebuiltin() call is appended here as (cmd, wait).
builtin_calls: List[tuple] = []


def log(msg: str, level: int = LOGDEBUG) -> None:
    """Record a log call (no output)."""
    log_calls.append((msg, level))


def executebuiltin(cmd: str, wait: bool = False) -> None:
    """Record an executebuiltin call."""
    builtin_calls.append((cmd, wait))


def sleep(msec: int) -> None:
    """No-op sleep (tests must not actually wait)."""
    pass


def getCurrentWindowId() -> int:
    return WINDOW_HOME


def getCurrentWindowDialogId() -> int:
    return 0


# --- JSON-RPC -------------------------------------------------------------
# substring -> JSON string response
_jsonrpc_responses: Dict[str, str] = {}
# recorded commands (full strings)
jsonrpc_calls: List[str] = []


def executeJSONRPC(jsonrpccommand: str) -> str:
    """Return a canned response whose key is a substring of the command.

    unregistered commands return an ERROR response like real Kodi
    (the old permissive ``{"result": {}}`` default hid error-handling
    regressions - e.g. js() returning None paths).
    """
    jsonrpc_calls.append(jsonrpccommand)
    for key, response in _jsonrpc_responses.items():
        if key in jsonrpccommand:
            return response
    return json.dumps({"jsonrpc": "2.0", "error": {"code": -32601, "message": "Method not found"}, "id": 1})


def _reset_jsonrpc() -> None:
    _jsonrpc_responses.clear()
    jsonrpc_calls.clear()


# --- getInfoLabel ---------------------------------------------------------
# exact label -> value
_infolabels: Dict[str, str] = {}


def getInfoLabel(cLine: str) -> str:
    return _infolabels.get(cLine, "")


def _reset_infolabels() -> None:
    _infolabels.clear()


# --- getCondVisibility ----------------------------------------------------
# condition -> bool; unknown conditions answer False, like an unset one does
_conditions: Dict[str, bool] = {}


def getCondVisibility(condition: str) -> bool:
    return bool(_conditions.get(condition, False))


def _set_condition(condition: str, value: bool) -> None:
    _conditions[condition] = bool(value)


def _reset_conditions() -> None:
    _conditions.clear()


# --- Monitor --------------------------------------------------------------
class Monitor:
    """Controllable abort: set ``_abort`` directly, or ``_abort_after``
    to abort after N waitForAbort() calls (for service-loop tests)."""

    _abort = False
    _abort_after: Optional[int] = None
    _wait_count = 0

    def abortRequested(self) -> bool:
        return self._abort or (
            self._abort_after is not None and self._wait_count >= self._abort_after
        )

    def waitForAbort(self, timeout: float = 0.0) -> bool:
        self._wait_count += 1
        return self.abortRequested()

    @classmethod
    def _reset(cls) -> None:
        cls._abort = False
        cls._abort_after = None
        cls._wait_count = 0


# --- Player ---------------------------------------------------------------
class Player:
    """Minimal player state machine (isPlaying / getPlayingFile / seek)."""

    def __init__(self) -> None:
        self._playing = False
        self._video = False
        self._file = ""
        self._time = 0.0
        self._total = 0.0

    def isPlaying(self) -> bool:
        return self._playing

    def isPlayingVideo(self) -> bool:
        return self._playing and self._video

    def getPlayingFile(self) -> str:
        return self._file

    def getTime(self) -> float:
        return self._time

    def getTotalTime(self) -> float:
        return self._total

    def seekTime(self, seekTime: float) -> None:
        self._time = seekTime

    def stop(self) -> None:
        self._playing = False

    def play(self, item: Any, listitem: Any = None, windowed: bool = False) -> None:
        self._playing = True
        self._file = item if isinstance(item, str) else str(item)


# --- PlayList -------------------------------------------------------------
class PlayList:
    def __init__(self, playlist: int) -> None:
        self._playlist = playlist
        self._items: List[Any] = []

    def clear(self) -> None:
        self._items.clear()

    def add(self, url: str, listitem: Any = None, index: int = -1) -> None:
        self._items.append(url)

    def size(self) -> int:
        return len(self._items)


# --- Actor ----------------------------------------------------------------
class Actor:
    """Kodi 21 ``xbmc.Actor`` — cast member for ``InfoTagVideo.setCast()``."""

    def __init__(
        self,
        name: str = "",
        role: str = "",
        order: int = 0,
        thumbnail: str = "",
    ) -> None:
        self.name = name
        self.role = role
        self.order = order
        self.thumbnail = thumbnail


# --- getIPAddress -------------------------------------------------------
# Kodi-reported primary address (used by the LAN-IP stack as priority 1).
# Tests set ``xbmc._ip_address`` directly; empty means "no address".
_ip_address: str = ""


def getIPAddress() -> str:
    return _ip_address


def _reset_ipaddress() -> None:
    global _ip_address
    _ip_address = ""


# --- reset helper (used by tests/helpers.py) ------------------------------
def _reset_all() -> None:
    log_calls.clear()
    builtin_calls.clear()
    _reset_jsonrpc()
    _reset_infolabels()
    _reset_conditions()
    _reset_ipaddress()
    Monitor._reset()
