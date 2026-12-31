# resources/lib/utils/tools.py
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
########## TOOLS:

### Import modules ...
import datetime
import time
import xbmc
from typing import Callable

# Bind the datetime pieces once, at import.  Kodi puts every installed addon
# on sys.path, so a backport module can be imported as `datetime` and a
# host-broken interpreter left `datetime.datetime.strptime` unusable - which
# aborted the sync action five times on a live box.  Resolving through the
# module object at call time is what made that possible.
_datetime_cls = datetime.datetime
_utc = datetime.timezone.utc

from resources.lib.constants import Dot, Empty, Space
from resources.lib.utils.deecode import de


### Tools ...
# e(de(...)) collapsed: on Python 3 e() is identity (str->str,
# undecodable bytes pass through), only the de() bytes-decoding is live
def set_lower(text): return de(text).lower()


def set_cap(text): return de(text).capitalize()

# setUpper removed - dead code (zero callers)


def set_cap_all(text): return de(text).title()


def sbool(sval): return sval in ['True', 'true']


def norm_name(name): return de(set_cap(de(name).replace(Dot, Space)))


def wait(intv): time.sleep(intv)


def inte(val):
    try:
        return int(val) if val else 0
    except (ValueError, TypeError):
        return 0  # non-numeric external input degrades to 0


def flte(val):
    try:
        return float(val) if val else 0.0
    except (ValueError, TypeError):
        return 0.0  # non-numeric external input degrades to 0


def timefromsec(seccount, numform, sep):
    lsec = seccount

    sec = lsec % (24 * 3600)
    lhou = int(sec // 3600)
    sec %= 3600
    rmin = int(sec // 60)
    sec %= 60
    rsec = int(sec)


    _sep = sep
    def _tpl(val): return numform.format(val)

    HOU = [_tpl(lhou), _sep] if lhou else [Empty, Empty]
    MIN = [_tpl(rmin), _sep]
    SEC = [_tpl(rsec)]

    return HOU+MIN+SEC



def is_wait(cond, fnc, timeout):
    monitor = xbmc.Monitor()
    wait_time = 0
    while True:
        if monitor.abortRequested(): return False  # Kodi shutdown wins over the wait
        if cond != fnc()      : return True
        if wait_time > timeout : return False
        time.sleep(1); wait_time += 1


def get_uniqname(item, seq):
    # same result as the old range(len)+`in`-scan (first free
    # 'item - N' suffix, unchecked last try when all N taken), but O(n)
    # via a set instead of O(n^2) via per-probe list scans
    if item not in seq: return item
    taken = set(seq)
    uniqname = item
    for idx in range(1, len(seq) + 1):
        uniqname = f'{item} - {idx}'
        if uniqname not in taken: return uniqname
    return uniqname


class Struct:
    # plain attribute bag (default setattr; explicit __del__ below)

    def __del__(self):
        self.__dict__.clear()


def getdate():
    return time.strftime('%y-%m-%d')

def getunftime():
    return time.strftime('%H-%M-%S')

def getdtcode(strtime):
    return time.strftime('%d.%m.%y.%H.%M.%S', time.gmtime(strtime)) if strtime else Empty


def parse_cloud_mtime(value):
    """Cloud listing timestamps (Dropbox '2023-05-22T19:13:31Z', Drive
    RFC3339 with optional millis) -> float epoch. Unparseable -> 0.0,
    which reads as 'modified' downstream (safe direction: fetch+compare,
    never silent skip)."""
    if not isinstance(value, str) or not value:
        return 0.0
    text = value.strip()
    if text.endswith(('Z', 'z')):
        text = text[:-1]
    for fmt in ('%Y-%m-%dT%H:%M:%S.%f', '%Y-%m-%dT%H:%M:%S'):
        try:
            return _datetime_cls.strptime(text, fmt).replace(
                tzinfo=_utc).timestamp()
        except (ValueError, TypeError, AttributeError):
            # A host that leaves the datetime module unusable (an addon's
            # backport on sys.path, a patched interpreter) raised a bare
            # TypeError here and aborted the whole sync action.  Unparseable
            # is the documented, safe outcome: 0.0 reads as 'modified'.
            continue
    return 0.0

# The directories whose library files were written or removed during a run.
#
# A scan is only needed for a folder that something changed: a scan of an
# unchanged folder walks every file and finds what the database already knows.
# Two calls in a row (mnu_rawadd after writing, _mnu_chknew right after it)
# would scan the same folder twice with nothing written in between.  The mark
# is what tells them apart: the first call consumes it, the second finds none.
_library_writes: list[str] = []


def _write_key(path: str) -> str:
    text = str(path).replace('\\', '/')
    while text.endswith('/'):
        text = text[:-1]
    return text.casefold()


# What counts as a library path.
#
# tools cannot import the library layer - the library layer imports tools - so the
# check is registered here by the layer that owns the root. Without a check the
# mark is blind: the format-4 staging holds .strm files while a pack is compared
# and is removed before the scan is asked, so its mark became a scan request for a
# directory that no longer exists.
_library_filter: Callable[[str], bool] | None = None


def set_library_filter(predicate: Callable[[str], bool] | None) -> None:
    global _library_filter
    _library_filter = predicate


def is_library_path(path: str) -> bool:
    """True when `path` is inside the library.

    With no check registered nothing is filtered: the mark keeps the behaviour it
    had before the library root was known.
    """
    if _library_filter is None:
        return True
    return bool(_library_filter(path))


def mark_library_write(path: str) -> None:
    """A library file of this directory was written or removed.

    Only a path inside the library is a library write - see `is_library_path`.

    A folder is marked once per run: the scan that consumes the mark walks the
    folder as it is at that moment, so a second mark of the same folder would
    make the same folder be scanned twice for the same state.
    """
    if path and is_library_path(path) and path not in _library_writes:
        _library_writes.append(path)


def library_writes(under: str = Empty) -> list[str]:
    """The marked directories under `under`, in the order they were written."""
    if not under:
        return list(_library_writes)
    key = _write_key(under)
    return [p for p in _library_writes
            if _write_key(p) == key or _write_key(p).startswith(key + '/')]


def take_library_writes(under: str = Empty) -> list[str]:
    """Consume the marks under `under` (all marks when `under` is empty).

    Consuming is what makes one scan per folder per run: the caller that wrote
    the folder takes the mark, and a caller that only asks to scan an unchanged
    folder finds nothing to scan.
    """
    taken = library_writes(under)
    for path in taken:
        _library_writes.remove(path)
    return taken


def clear_library_writes() -> None:
    """Start the run with an empty set - marks of a previous run are not this
    run's work."""
    _library_writes.clear()


# cmpListsRem removed - dead code (zero callers)
# clip_copy/clip_paste removed with vendored pyperclip (Phase 4a):
# desktop uses the Open button + system Ctrl+V, boxes use QR/relay



