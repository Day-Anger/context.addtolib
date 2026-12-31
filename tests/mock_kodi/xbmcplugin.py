# tests/mock_kodi/xbmcplugin.py
"""Mock of the Kodi ``xbmcplugin`` module for standalone unit tests.

The addon only uses ``setResolvedUrl`` (in call.py). Calls are recorded.
"""

from __future__ import annotations

from typing import Any, List, Tuple

# recorded calls: (handle, succeeded, listitem)
resolved_calls: List[Tuple[int, bool, Any]] = []


def setResolvedUrl(handle: int, succeeded: bool, listitem: Any) -> None:
    resolved_calls.append((handle, succeeded, listitem))


def _reset_all() -> None:
    resolved_calls.clear()