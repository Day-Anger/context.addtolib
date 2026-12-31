# resources/lib/services/watch_events.py
"""Kodi announces every watched-state change; keep the moment it happened.

Kodi has no modified column for a row: `playcount` and `lastplayed` are the
state, not the time of a click, so an unmark cannot be dated from the database.
`CAnnouncementManager` does send the click itself:

    VideoLibrary.OnUpdate {"item": {"id": 1275, "type": "episode"}, "playcount": 0}

That event is exact: the row and the new count, at the moment it happened.

It carries the box-local row id, so the id is turned into the file identity and
the row's `dateadded` right away (one JSON-RPC read) and stored in
`LIB/watch.pending`.  The sync stamps the record with that time, and the shared
document then orders the change against every box - the same clock a play
already travels with.

Own writes need no filtering here: an observation is only used for a row whose
library state differs from the shared document, and the addon's own write makes
the two agree, so a self-caused event never becomes a change.

The file is machine-local (it names this box's rows) and is never uploaded.
"""
from __future__ import annotations

import json
import time

import xbmc

from resources.lib.constants import (
    FRead, FWrite, TAG_PAR_SCRIPT_ID, TAG_PAR_WATCH_PENDING_FILE,
)
from resources.lib.kodi.un import LIB
from resources.lib.repositories import dos as DOS

PENDING_MAX = 400
PENDING_KEEP_SEC = 7 * 24 * 3600

_METHODS = {
    'episode': ('VideoLibrary.GetEpisodeDetails', 'episodeid', 'episodedetails'),
    'movie': ('VideoLibrary.GetMovieDetails', 'movieid', 'moviedetails'),
}


def pending_path() -> str:
    return DOS.join(LIB.lib, TAG_PAR_WATCH_PENDING_FILE)


def _load() -> list:
    try:
        raw = DOS.file2(pending_path(), f_type=FRead)
        data = json.loads(raw) if isinstance(raw, str) and raw else []
    except Exception:
        return []
    return data if isinstance(data, list) else []


def _save(entries: list) -> bool:
    try:
        return DOS.file2(pending_path(), json.dumps(entries, separators=(',', ':')),
                         f_type=FWrite, f_rew=True) != -1
    except Exception as error:
        xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][watch] pending write failed: [{error}]',
                 xbmc.LOGWARNING)
        return False


def _row_details(kind: str, row_id: int) -> dict:
    """file + dateadded of the announced row, straight from Kodi."""
    method, id_name, payload = _METHODS[kind]
    command = json.dumps({
        'jsonrpc': '2.0',
        'method': method,
        'params': {id_name: int(row_id), 'properties': ['file', 'dateadded']},
        'id': 1,
    })
    try:
        value = json.loads(xbmc.executeJSONRPC(command))
    except (ValueError, TypeError):
        return {}
    result = value.get('result') if isinstance(value, dict) else None
    details = result.get(payload) if isinstance(result, dict) else None
    return details if isinstance(details, dict) else {}


def observe(kind: str, row_id: int, playcount: int, ts: float | None = None) -> bool:
    """Record one announced change.  False when the row cannot be named."""
    if kind not in _METHODS:
        return False
    details = _row_details(kind, row_id)
    file = details.get('file')
    if not file:
        return False
    # the identity and the row stamp are the sync's own rules: imported here so
    # this module stays importable without the sync service (the monitor calls
    # it before any run exists)
    from resources.lib.services.sync import _row_added, _ws_id

    ident = _ws_id(file, kind == 'movie')
    if not ident:
        return False
    entry = {
        'file': ident,
        'watched': 1 if int(playcount or 0) else 0,
        'added': float(_row_added(details) or 0.0),
        'ts': float(ts if ts is not None else time.time()),
        'is_movie': kind == 'movie',
    }
    entries = [item for item in _load() if item.get('file') != ident]
    entries.append(entry)
    cutoff = time.time() - PENDING_KEEP_SEC
    entries = [item for item in entries
               if float(item.get('ts') or 0.0) >= cutoff][-PENDING_MAX:]
    return _save(entries)


def load_pending() -> list:
    """The observations this box has not consumed yet."""
    return [item for item in _load() if isinstance(item, dict) and item.get('file')]


def prune(older_than: float) -> None:
    """Drop the observations the run that started at `older_than` consumed."""
    entries = _load()
    kept = [item for item in entries
            if float(item.get('ts') or 0.0) > older_than]
    if len(kept) != len(entries):
        _save(kept)
