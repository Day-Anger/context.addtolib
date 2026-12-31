# resources/lib/services/pending_tasks.py
"""Work the user asked for while the library was busy.

A modifying action writes the pack, `.strm` files, the link table or the
database, which must not happen while a scan, a sync or an update holds the
run guard.  A manual run that meets a busy guard opens read-only: the work
it cannot do is written here and the service applies it when the guard is
free, with the same functions the menu calls.

The document is ATL-JSON in the profile (`pending_tasks`).  One task is
identified by the work it names, not by the tap: a second identical task is
ignored, so ten taps on "update" are one update.  A task that fails is
retried `MAX_TRIES` times and then dropped: a provider that stays down must
not make the queue grow forever.  A task older than `PENDING_TTL` is not
applied at all - the library it was made for may be gone.
"""

from __future__ import annotations

from resources.lib.constants import (
    TAG_ERR_OK, TAG_PAR_PENDING_FILE, TAG_PAR_SCRIPT_ID, Empty, FRead, FWrite,
)
from resources.lib.kodi.un import addon
from resources.lib import persistence
import resources.lib.repositories.dos as DOS
import time
import xbmc

### Work nobody could perform for a week is not what the user asked for any
### more: the library moved on, and replaying it would surprise him.
PENDING_TTL = 7 * 24 * 3600
### A failing provider is retried this many times before the task is
### dropped.  The service runs the action every minute, so this is a few
### minutes of a provider outage, not a permanent queue.
MAX_TRIES = 3
### The queue is a user's to-do list, not storage.
MAX_ENTRIES = 100


def _path() -> str:
    return DOS.join(addon.profile, TAG_PAR_PENDING_FILE)


def _key(row: dict) -> tuple:
    """Identity of the work a task names.

    Two tasks with the same key are the same work, whatever the moment they
    were asked for and however many times the user tapped.
    """
    kind = row.get('kind')
    if kind == 'tvs':
        # one source season is one task; another season is another task
        return (kind, row.get('folder'), row.get('link'), row.get('season'))
    if kind == 'scan':
        return (kind, row.get('folder'), row.get('link'), row.get('season'))
    if kind == 'mov':
        return (kind, row.get('link'), row.get('new_name'))
    if kind == 'update':
        return (kind, row.get('path') or Empty)
    return (kind,)


def _fresh(row: dict, now: float) -> bool:
    stamp = row.get('ts')
    return (isinstance(stamp, (int, float)) and not isinstance(stamp, bool)
            and 0 <= now - float(stamp) <= PENDING_TTL)


def _load() -> list:
    """The tasks that are still worth applying, oldest first."""
    packed = DOS.file2(_path(), f_type=FRead)
    if not isinstance(packed, str) or not packed:
        return []
    if not persistence.has_document_header(packed):
        return []
    try:
        decoded = persistence.decode_document(packed, 'PENDING', frozenset((1,)))
    except persistence.PersistenceFormatError as error:
        xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][pending] the queue cannot be read: '
                 f'[{error}]', xbmc.LOGWARNING)
        return []
    payload = decoded[1] if decoded is not None else None
    rows = payload.get('rows') if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return []
    now = time.time()
    return [row for row in rows if isinstance(row, dict) and _fresh(row, now)]


def _save(rows: list) -> bool:
    try:
        text = persistence.encode_document('PENDING', 1, {'rows': rows})
    except (TypeError, ValueError, persistence.PersistenceFormatError) as error:
        xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][pending] the queue cannot be built: '
                 f'[{error}]', xbmc.LOGWARNING)
        return False
    return DOS.file2(_path(), text, f_type=FWrite, f_rew=True) != -1


def entries() -> list:
    return _load()


def enqueue(entry: dict) -> bool:
    """Put one task into the queue.  Identical work is queued once."""
    row = dict(entry)
    row.setdefault('ts', time.time())
    rows = _load()
    key = _key(row)
    if any(_key(existing) == key for existing in rows):
        return False
    rows.append(row)
    return _save(rows[-MAX_ENTRIES:])


def apply_all(apply_one) -> tuple:
    """Apply every task with `apply_one(entry) -> code`.

    Returns (applied, failed).  The whole queue is rewritten once, so a run
    that applies five tasks costs one write, not five.
    """
    rows = _load()
    if not rows:
        return 0, 0
    applied = 0
    failed = 0
    keep: list = []
    for row in rows:
        try:
            code = int(apply_one(row))
        except Exception as error:
            xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][pending] [{row.get("kind")}] '
                     f'[{row.get("link")}] raised: [{error}]', xbmc.LOGWARNING)
            code = -1
        if code == TAG_ERR_OK:
            applied += 1
            continue
        failed += 1
        row['tries'] = int(row.get('tries') or 0) + 1
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}][pending] [{row.get("kind")}] '
            f'[{row.get("link") or row.get("path") or Empty}] not applied: '
            f'[{code}] (try {row["tries"]}/{MAX_TRIES})', xbmc.LOGWARNING,
        )
        if row['tries'] < MAX_TRIES:
            keep.append(row)
    _save(keep)
    return applied, failed
