# resources/lib/services/sync.py
from __future__ import annotations
#
#     Copyright (C) 2016 Taifxx
#     Copyright (C) 2026 Day-Anger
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
########## Dropbox Sync:

### Import modules ...
from .gdriveapi import GDriveConnect
from resources.lib.constants import (
    Empty, BACKSLASH, Dot, FORWARDSLASH, FRead, FWrite, NewLine, SYNC_PROVIDER_DROPBOX, TAG_DLG_DBXPRGSMSGS,
    TAG_DLG_MERGEC_HEAD, TAG_DLG_MERGEC_MINE, TAG_DLG_MERGEC_SKIP, TAG_DLG_MERGEC_THEIRS,
    TAG_ERR_DBXRAISE, TAG_PAR_DROPBOX_CORR_FILE, TAG_PAR_SYNCDONE_FILE, TAG_PAR_SYNCREQ_FILE,
    TAG_PAR_DROPBOX_LCODE, TAG_PAR_DROPBOX_LF, TAG_PAR_DROPBOX_LISEPREC,
    TAG_PAR_DROPBOX_LISEPTM, TAG_PAR_DROPBOX_LI_FILE, TAG_PAR_DROPBOX_LI_S_FILE,
    TAG_PAR_DROPBOX_LI_T_FILE, TAG_PAR_DROPBOX_MSGSEP, TAG_PAR_DROPBOX_SYNC_FILE,
    TAG_PAR_DROPBOX_SYNC_T_DIR, TAG_PAR_DROPBOX_SYNC_T_FILE, TAG_PAR_DROPBOX_TMPL,
    TAG_PAR_DROPBOX_UID_FILE, TAG_PAR_FORMAT4_FILE, TAG_PAR_INDEX4_FILE,
    TAG_PAR_INDEX4_CACHE, TAG_PAR_INDEX4_REV,
    TAG_PAR_DIGESTCACHE_FILE,
    TAG_PAR_LIB_FOLDER,
    TAG_PAR_SCRIPT_ID,
    TAG_PAR_TVSPACK_LSEP, TAG_PAR_TVSPACK_PSEP,
    TAG_PAR_TVSPACK_SSEP, TAG_PAR_WATCH_BASE_FILE, TAG_PAR_WS_FILE,
    TAG_PAR_WS_TMP_FILE,
    TAG_PAR_SHOWMETA_FILE,
)
from resources.lib.utils.tools import getdtcode, parse_cloud_mtime, wait
from resources.lib import persistence
from resources.lib.kodi.comps import PATTERN
from resources.lib.kodi.un import LIB, addon, tl
from resources.lib.kodi.progress import CProgress
from secrets import randbelow
import functools
import hashlib
import json
import math
import os
import re
import threading
import time
import unicodedata
import xbmc
import xbmcgui
import xbmcvfs
from typing import Any
import resources.lib.kodi.gui as GUI
import resources.lib.repositories.dos as DOS
import resources.lib.services.sync_format4 as sync_format4
import resources.lib.services.library_meta as library_meta

# No `datetime` on purpose: `datetime.strptime` (and `time.strptime`) import
# the `_strptime` module at call time, and a live Kodi interpreter can carry a
# poisoned entry for it - on the owner box `sys.modules['_strptime']` is None,
# so every call raised `TypeError: 'NoneType' object is not callable` and every
# date marker came out 0.0.  The two shapes the addon reads are fixed-width, so
# `_kodi_time` parses its date by hand; `tools.parse_cloud_mtime` still carries
# the `datetime` path and is degraded on such a box (0.0 = "modified", the safe
# direction).

### One sync at a time per process: the service runs sync + watchsync on
### concurrent worker threads while the remote lock file is check-then-act
### (both can pass it within the same tick) - without this the two full
### uploads interleave and mkdir 409s on the same tmp paths. Cross-process
### (context menu) collisions stay on the remote lock + tolerant mkdir.
_sync_mutex = threading.Lock()

# The local copies of the two cloud documents, keyed by the remote revision.
# The watch statuses are 496 KB and the cards 150 KB; the service asks for
# both every few minutes, and on a box with 512 MB of RAM and a weak link the
# download is the whole cost of an idle run.  The revision is one metadata
# call (a few hundred bytes), and the copy is used while the revision holds.
WATCH_COPY = 'watchsync.copy'
CARDS_COPY = 'showmeta.copy'
CARDS_STATE = 'cards.state'


def _serialized(fn):
    @functools.wraps(fn)
    def _wrap(*args, **kwargs):
        with _sync_mutex:
            return fn(*args, **kwargs)
    return _wrap


### Stale cloud lock reclaim...
# The remote lock file is a cross-device mutex.  A device that dies between
# creating and releasing it leaves the file in the cloud, and from then on
# every sync on every device fails the provider CAS and returns -2: the
# library stops syncing with no error anywhere.  The token embeds the
# acquiring timestamp, so an abandoned lock is reclaimable instead of
# permanent.  Generous on purpose: a real sync of a large library must never
# be stolen out from under its owner.
STALE_CLOUD_LOCK_AGE = 1800.0
# A resume number is a duration in seconds; the precision a library can hold
# is milliseconds.  Two boxes hold the same 48:41.557 as two adjacent doubles
# (2921.557 and 2921.5570000000002): one box's Kodi answers the value it got
# from a JSON-RPC write, the other answers the one it computed from the stream.
# Compared exactly they never meet, and the row is written to the library on
# every run - two commits per run, each one announcing
# VideoLibrary.OnUpdate.  Everything that builds, merges, compares or stores a
# watch record is normalized here, so the document and every library hold one
# spelling of a resume point.
RESUME_PRECISION = 3
# What the library can actually answer: whole seconds (see _states_equal).
RESUME_TOLERANCE = 1.0
# Kodi's own thresholds (advancedsettings.xml, <video>).  Kodi creates a resume
# point only after ignoresecondsatstart (180 s) and only before
# (100 - ignorepercentatend)% of the runtime (8%, so the last 8% is ignored);
# the item is marked watched at playcountminimumpercent (90%).  A resume the
# player would never create is not a resume for the sync either.
RESUME_MIN_SECONDS = 180.0
RESUME_END_SHARE = 0.92
WATCHED_MIN_SHARE = 0.90
# A crash between "publish the marker" and "clear the marker" leaves that
# marker in the shared cloud.  Nothing reads it automatically, but it piles up
# and the next person to open the unlock dialog is greeted by a phantom
# "a sync crashed" prompt.  The window is generous: a real transaction on a
# large library must never be declared abandoned while it is still running.
STALE_MARKER_AGE = 3600.0


def _lock_token_age(raw: str) -> float | None:
    """Seconds since a '<uid>-<epoch>-<rand>' lock token was minted.

    None means "cannot tell" - an unreadable or foreign token is never
    treated as stale, so a real holder is never stolen from.
    """
    if not isinstance(raw, str):
        return None
    parts = raw.strip().split('-')
    if len(parts) < 2:
        return None
    try:
        taken = float(parts[-2])
    except ValueError:
        return None
    age = time.time() - taken
    # a clock running ahead of the lock's would yield a negative age
    return age if age >= 0 else None


def _iso_age_seconds(meta: Any) -> float | None:
    """Seconds since a cloud file's provider stamp, or None.

    Dropbox answers `server_modified`, Drive `modifiedTime`; a torn or foreign
    answer carries neither, and then the age is genuinely unknown - an
    unparseable stamp must not read as "ancient" (parse_cloud_mtime answers
    0.0 for it, which would make everything older than any threshold).
    """
    if not isinstance(meta, dict):
        return None
    for key in ('server_modified', 'client_modified', 'modifiedTime',
                'modified_time', 'modifiedDate'):
        stamp = meta.get(key)
        if not stamp or not isinstance(stamp, str):
            continue
        taken = parse_cloud_mtime(stamp)
        if not taken:
            continue
        age = time.time() - taken
        return age if age >= 0 else None
    return None


### Sync types constants (shared with the format-4 module - see
### resources/lib/constants.py, they live there to avoid an import cycle)...
STYPE_NO_SYNC = 0
STYPE_UPLOAD = 1
STYPE_DOWNLOAD = 2
STYPE_MERGED = 3
STYPE_UPLOAD_FULL = 11
STYPE_DOWNLOAD_FULL = 22


class _CloudManifestError(Exception):
    """A cloud manifest exists but could not be read or validated."""


def _execute_mutation(command: str) -> bool:
    """Return True only for a confirmed Kodi JSON-RPC mutation."""
    try:
        response = json.loads(xbmc.executeJSONRPC(command))
    except (TypeError, ValueError) as error:
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}][sync] JSON-RPC mutation returned invalid JSON: [{error}]',
            xbmc.LOGWARNING,
        )
        return False
    if (not isinstance(response, dict)
            or response.get('error') is not None
            or response.get('result') != 'OK'):
        error = response.get('error') if isinstance(response, dict) else response
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}][sync] JSON-RPC mutation was not confirmed: [{error}]',
            xbmc.LOGWARNING,
        )
        return False
    return True


### DBX sync...
def _ws_key(value: str) -> str:
    """One spelling of a watched-record key on every box.

    The key is the library-relative path of the item, and each box builds
    it with the separator of its platform (backslash on Windows, slash on
    Android).  Without one spelling the same episode is two records: the
    merge never joins them and every sync grows the file.
    """
    return (value or '').replace(BACKSLASH, FORWARDSLASH).lstrip(FORWARDSLASH)


def _ws_id(value: str | None, is_movie: bool) -> str:
    """Canonical identity of a watched record - used only when comparing.

    _ws_key is the spelling written into the shared document (the tests pin
    it, so it cannot be normalized at write time).  This is what two boxes
    compare, and it covers what _ws_key cannot:

      - empty segments: a path from the Kodi DB ends with a separator, so the
        naive last-two-segments rule gave '/ep.strm' and found nothing;
      - case: Windows is case-insensitive but case-preserving, Linux and
        Android are case-sensitive, and the shared file keeps the spelling of
        whichever box wrote first;
      - the Unicode form: 148 of 1817 keys in a real file already differ
        between NFC and NFD, because APFS/HFS+ normalizes names while
        ext4/f2fs/NTFS store the bytes as they were given;
      - depth: a movie key is one segment, an episode key is two, and the two
        sources build them at different depth.
    """
    parts = [p for p in (value or Empty).replace(BACKSLASH, FORWARDSLASH).split(FORWARDSLASH) if p]
    if not parts:
        return Empty
    take = 1 if is_movie else 2
    tail = FORWARDSLASH.join(parts[-take:]) if len(parts) >= take else parts[-1]
    return unicodedata.normalize('NFC', tail).lower()


def _resume_round(value) -> float:
    """A resume number at the precision the document and the library share.

    None, empty and unreadable values become 0.0: a record without a resume is
    a record with a zero resume, and the comparison must not see two spellings
    of "no resume".
    """
    try:
        return round(float(value), RESUME_PRECISION)
    except (TypeError, ValueError):
        return 0.0


def _resume_text(value) -> str:
    """The number as the library command spells it - at RESUME_PRECISION.

    The type the record carries is kept: a record holding the int 0 is sent as
    `0` and a record holding 42.0 as `42.0`, which is the shape every caller
    already sends.  Only the digits change, and only for a value with more
    precision than the library keeps.
    """
    rounded = _resume_round(value)
    if isinstance(value, int) and not isinstance(value, bool):
        return str(int(rounded))
    return str(rounded)


def _states_equal(a: tuple, b: tuple) -> bool:
    """Two watch states are the same if the counts match and the resumes are
    within a second of each other.

    The library does not answer a resume in milliseconds.  Its JSON-RPC schema
    declares `resume.position` and `resume.total` as integers, so a box that
    reads its own library back gets whole seconds while the document holds the
    player's fraction.  Compared exactly they never meet and the row is
    rewritten on every run, while every whole-second resume settles.  A resume
    point cannot be known better than a second through that API, so a
    difference below a second is the same point, and one second or more is a
    real move.
    """
    return (a[0] == b[0]
            and abs(a[1] - b[1]) < RESUME_TOLERANCE
            and abs(a[2] - b[2]) < RESUME_TOLERANCE)


def _resumes_equal(a: tuple, b: tuple) -> bool:
    """The resume half of `_states_equal`, for the write decision."""
    return (abs(a[0] - b[0]) < RESUME_TOLERANCE
            and abs(a[1] - b[1]) < RESUME_TOLERANCE)


def _is_no_resume(position, total) -> bool:
    """A resume point Kodi itself would not keep.

    Kodi's own thresholds (advancedsettings.xml, <video>):

      - `ignoresecondsatstart` (180 s): the first three minutes are ignored, so
        a resume under that is not created;
      - `ignorepercentatend` (8%): the last 8% is ignored - the item is already
        marked watched at `playcountminimumpercent` (90%), so stopping there
        leaves no resume point.

    Anything outside those bounds is not a place a player can continue from, and
    the sync neither carries it nor writes it.  A watched episode carrying 97%
    of its runtime next to a count of 1 makes Kodi draw the progress bar, so it
    looks "not finished" on every box that receives it.

    A resume in the middle of the item is a re-watch in progress and is kept.
    """
    try:
        position = float(position or 0.0)
        total = float(total or 0.0)
    except (TypeError, ValueError):
        return True
    if position < RESUME_MIN_SECONDS:
        return True
    if total > 0 and position >= total * RESUME_END_SHARE:
        return True
    return False


def _reached_watched(position, total) -> bool:
    """True when playback got far enough that Kodi marks the item watched.

    `playcountminimumpercent` defaults to 90: "The video is already marked as
    watched at 90%".  A record whose resume sits that far in is a watched item
    whose count did not arrive (the player flushes it on stop, and a box that
    stopped early never wrote it), so the sync reads the count from the position
    the same way Kodi does instead of trusting the playcount alone.
    """
    try:
        position = float(position or 0.0)
        total = float(total or 0.0)
    except (TypeError, ValueError):
        return False
    if total <= 0:
        return False
    return position >= total * WATCHED_MIN_SHARE


def _named(rec: dict) -> bool:
    """Whether a record names the row it was written about.

    `uid` says which box wrote it, `added` is the dateadded of that box's row -
    the only per-row stamp Kodi has (there is no modified column, and
    lastplayed is the time of the play, not of an unmark).  A record without
    both cannot prove that a flag change happened on the row: a rebuilt library
    and a document written before those fields existed look exactly the same.
    """
    try:
        return bool(rec.get('uid')) and float(rec.get('added') or 0.0) > 0.0
    except (TypeError, ValueError):
        return False


def _stamp_of(rec: dict) -> float:
    """The moment a record's state was seen, 0.0 when it carries none."""
    try:
        return float(rec.get('ts') or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _watch_normal(rec: dict) -> dict:
    """The record as Kodi would hold it - the one rule every caller uses.

    The count and the resume are two facts, but Kodi derives one from the other:
    reaching `playcountminimumpercent` (90%) marks the item watched, and a resume
    is only kept after `ignoresecondsatstart` (180 s) and before the last
    `ignorepercentatend` (8%).  Applying that here means the scan, the document,
    the merge and the write all speak about the same state.
    """
    watched = rec.get('watched', 0) or 0
    position = rec.get('position', 0.0)
    total = rec.get('total', 0.0)
    if _reached_watched(position, total):
        # Kodi's own mark: played far enough, so it is watched and there is no
        # place to continue from.
        return dict(rec, watched=watched if watched else 1,
                    position=0.0, total=0.0)
    if _is_no_resume(position, total):
        return dict(rec, watched=watched, position=0.0, total=0.0)
    return dict(rec, watched=watched,
                position=_resume_round(position), total=_resume_round(total))


def _watch_state(rec: dict) -> tuple:
    """Semantic state of a watched record - the rule the document must hold.

    watched is the COUNT of plays, and the resume is a separate fact.  A real
    library holds files with a bookmark and no count, and files with both - an
    item that was finished, then started again and not finished.  So a counted
    record can hold a resume, and the document has to carry it.

    Zeroing the resume here is what made the document and the library disagree on
    every run: the write put 0, the document kept the number it read, and the
    same rows were committed forever.

    The resume is compared at RESUME_PRECISION and with RESUME_TOLERANCE: two
    boxes answer the same duration with two adjacent doubles, and the library
    answers it in whole seconds while the document holds the player's fraction
    (see `_states_equal`).  This tuple is the storage/display form; the decision
    "is this the same point" is `_states_equal`.

    A resume Kodi itself would not keep is not part of the state: under
    `ignoresecondsatstart` or in the last `ignorepercentatend` of the runtime
    (see `_is_no_resume`).  Carrying that pair makes a watched episode look "not
    finished" on every other box: it comes back with a 97% resume.  A resume in
    the middle of the item is a re-watch in progress and stays: that is a place
    to continue from.

    The rule itself lives in `_watch_normal`, so the state compared here is the
    one the scan, the document and the write all use.
    """
    normal = _watch_normal(rec)
    return (normal['watched'], normal['position'], normal['total'])


_MONTH_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def _kodi_time(value) -> float:
    """Kodi's date string as epoch, 0.0 when the field is empty or unreadable.

    Kodi answers lastplayed and dateadded as 'YYYY-MM-DD HH:MM:SS' in the local
    time of the box, so the value is comparable with the stamps the addon writes
    with time.time() on the same box.

    Parsed by hand: `datetime.strptime` and `time.strptime` both import the
    `_strptime` module on every call, and a live Kodi interpreter can carry a
    poisoned entry for it (measured on the owner box, Kodi 21.3:
    `sys.modules['_strptime']` is None, so all of them raised
    `TypeError: 'NoneType' object is not callable`).  Every marker and every
    play stamp then came out 0.0, and the watch sync had nothing to compare -
    a removed tick came back and a new one did not travel.  Six fixed-width
    fields need no module for that.
    """
    if not isinstance(value, str) or len(value) < 19:
        return 0.0
    if (value[4] != '-' or value[7] != '-' or value[10] != ' '
            or value[13] != ':' or value[16] != ':'):
        return 0.0
    try:
        year = int(value[0:4])
        month = int(value[5:7])
        day = int(value[8:10])
        hour = int(value[11:13])
        minute = int(value[14:16])
        second = int(value[17:19])
    except ValueError:
        return 0.0
    # time.mktime NORMALISES out-of-range fields (month 13 becomes January of
    # the next year) instead of refusing them, and a torn string would then
    # look like a real marker.  The fields are checked before the call.
    days = _MONTH_DAYS[month - 1] if 1 <= month <= 12 else 0
    if month == 2 and year % 4 == 0 and (year % 100 != 0 or year % 400 == 0):
        days = 29
    if not (1970 <= year <= 9999 and days and 1 <= day <= days
            and hour <= 23 and minute <= 59 and second <= 59):
        return 0.0
    try:
        # time.mktime reads a 9-tuple as local time (the same interpretation
        # strptime's timetuple got), dst = -1 lets the host decide.
        return time.mktime((year, month, day, hour, minute, second, 0, 0, -1))
    except (OverflowError, OSError):
        # Unreadable is the documented outcome here, and it has to stay an
        # outcome rather than an exception: a host that left the parser
        # non-callable raised a bare TypeError and aborted the action.
        return 0.0


def _row_added(details: dict) -> float:
    """The dateadded of the row as this box sees it.

    This is the marker that identifies one row between runs: a rebuild creates
    the row again with a new dateadded, while a change on the same row leaves it.
    """
    return _kodi_time(details.get('dateadded'))


def _play_stamp(details: dict) -> float:
    """The stamp a library row can give: a real play, not the time it was added.

    Kodi puts lastplayed on a row at add time as well as at play time - on a live
    box 148 of the 225 unwatched rows with a lastplayed have it equal to dateadded.
    A stamp that is only the add time is not evidence of an action, so the scan
    defers with 0.0 for those rows, the way it always did.
    """
    added = _row_added(details)
    played = _kodi_time(details.get('lastplayed'))
    return played if played > added else 0.0


# The same word class comps uses for names: the folder of the addon and the
# name the provider shows spell one thing differently ("9-1-1.lone.star" /
# "9-1-1: lone star"), so the show is compared word by word.
_RX_SEM_SHOW = re.compile(r'[^0-9a-zA-ZА-Яа-я]+')
_RX_SEM_EPS = re.compile(PATTERN.season_and_eps)
_RX_SEM_EPS_X = re.compile(PATTERN.season_and_eps_x)
_RX_URL_SHAPE = re.compile(r'://|[?]')
_RX_DIGITS = re.compile(r'\d+')


def _ws_show(name: str) -> str:
    return Dot.join(w for w in _RX_SEM_SHOW.split((name or Empty).lower()) if w)


def _ws_dir(name: str) -> str:
    """The show of a record - the directory the file belongs to.

    The progress bar steps once per show, so the grouping key has to be the
    directory. The semantic identity cannot be the key here: it carries the
    season and the episode, so it would give a key for every record and the bar
    would step per record again.
    """
    parts = [p for p in (name or Empty).replace('\\', '/').split('/') if p]
    if len(parts) < 2:
        return parts[0] if parts else Empty
    return unicodedata.normalize('NFC', parts[-2]).lower()


def _sem_num(value: Any) -> str:
    """The number as a number.

    JSON-RPC answers 1 for the season, the file name carries it as "01", so
    the two sides of the same identity have to be read the same way.
    """
    text = str(value)
    return str(int(text)) if text.isdigit() else text


def _ws_semantic(show: str, season: Any, episode: Any) -> str:
    """(show, season, episode) - the identity that survives the settings.

    The file name is a product of the settings of the box that wrote it
    (detvidext, the numbered-episode mode), so "s01e01" and "s01.e01" are one
    episode on two boxes and the path identity cannot join them.  The season
    and the episode number can.  This is the fallback tier: it is built only
    for the rows the path identity cannot find.
    """
    show = _ws_show(show)
    if not show:
        return Empty
    return '%s%s%s%s%s' % (show, FORWARDSLASH, _sem_num(season), FORWARDSLASH, _sem_num(episode))


def _ws_semantic_name(file: str, is_movie: bool) -> str:
    """The semantic identity of a record, when its name carries one.

    The show is the segment before the file name, not the first one: a record
    written by put_changes_record carries the prefix of the library
    ("LIB/TV Shows/the.rookie/the.rookie.s01e01.strm"), and the folder of the
    library is a setting that differs from box to box.
    """
    if is_movie:
        return Empty
    parts = [p for p in (file or Empty).replace(BACKSLASH, FORWARDSLASH).split(FORWARDSLASH) if p]
    if len(parts) < 2:
        return Empty
    match = _RX_SEM_EPS.search(parts[-1])
    if match:
        digits = _RX_DIGITS.findall(match.group(1))
        if len(digits) < 2:
            return Empty
        return _ws_semantic(parts[-2], digits[0], digits[1])
    match = _RX_SEM_EPS_X.search(parts[-1])
    if not match:
        return Empty
    return _ws_semantic(parts[-2], match.group(1), match.group(2))


### Content hashes of the local library, kept between the runs ...
_DIGEST_CACHE_VERSION = 1
# A file whose mtime is not older than this many seconds before the cache was
# written is hashed again: a change made while the cache was being built would
# otherwise keep the hash of the old content.
_DIGEST_RACY_SEC = 2.0
# The same limit the scan applies to hashing: a bigger file relies on
# mtime+size instead of its content.
_DIGEST_MAX_SIZE = 1048576


class _DigestCache:
    """Portable content hashes of the library files of the previous runs.

    The local scan is the biggest phase of a sync: it reads every file of the
    library twice (the raw bytes and the portable form).  A weak box spends
    minutes of every ten-minute run on it and holds the cloud lock for the
    whole time - 130-145 s a run for 1754 files.  The hash
    of a file is the same while its size and its mtime are, so the previous
    hash is reused: a file whose metadata changed is read again and its entry
    is refreshed, a file that is gone is dropped when the cache is written.

    The trade-off is the one the scan already makes for files over 1 MB: a
    change that keeps both the size and the mtime (a restore preserving the
    mtime) is not seen until the file is written again.  The racy window keeps
    the dangerous case out of the file: a file written around the moment the
    cache was built is hashed again, so a change that lands in the same second
    as the build cannot keep the old hash.

    The cache is per box and never leaves it: it is not library state and it
    must not travel with the boots, so it lives in the profile.
    """

    def __init__(self, path: str, root: str) -> None:
        self.path = path
        self.root = root
        self.files: dict = {}
        self.used: dict = {}
        self.built = 0.0
        self.dirty = False
        self._load()

    def _load(self) -> None:
        try:
            text = DOS.file2(self.path, f_type=FRead)
        except Exception:
            return
        if not isinstance(text, str) or not text:
            return
        try:
            data = json.loads(text)
        except (TypeError, ValueError):
            return
        if (not isinstance(data, dict)
                or data.get('v') != _DIGEST_CACHE_VERSION
                or data.get('root') != self.root):
            # another library root (the portable form is built from it) or an
            # older layout: start over instead of trusting the hashes
            return
        files = data.get('files')
        if not isinstance(files, dict):
            return
        self.files = files
        try:
            self.built = float(data.get('built') or 0.0)
        except (TypeError, ValueError):
            self.built = 0.0

    def get(self, key: str, mtime: float, size: int) -> str | None:
        """The stored hash of the file, None when it has to be read again."""
        entry = self.files.get(key)
        if not isinstance(entry, list) or len(entry) != 3:
            return None
        try:
            c_mtime, c_size = float(entry[0]), int(entry[1])
        except (TypeError, ValueError):
            return None
        digest = entry[2]
        if c_mtime != mtime or c_size != size:
            return None
        if not self.built or mtime >= self.built - _DIGEST_RACY_SEC:
            return None
        if not isinstance(digest, str) or not digest:
            return None
        self.used[key] = entry
        return digest

    def put(self, key: str, mtime: float, size: int, digest: str) -> None:
        entry = [mtime, size, digest]
        self.used[key] = entry
        if self.files.get(key) != entry:
            self.dirty = True

    def save(self) -> None:
        """Write the entries this run used; the rest of the library is gone."""
        if not self.used:
            return  # nothing was scanned: never publish an empty library
        if len(self.used) != len(self.files):
            self.dirty = True  # files came or went
        if not self.dirty:
            return
        document = {
            'v': _DIGEST_CACHE_VERSION,
            'root': self.root,
            'built': time.time(),
            'files': self.used,
        }
        try:
            text = json.dumps(document, ensure_ascii=False, sort_keys=True)
        except (TypeError, ValueError):
            return
        if DOS.file2(self.path, text, f_type=FWrite, f_rew=True) == -1:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync] digest cache write failed: '
                f'[{self.path}]', xbmc.LOGWARNING,
            )


class DbxSync():
    # Batch state for the byte-comparison phase.  Class attributes so a
    # partially constructed instance still behaves.
    _cmp_collect: list | None = None
    _cmp_verdict: dict | None = None


    def __init__(self, background: bool = False) -> None:
        self.background = bool(background)
        limit_time = addon.SYLIMITTIME
        limit_count = addon.SYLIMITCOUNT
        # the names of the folders of the library - a setting, and they
        # differ from box to box.  The index carries portable names, the
        # local paths carry these.
        self.mov_folder = addon.mov_folder
        self.tvs_folder = addon.tvs_folder
        # Transport selector: Google Drive (default) or Dropbox. Each keeps
        # its own token file and auth dialog; the shared sync logic below is
        # transport-agnostic via the DropboxConnect-compatible interface.
        if addon.SYNC_PROVIDER == SYNC_PROVIDER_DROPBOX:
            from .dropboxapi import DropboxConnect
            self.dbx = DropboxConnect(limit_time, limit_count, self.raise_report)
            self.is_gdrive = False
        else:
            self.dbx = GDriveConnect(limit_time, limit_count, self.raise_report)
            self.is_gdrive = True

        self.last_removed: list = []
        self.last_added: list = []

        self.vdb_lock_file = TAG_PAR_DROPBOX_LF
        self.vdb_lock_code = TAG_PAR_DROPBOX_LCODE

        self.vdb_sync_file = TAG_PAR_DROPBOX_SYNC_FILE
        self.vdb_sync_tmp_file = TAG_PAR_DROPBOX_SYNC_T_FILE

        self.vdb_lil_dir = TAG_PAR_LIB_FOLDER
        self.vdb_sync_dbx_dir = self.vdb_lil_dir
        self.vdb_sync_dbx_tmp_dir = TAG_PAR_DROPBOX_SYNC_T_DIR

        # The state of THIS box is not part of the library: `libpath` is a
        # setting, and a copied library would carry this box's merge baseline
        # to another box, whose merge reads it as its own memory and sends the
        # deletions the baseline names to the cloud.
        self.vdb_sync_loacal_pr_dir = addon.profile
        self.vdb_sync_loacal_dir = DOS.join(LIB.libpath, self.vdb_lil_dir)
        self.vdb_sync_local_tmp_dir = DOS.join(self.vdb_sync_loacal_pr_dir, TAG_PAR_DROPBOX_SYNC_T_DIR)

        self.vdb_sync_dbx_file = self.dbx.join(self.vdb_sync_dbx_dir, self.vdb_sync_file)
        self.vdb_sync_local_file = DOS.join(self.vdb_sync_loacal_dir, self.vdb_sync_file)

        self.vdb_sync_local_tmp_file = DOS.join(self.vdb_sync_loacal_pr_dir, self.vdb_sync_tmp_file)
        # Google Drive has no conditional-create primitive.  This local
        # guard provides real cross-process exclusion on one box; the remote
        # token remains an advisory cross-host fence.
        self._local_lock_path = self.vdb_sync_local_tmp_file + '.guard'
        self._local_lock_token = None

        self.vdb_template = TAG_PAR_DROPBOX_TMPL

        self.lib_img_file = TAG_PAR_DROPBOX_LI_FILE
        self.lib_img_tmp_file = TAG_PAR_DROPBOX_LI_T_FILE
        self.lib_img_sync_file = TAG_PAR_DROPBOX_LI_S_FILE

        self.separator_itm = TAG_PAR_DROPBOX_LISEPTM
        self.separator_rec = TAG_PAR_DROPBOX_LISEPREC

        self.vbd_lib_img_file_local = DOS.join(self.vdb_sync_loacal_dir, self.lib_img_file)
        self.vbd_lib_img_tmp_file_local = DOS.join(self.vdb_sync_loacal_dir, self.lib_img_tmp_file)
        self.vbd_lib_img_file_dbx = self.dbx.join(self.vdb_sync_dbx_dir, self.lib_img_file)
        self.vbd_lib_img_sync_file = DOS.join(self.vdb_sync_loacal_dir, self.lib_img_sync_file)

        self.vdb_corruption_file = TAG_PAR_DROPBOX_CORR_FILE
        self.adn_uid_file = TAG_PAR_DROPBOX_UID_FILE
        self.vdb_corr_file_local = DOS.join(self.vdb_sync_loacal_pr_dir, self.vdb_corruption_file)
        self.vdb_corr_file_dbx = self.vdb_corruption_file
        # Before the uid is read: a box that kept its state inside the library
        # still has its id there, and a missing id would be regenerated -
        # the box would change identity in the middle of its life.
        self._migrate_state()
        self.addon_uid = self.get_addon_uid()

        ## WatchSync ...

        # The watch path needs only the state, so the commands ask only for
        # it.  Requesting cast/art/writer/director multiplies the response of
        # one show (the Kodi JSON-RPC docs say the same fields increase
        # response times), and the response is what costs memory on a weak
        # device: 386 B per episode with the old list against 211 B lean at
        # 100K episodes is 37 MB against 20 MB.
        # lastplayed and dateadded are the two fields the scan needs to tell a
        # row it really played from a row Kodi only stamped at add time; they
        # add about 40 B per episode (20 MB against 25 MB at 100K episodes),
        # which is what the play stamp costs on a weak box.
        self.cmd_mov = (
            '{"jsonrpc": "2.0", "method": "VideoLibrary.GetMovies",'
            ' "params": { "properties": ["file", "playcount", "resume",'
            ' "lastplayed", "dateadded"] },'
            ' "id": 1}'
        )
        self.cmd_tvs_tvs = (
            '{"jsonrpc": "2.0",'
            ' "method": "VideoLibrary.GetTVShows",'
            ' "params": { "properties": ["file", "genre", "year",'
            ' "studio", "mpaa"] },  "id": 1}'
        )
        # The whole episode listing in pages, without a tvshowid: one call per
        # show would be 79 requests per run (77 shows), and a weak box spends
        # 10-12 s of every ten-minute run on them.  The page bounds what a
        # 100k-episode library holds in memory at once.
        self.cmd_tvs_eps_page = (
            '{"jsonrpc": "2.0",'
            ' "method": "VideoLibrary.GetEpisodes",'
            ' "params": { "properties": ["season", "episode", "showtitle",'
            ' "file", "playcount", "resume", "lastplayed", "dateadded"],'
            ' "limits": {"start": %d, "end": %d} },  "id": 1}'
        )

        # The same two fields on the fallback detail call: the scan reads the
        # state from the listing when it is there, and the same record is built
        # from the detail response when it is not, so the stamp has to be
        # available on both paths.
        self.cmd_mov_w = (
            '{"jsonrpc": "2.0",'
            ' "method": "VideoLibrary.GetMovieDetails",'
            ' "params": { "properties": ["playcount", "resume",'
            ' "lastplayed", "dateadded"],'
            ' "movieid":%s }, "id": 1}'
        )
        self.cmd_tvs_w = (
            '{"jsonrpc": "2.0",'
            ' "method": "VideoLibrary.GetEpisodeDetails",'
            ' "params": { "properties": ["playcount", "resume",'
            ' "lastplayed", "dateadded"],'
            ' "episodeid": %s }, "id": 1}'
        )

        self.cmd_set_mov = (
            '{"jsonrpc": "2.0",'
            ' "method": "VideoLibrary.SetMovieDetails",'
            ' "params": {"movieid":%s,'
            ' "resume": {"position":%s, "total":%s} }, "id": 1}'
        )
        self.cmd_set_tvs = (
            '{"jsonrpc": "2.0",'
            ' "method": "VideoLibrary.SetEpisodeDetails",'
            ' "params": {"episodeid":%s,'
            ' "resume": {"position":%s, "total":%s} }, "id": 1}'
        )

        self.cmd_set_movw = (
            '{"jsonrpc": "2.0",'
            ' "method": "VideoLibrary.SetMovieDetails",'
            ' "params": {"movieid":%s,'
            ' "playcount": %s }, "id": 1}'
        )
        self.cmd_set_tvsw = (
            '{"jsonrpc": "2.0",'
            ' "method": "VideoLibrary.SetEpisodeDetails",'
            ' "params": {"episodeid":%s,'
            ' "playcount": %s }, "id": 1}'
        )


        self.inff_name = TAG_PAR_WS_FILE
        self.inff_name_tmp = TAG_PAR_WS_TMP_FILE

        self.inf_f_path = DOS.join(self.vdb_sync_loacal_dir, self.inff_name)
        self.inf_f_path_tmp = DOS.join(self.vdb_sync_loacal_pr_dir, self.inff_name_tmp)
        # this box's own memory of the watched state (machine-local, see the
        # constant): the only proof that a flag changed HERE since the last run
        self.inf_base_path = DOS.join(self.vdb_sync_loacal_dir, TAG_PAR_WATCH_BASE_FILE)
        self._watch_base_cache = None
        self._watch_lock_path = self.inf_f_path + '.guard'
        self._watch_lock_token = None
        # The watched statuses live at the root of the cloud, NOT in the
        # legacy area: the finalize deletes that area, and the statuses
        # have to survive it.  The local path stays where it is - every
        # box keeps its own statuses.
        self.inf_dbx = '/' + self.inff_name

        self.separator_ws1 = TAG_PAR_TVSPACK_LSEP
        self.separator_ws2 = TAG_PAR_TVSPACK_SSEP
        self.separator_ws3 = TAG_PAR_TVSPACK_PSEP

        ### Progress ...
        self.progress: CProgress | None = None
        self.prog_st_time: float = 0
        self.prog_st_go: float = 0
        self.prog_step: float = 0
        self.prog_visible = False
        self.progress_show_always = False
        self.prog_st_scale = 1000
        self._scale_floor: float = 0
        self.prog_hide_sec = 10
        self._last_msg = Empty
        self._last_logged_msg = Empty

        self.prog_msgs = tl(TAG_DLG_DBXPRGSMSGS).split(TAG_PAR_DROPBOX_MSGSEP)
        self.dbx.prog_msgs = [
            self.prog_msgs[13], self.prog_msgs[14],
            self.prog_msgs[15], self.prog_msgs[16],
            self.prog_msgs[17], self.prog_msgs[18],
        ]
    def _set_progress(self) -> None:
        # The sync NEVER gets the modal bar: a network run takes the box
        # away from the user for minutes, and he has nothing to cancel
        # there - the bar of a sync is drawn on the home screen.
        # The bar the user starts himself is live (no redraw throttle):
        # with the throttle a short connect/check run looked like it
        # stayed at 0% and then jumped to 100%.
        self.progress = CProgress(
            self.prog_st_scale, bg=True, live=self.progress_show_always)
        self.prog_st_time = time.time()
        self.prog_visible = False
        self.dbx.progstepfnc = self._progress_step

    def _del_progress(self) -> None:
        if self.progress is not None: del self.progress
        self.progress = None
        self.prog_st_time = 0
        self.prog_st_go = 0
        self.prog_step = 0
        self.prog_visible = False
        self._last_msg = Empty
        self._last_logged_msg = Empty
        self.progress_show_always = False
        self.dbx.progstepfnc = None

    def _calc_progress_steps(self, stepscount: int, reserve: int = 50) -> None:
        stepscount = max(int(stepscount), 0)
        avail = self.prog_st_scale - self.prog_st_go - reserve - getattr(self, '_scale_floor', 0)
        if avail < 0:
            avail = 0
        if stepscount == 0:
            # A phase with no items is one nominal step, not the whole rest of
            # the scale.  Dividing avail by (0 + 1) hands it everything -
            # including the reserve owed to the phases after it - so the later
            # phases get a negative step and the bar stays at 0% for the rest
            # of the run.
            self.prog_step = min(float(avail), float(reserve) or 1.0)
        else:
            self.prog_step = float(avail) / float(stepscount + 1)
        self._progress_step()

    def _progress_step(self, msg: str = Empty, blank: bool = False,
                       count: int = 1) -> None:
        if self.progress is None: return
        if msg: self._last_msg = msg
        # every step of the run leaves a trace in the log: a sync that
        # takes a minute gives no sign of life otherwise, and the
        # progress window only shows the step it is on.  The share of
        # the bar tells where the run stands.
        if msg != getattr(self, '_last_logged_msg', Empty):
            self._last_logged_msg = msg
            share = int(self.prog_st_go * 100 / self.prog_st_scale) \
                if self.prog_st_scale else 0
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync] {share}% {msg}', xbmc.LOGINFO,
            )
        if not self.prog_visible:
            nowtime = time.time()
            if nowtime - self.prog_st_time > self.prog_hide_sec or self.progress_show_always:
                self.prog_visible = True
                self.progress.show(self.prog_msgs[0])
                if not self.progress_show_always: self.progress.step(self._last_msg, self.prog_st_go)  # else : return
        step = (self.prog_step * count) if not blank else 0
        # never spend past the scale and never walk the bar backwards: Kodi
        # clamps both, so an overshoot silently pinned the display at 0%
        room = self.prog_st_scale - self.prog_st_go
        if step > room: step = room
        elif step < 0.0: step = 0.0
        self.progress.step(msg, step)
        self.prog_st_go += step

    def _nosync_progress_steps(self) -> None:
        self._calc_progress_steps(0)
        self._calc_progress_steps(2, 0)

    # the stages of the format-4 merge and the message of each one
    _format4_stage_index = {
        'scan_local': 4, 'scan_cloud': 5, 'decide': 6,
        'download': 14, 'upload': 15, 'delete': 16, 'commit': 23,
    }

    # What a stage keeps of the scale for the stages that come after it.  The
    # commit is the last one, so it keeps nothing: the bar reaches 100% only
    # when the index is written, not when the last file is transferred.
    #
    # The order the stages run in - a stage's share is its own weight against
    # the weights of the stages after it.  A stage with items is worth its
    # items; a stage whose count is not known when it is announced is worth the
    # floor, so the bar still moves through it.
    _format4_stage_order = ('scan_local', 'scan_cloud', 'decide',
                            'download', 'upload', 'delete', 'commit')

    # The weight a stage keeps for itself when its item count is unknown at the
    # moment it is announced (the two scans and the decision are announced
    # before their work). Without a floor such a stage got nothing and the bar
    # stood still for the whole phase.
    _format4_stage_floor = 20

    def _format4_stage(self, stage: str, count: int = 0) -> None:
        """Tell the progress which stage of the format-4 merge is running.

        The merge is driven by the index and does no per-file work, so
        without this the bar keeps the message of the step before it and
        looks stuck for the whole run.  The number of items of the stage
        gives the bar a part of the scale to walk through - without it
        the bar stands at 0% and the stage message is all there is.

        The share is proportional to the items of the stage against the items
        of the stages that come after it, and a stage whose count is not known
        at its announcement still keeps its floor.  Handing a stage everything
        the bar had left is what pins it: a local scan taking 950 of 1000 leaves
        every stage after it a share of zero, and the bar stands at 95% from the
        scan to the commit.

        The local scan is the biggest phase of the run (it hashes every file of
        the library - 54 s for 2094 rows on a weak box, 6 s for 1608 files on a
        desktop), so its count is estimated from the
        index this box committed last and the bar walks that share while the
        scan runs, file by file.
        """
        index = self._format4_stage_index.get(stage)
        if index is None: return
        if getattr(self, 'prog_st_scale', 0):
            if stage == 'commit':
                # The commit is the last thing the run does and its one item is
                # the work itself, so the announcement only shows the message:
                # the bar reaches 100% when the index is written, not when the
                # stage is announced.
                self.prog_step = float(self.prog_st_scale - self.prog_st_go)
                self._progress_step(self.prog_msgs[index], blank=True)
                return
            weight = float(count) + float(self._format4_stage_floor)
            later = sum(float(self._format4_stage_floor) for _ in
                        self._format4_stage_order[
                            self._format4_stage_order.index(stage) + 1:])
            avail = float(self.prog_st_scale - self.prog_st_go
                          - getattr(self, '_scale_floor', 0))
            if avail < 0:
                avail = 0.0
            share = avail * weight / (weight + later)
            # One weight unit is one item; the floor of the stage is the phase
            # itself, so the announcement walks that part and the items walk
            # theirs.  A stage that only announced itself and then stood still
            # consumed one item's share out of the floor it had been given.
            self.prog_step = share / weight
            self._progress_step(self.prog_msgs[index],
                                count=self._format4_stage_floor)
            return
        self._progress_step(self.prog_msgs[index])

    def _format4_step(self, item=None, count: int = 1) -> None:
        """One item of the running stage is done.

        The merge calls this with nothing; the scan hands the hook the file it
        saw, so the hook has to take the name and still step by one.  Handing
        the hook straight to the scan makes the name the count, and the bar
        multiplies a float by a string.
        """
        self._progress_step(count=count)

    def _connect(self) -> bool:
        self._progress_step(self.prog_msgs[1])
        connected = self.dbx.Connect()
        if not connected:
            # The run ends here with -1 and the caller only shows a toast.
            # Without this line a sync that died at connect has no outcome in
            # the log: the provider exception names the cause, but nothing says
            # the run was aborted, so the run looks like it vanished.
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync] connect failed, run aborted',
                xbmc.LOGWARNING,
            )
        return connected

    def _cleanup_transport(self) -> None:
        try:
            self.dbx.Disconnect()
        except Exception as err:
            xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][sync] disconnect cleanup err: [{err}]', xbmc.LOGWARNING)
        finally:
            self._del_progress()

    def _disconnect(self, stay_locked: bool = False) -> None:
        self._progress_step(self.prog_msgs[2])
        try:
            if not stay_locked:
                try:
                    self._sync_lock(False)
                except Exception as err:
                    xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][sync] lock release err: [{err}]', xbmc.LOGWARNING)
        finally:
            self._cleanup_transport()

    def authorize(self) -> bool:
        # Each transport's authorize_* has its own inbox_wnd contract:
        # Google device flow (0, url, user_code) -> truthy starts polling;
        # Dropbox PKCE (0, url) -> returns the code. Dispatch the matching
        # dialog here so callers stay provider-agnostic.
        dialog = GUI.dlg_gdrive if self.is_gdrive else GUI.dlg_dropbox
        return self.dbx.authorize_dropbox(dialog)

    def disable(self) -> None:
        self.dbx.disable_a_token()

    def _force_unlock(self) -> None:
        """Manual recovery path; automatic cleanup must stay owner-fenced."""
        if self.dbx.delete(self.vdb_lock_file) is False:
            raise OSError('manual lock removal failed')
        self._lock_token = None

    def un_lock(self, reset_corr: bool = False) -> bool:
        try:
            connected = self._connect()
        except Exception:
            self._cleanup_transport()
            raise
        if not connected:
            self._cleanup_transport()
            return False
        try:
            if reset_corr: self._set_corruption_mode(False)
            self._force_unlock()
        finally:
            self._disconnect(stay_locked=True)
        return True

    def just_lock(self) -> int:
        # early-return on a failed connect - the old fallthrough
        # hit self.dbx.exists() with client=='' -> AttributeError instead
        # of the intended clean -1
        try:
            connected = self._connect()
        except Exception:
            self._cleanup_transport()
            raise
        if not connected:
            self._cleanup_transport()
            return -1
        result = 0
        try:
            if not self._sync_lock(): result = -2
        finally:
            self._disconnect(stay_locked=True)
        return result

    @staticmethod
    def _keep_sync_request() -> None:
        """A run that sent nothing leaves the waiting change waiting.

        `syncreq` is written by a library change.  The refusal below does not
        touch `syncdone`, so the request stays pending, but without a new
        timestamp the action would be due on every ten-second tick: the marker
        is moved forward, and the next attempt comes one quiet window later.
        A timer run with no pending change writes nothing - there is no marker
        to move, and the ten-minute cadence is the right rate for it.
        """
        try:
            raw = DOS.file(TAG_PAR_SYNCREQ_FILE, addon.profile, f_type=FRead)
            if not isinstance(raw, str) or not raw.strip():
                return
            DOS.file(TAG_PAR_SYNCREQ_FILE, addon.profile, str(time.time()),
                     f_type=FWrite, f_rew=True)
        except Exception:
            pass

    @staticmethod
    def _mark_sync_done() -> None:
        """Record that a sync run reached its end.

        `syncreq` is written by a library change and answered by this action.
        The action is stamped as run even when the run was REFUSED (no
        connection, the cloud lock held by another box), so the request cannot
        be compared with that stamp: a refused run would swallow a change that
        was never sent.  This stamp is written only when the run did its work,
        and the request stays pending until then.
        """
        try:
            DOS.file(TAG_PAR_SYNCDONE_FILE, addon.profile, str(time.time()),
                     f_type=FWrite, f_rew=True)
        except Exception:
            pass

    def _cloud_is_empty(self) -> bool:
        """Nothing in the cloud that a wholesale upload would delete.

        A probe that fails is not an answer: 'unknown' must not be read as 'the
        cloud is empty', or a network hiccup would authorize deleting the other
        box's library.  The legacy live tree counts too - a box that never ran
        format 4 still has its files there.
        """
        try:
            for name in (TAG_PAR_FORMAT4_FILE, TAG_PAR_INDEX4_FILE,
                         self.vdb_sync_dbx_dir):
                if self.dbx.exists(name):
                    return False
        except Exception as error:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync] the cloud cannot be probed '
                f'({error}) - a wholesale upload is refused', xbmc.LOGWARNING)
            return False
        return True

    def _local_has_content(self, path: str | None = None) -> bool:
        """This box has files in the synced tree, so the cloud is not the only side."""
        root = self.vdb_sync_loacal_dir if path is None else path
        try:
            dirs, files = DOS.listdir(root)
        except Exception:
            # A tree that cannot be read is not proof of an empty one.
            return True
        if files:
            return True
        for name in dirs:
            if self._local_has_content(DOS.join(root, name)):
                return True
        return False

    @_serialized
    def sync(self, upload: bool = False, download: bool = False,
            confirmed: bool = False) -> int:
        """The sync run.

        The direction is decided by what each side actually holds, not by a tap:
        a wholesale transfer deletes the other side, and a menu item that means
        "send my changes" deletes the other box's whole library when the cloud
        is not empty.  A wholesale transfer therefore runs only when the other
        side has nothing to lose, or when the user confirmed a recovery of a
        corrupted cloud.  Everything else is the per-directory merge.
        """
        self._set_progress()
        connected = False
        lock_acquired = False
        try:
            connected = self._connect()
            if not connected:
                # nothing was sent: a waiting change keeps waiting, and the
                # next attempt comes one quiet window later
                self._keep_sync_request()
                return -1
            try:
                if not self._sync_lock():
                    self._keep_sync_request()
                    return -2
                lock_acquired = True
                self._recover_local_tree()
                self._recover_remote_tree()

                if upload and (confirmed or self._cloud_is_empty()):
                    self.vdb_upload_full()
                    self._mark_sync_done()
                    return STYPE_UPLOAD_FULL

                if download and (confirmed or not self._local_has_content()):
                    self.vdb_download_full()
                    self._mark_sync_done()
                    return STYPE_DOWNLOAD_FULL

                if upload or download:
                    xbmc.log(
                        f'[{TAG_PAR_SCRIPT_ID}][sync] a wholesale '
                        f'{"upload" if upload else "download"} was refused: the '
                        f'other side has content, the merge runs instead',
                        xbmc.LOGWARNING,
                    )

                # A missing sync marker is a normal bootstrap case.  The
                # reconcile scan decides whether the local tree is empty
                # without a destructive full-download shortcut.
                sync_mode = self._reconcile_files()
                if sync_mode == STYPE_NO_SYNC:
                    self._nosync_progress_steps()
                self._mark_sync_done()
                return sync_mode
            finally:
                # the lock MUST release even on exception; _disconnect
                # independently guarantees transport/progress cleanup.
                self._disconnect(stay_locked=not lock_acquired)
        finally:
            if not connected:
                self._cleanup_transport()

    def _recover_remote_tree(self) -> None:
        backup = self.vdb_sync_dbx_dir + '.restore-old'
        if not self.dbx.exists(backup):
            return
        # A backup means the previous transaction did not reach its final
        # cleanup.  Restore it even when a partial live tree is visible;
        # losing the old tree is worse than replaying a successful sync.
        if self.dbx.exists(self.vdb_sync_dbx_dir):
            if self.dbx.delete(self.vdb_sync_dbx_dir) is False:
                raise OSError('remote live tree cleanup failed')
        try:
            self.dbx.rename(backup, self.vdb_sync_dbx_dir)
        except Exception as error:
            raise OSError('remote tree recovery failed: [%s]' % error) from error
        if not self.dbx.exists(self.vdb_sync_dbx_dir):
            raise OSError('remote tree recovery produced no live tree')

    def _recover_local_tree(self) -> None:
        backup = self.vdb_sync_loacal_dir + '.restore-old'
        if not DOS.exists(backup):
            return
        if DOS.exists(self.vdb_sync_loacal_dir) and not DOS.remove(self.vdb_sync_loacal_dir):
            raise OSError('local live tree cleanup failed')
        if not DOS.rename(backup, self.vdb_sync_loacal_dir):
            raise OSError('local backup recovery failed')
        if not DOS.exists(self.vdb_sync_loacal_dir):
            raise OSError('local backup recovery produced no live tree')

    def _copy_unmanaged_tree(self, src: str, dst: str) -> bool:
        if not DOS.exists(src):
            return True
        if not DOS.mkdirs(dst):
            return False
        try:
            dirs, files = DOS.listdir(src)
        except Exception:
            return False
        for name in files:
            if self._chk_tmpl(src, name):
                continue
            if not DOS.copyf(DOS.join(src, name), DOS.join(dst, name)):
                return False
        for name in dirs:
            if not self._copy_unmanaged_tree(DOS.join(src, name), DOS.join(dst, name)):
                return False
        return True

    def vdb_upload_full(self) -> None:
        self._progress_step(self.prog_msgs[4])
        ## Calc progress steps ...
        self._calc_progress_steps(len(self.lib_scan()) + 2)
        self._recover_remote_tree()
        ## Delete DBX tmp directory (if exists) ...
        if self.dbx.delete(self.vdb_sync_dbx_tmp_dir) is False:
            raise OSError('remote staging cleanup failed')
        ## Send local directory to DBX as tmp directory  ...
        self.dbx.send_dir(self.vdb_sync_loacal_dir, self.vdb_sync_dbx_tmp_dir, template=self.vdb_template)
        backup = self.vdb_sync_dbx_dir + '.restore-old'
        had_old = self.dbx.exists(self.vdb_sync_dbx_dir)
        if had_old:
            if self.dbx.exists(backup) and self.dbx.delete(backup) is False:
                raise OSError('remote backup cleanup failed')
            self.dbx.rename(self.vdb_sync_dbx_dir, backup)
            if not self.dbx.exists(backup):
                raise OSError('remote backup publication failed')
        try:
            self.dbx.rename(self.vdb_sync_dbx_tmp_dir, self.vdb_sync_dbx_dir)
            if not self.dbx.exists(self.vdb_sync_dbx_dir):
                raise OSError('remote upload verification failed')
            ## Create lib_img local file ....
            self.save_lib_img()
            ## Create libimg.sync ...
            self.create_lib_img_sync(new=False)
            ## Calc progress final steps (8) ...
            self._calc_progress_steps(8, 0)
            ## Send lib_img file to DBX ...
            self._send_lib_img_file()
            ## Create sync file ...
            self.create_sync_file()
            ## Send sync file to DBX ...
            self._send_sync_file()
        except Exception:
            if self.dbx.exists(self.vdb_sync_dbx_dir) and self.dbx.delete(self.vdb_sync_dbx_dir) is False:
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}][sync] failed to remove partial remote tree: [{self.vdb_sync_dbx_dir}]',
                    xbmc.LOGWARNING,
                )
            if had_old and self.dbx.exists(backup):
                try:
                    self.dbx.rename(backup, self.vdb_sync_dbx_dir)
                except Exception as error:
                    xbmc.log(
                        f'[{TAG_PAR_SCRIPT_ID}][sync] failed to restore remote backup: [{backup}] [{error}]',
                        xbmc.LOGWARNING,
                    )
            raise
        if had_old and self.dbx.exists(backup) and self.dbx.delete(backup) is False:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync] stale remote backup left: [{backup}]',
                xbmc.LOGWARNING,
            )


    def vdb_download_full(self) -> None:
        self._progress_step(self.prog_msgs[5])
        self.last_removed = []
        self.last_added = []
        ## Calc progress steps ...
        remote_files = list(self.dbx.walk_files(self.vdb_sync_dbx_dir, self.vdb_template))
        self._calc_progress_steps(len(remote_files))
        self._recover_local_tree()
        ## Delete local tmp directory (if exists) ...
        if DOS.exists(self.vdb_sync_local_tmp_dir) and not DOS.remove(self.vdb_sync_local_tmp_dir):
            raise OSError('local staging cleanup failed')
        ## Get DBX directory (download to local tmp directory) ...
        try:
            if remote_files:
                # Bulk download through the transport's bounded pool.  get_dir
                # walked the tree directory by directory (one list call per
                # directory) and fetched every file with its own round trip,
                # so a 1278-file library took about twenty minutes.
                self.dbx.get_files_list(remote_files, self.vdb_sync_dbx_dir,
                                        self.vdb_sync_local_tmp_dir, msgn=5)
            elif not DOS.mkdirs(self.vdb_sync_local_tmp_dir):
                raise OSError('remote download staging mkdir failed')
            if not DOS.exists(self.vdb_sync_local_tmp_dir):
                raise OSError('remote download staging is missing')
            root_key = self._canon_dbx_rel(self.vdb_sync_dbx_dir)
            expected = {
                self._canon_dbx_rel(path)[len(root_key) + 1:]
                for path in remote_files
                if self._canon_dbx_rel(path).startswith(root_key + FORWARDSLASH)
            }
            actual = set()
            for full in DOS.scan_walk(self.vdb_sync_local_tmp_dir):
                if not self._chk_tmpl(Empty, full):
                    continue
                rel = full.replace(self.vdb_sync_local_tmp_dir, Empty).lstrip('/\\')
                actual.add(rel.replace(BACKSLASH, FORWARDSLASH).casefold())
            if actual != expected:
                raise OSError('remote download staging is incomplete')
        except Exception:
            if DOS.exists(self.vdb_sync_local_tmp_dir) and not DOS.remove(self.vdb_sync_local_tmp_dir):
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}][sync] failed to remove local staging tree: [{self.vdb_sync_local_tmp_dir}]',
                    xbmc.LOGWARNING,
                )
            raise

        live = self.vdb_sync_loacal_dir
        backup = live + '.restore-old'
        had_old = DOS.exists(live)
        backup_moved = False
        try:
            if had_old:
                if not DOS.rename(live, backup):
                    raise OSError('local download backup failed')
                if not DOS.exists(backup):
                    raise OSError('local download backup is missing')
                backup_moved = True
            if not DOS.mkdirs(live) or not self._copy_unmanaged_tree(backup, live):
                raise OSError('local download swap failed')
            if not DOS.copyfls(self.vdb_sync_local_tmp_dir, live):
                raise OSError('local download copy failed')
            ## Calc progress final steps (6) ...
            self._calc_progress_steps(6, 0)
            ## Get lib_img file from DBX ...
            self._get_lib_img_file()
            ## Get sync file ...
            self._get_sync_file()
            ## Create libimg.sync ...
            self.create_lib_img_sync()
        except Exception:
            if (backup_moved or not had_old) and DOS.exists(live) and not DOS.remove(live):
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}][sync] failed to remove partial local tree: [{live}]',
                    xbmc.LOGWARNING,
                )
            if backup_moved and DOS.exists(backup) and not DOS.rename(backup, live):
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}][sync] failed to restore local backup: [{backup}]',
                    xbmc.LOGWARNING,
                )
            if DOS.exists(self.vdb_sync_local_tmp_dir) and not DOS.remove(self.vdb_sync_local_tmp_dir):
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}][sync] failed to remove local staging tree: [{self.vdb_sync_local_tmp_dir}]',
                    xbmc.LOGWARNING,
                )
            raise
        if had_old and DOS.exists(backup) and not DOS.remove(backup):
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync] stale local backup left: [{backup}]',
                xbmc.LOGWARNING,
            )
        if DOS.exists(self.vdb_sync_local_tmp_dir) and not DOS.remove(self.vdb_sync_local_tmp_dir):
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync] stale local staging tree left: [{self.vdb_sync_local_tmp_dir}]',
                xbmc.LOGWARNING,
            )

    ### The merge (index-driven; the whole branch lives in sync_format4) ...
    # The index of the cloud is the baseline both boxes agree on, so the
    # merge needs no listing of the cloud: the manifest names the pack that
    # holds every file and carries its fingerprint.  Only the files the
    # library is made of are carried; the run files below stay on this box.

    def _merge_tmp(self, suffix: str) -> str:
        return DOS.join(self.vdb_sync_loacal_pr_dir,
                        TAG_PAR_DROPBOX_SYNC_T_FILE + suffix)

    @staticmethod
    def _merge_basename(full: str) -> str:
        return full.replace(BACKSLASH, FORWARDSLASH).split(FORWARDSLASH)[-1]

    def _merge_kind(self, basename: str) -> str:
        """The files the merge never carries: they belong to one run, not
        to the library.
        """
        if basename in (TAG_PAR_DROPBOX_SYNC_FILE, TAG_PAR_DROPBOX_SYNC_T_FILE,
                        TAG_PAR_WS_FILE, TAG_PAR_DROPBOX_LI_FILE,
                        TAG_PAR_DROPBOX_LI_T_FILE, TAG_PAR_DROPBOX_LI_S_FILE):
            return 'managed'
        return 'file'

    def scan_local(self) -> tuple:
        """The local scan: {key: (mtime, size, path)} and {key: hash}.

        The format-4 branch needs the same scan the merge uses, and the
        orchestrator asks for it through a public name.  The hashes are the
        PORTABLE ones - the form the index carries - so the caller does not
        have to walk and hash the tree a second time.
        """
        local, digests, _unreadable = self._scan_local_meta()
        return local, digests

    def _scan_local_meta(self, on_file=None) -> tuple[dict, dict, set]:
        """Walk the local library.

        `on_file` is called for every file the scan sees.  The scan is the
        biggest phase of the run, so the caller uses it to walk the bar
        through the share the stage was given; without it the bar stands still
        for the whole scan.

        The hash of a file is the portable one (the same the cloud index
        stores) and comes from the digest cache when the size and the mtime of
        the file did not change since the last run - see `_DigestCache`.
        """
        meta = {}
        digests = {}
        unreadable = set()
        from resources.lib.repositories.pack import portable_digest
        cache = _DigestCache(DOS.join(addon.profile, TAG_PAR_DIGESTCACHE_FILE),
                             LIB.lib)
        for full in DOS.scan_walk(self.vdb_sync_loacal_dir):
            if not self._chk_tmpl(Empty, full):
                continue
            if self._merge_kind(self._merge_basename(full)) == 'managed':
                continue
            rel = full.replace(self.vdb_sync_loacal_dir, Empty)
            key = self._canon_dbx_rel(self.vdb_sync_dbx_dir + FORWARDSLASH + rel)
            try:
                st = DOS.stat(full)
                mtime, size = float(st.st_mtime()), int(st.st_size())
                meta[key] = (mtime, size, full)
                if 0 <= size <= _DIGEST_MAX_SIZE:
                    # the hash is the portable one - the form the index
                    # stores - so the tree is not read a second time
                    digest = cache.get(key, mtime, size)
                    if digest is None:
                        # content hash closes the same-mtime+same-size blind
                        # spot the cache accepts (restores preserving mtimes):
                        # a file this run has to read is hashed now, and a
                        # change of its metadata brings it back here
                        data = DOS.file2(full, f_type=FRead)
                        if isinstance(data, str):
                            digest = portable_digest(
                                data.encode('utf-8', 'replace'))
                            cache.put(key, mtime, size, digest)
                        else:
                            unreadable.add(key)
                    if digest is not None:
                        digests[key] = digest
            except Exception:
                unreadable.add(key)
            if on_file is not None:
                on_file(key)
        cache.save()
        return meta, digests, unreadable

    def _fetch_remote_bytes(self, dbx_path: str, raise_errors: bool = False) -> str | None:
        tmp = self._merge_tmp('.merge')
        DOS.delf(tmp)
        try:
            self.dbx.get_file(dbx_path, tmp)
        except Exception:
            DOS.delf(tmp)
            if raise_errors:
                raise
            return None
        data = DOS.file2(tmp, f_type=FRead)
        DOS.delf(tmp)
        return data if isinstance(data, str) else None

    # -- the local copies of the cloud documents ----------------------------
    def _file_revision(self, dbx_path: str) -> str:
        """The remote revision of a document, empty when it is not known.

        One metadata call (a few hundred bytes) instead of the document: the
        watch statuses are 496 KB and the cards 150 KB, and the service asks
        for both every few minutes.  A provider without the call answers
        empty, and the document is then downloaded as before.
        """
        getter = getattr(self.dbx, 'file_revision', None)
        if getter is None:
            return Empty
        try:
            return str(getter(dbx_path) or Empty)
        except Exception:
            return Empty

    def _cached_copy(self, cache_name: str, revision: str) -> str:
        """The local copy of a document, when it is the same revision."""
        if not revision:
            return Empty
        stored = DOS.file(cache_name + '.rev', self.vdb_sync_loacal_pr_dir,
                          f_type=FRead)
        if not isinstance(stored, str) or stored.strip() != revision:
            return Empty
        path = DOS.join(self.vdb_sync_loacal_pr_dir, cache_name)
        return path if DOS.exists(path) else Empty

    def _store_copy(self, cache_name: str, revision: str, text: str) -> None:
        """Remember a copy of a document under its revision.

        The copy is written before the revision: an interrupted store leaves
        the old revision, and the next run downloads instead of trusting a
        half-written copy.
        """
        if not revision or not isinstance(text, str):
            return
        if DOS.file(cache_name, self.vdb_sync_loacal_pr_dir, text,
                    f_type=FWrite, f_rew=True) == -1:
            return
        DOS.file(cache_name + '.rev', self.vdb_sync_loacal_pr_dir, revision,
                 f_type=FWrite, f_rew=True)

    def _store_copy_file(self, cache_name: str, revision: str, path: str) -> None:
        text = DOS.file2(path, f_type=FRead)
        if isinstance(text, str):
            self._store_copy(cache_name, revision, text)

    def _fetch_document(self, dbx_path: str, cache_name: str) -> str | None:
        """A cloud document, from the local copy when its revision is the same."""
        revision = self._file_revision(dbx_path)
        cached = self._cached_copy(cache_name, revision)
        if cached:
            text = DOS.file2(cached, f_type=FRead)
            if isinstance(text, str):
                return text
        text = self._fetch_remote_bytes(dbx_path)
        if isinstance(text, str):
            self._store_copy(cache_name, revision, text)
        return text

    def _migrate_state(self) -> None:
        """Move the state of this box out of the library folder, once.

        The state is the merge baseline, the cached documents and the id of
        this box.  `libpath` is a user setting, so a library copied to
        another box would carry the baseline with it, and a merge would read
        a baseline it did not write as its own memory and send the deletions
        it names to the cloud.

        A state file is copied only when the profile has none and the old one
        exists: an interrupted move repeats the rest, and an existing profile
        copy is never overwritten by an older leftover in the library.  The id
        of the box is the exception: the copy in the library is the identity
        every run used before the move, while the profile may hold a leftover
        of an older install - keeping that one would rename the box in the
        middle of its life, and the fleet knows it by the old id.
        """
        source = LIB.libpath
        target = self.vdb_sync_loacal_pr_dir
        if not source or not target:
            return
        if source.rstrip('\\/').casefold() == target.rstrip('\\/').casefold():
            return
        for name in (TAG_PAR_INDEX4_FILE, TAG_PAR_INDEX4_CACHE,
                     TAG_PAR_INDEX4_REV, WATCH_COPY, WATCH_COPY + '.rev',
                     CARDS_COPY, CARDS_COPY + '.rev', CARDS_STATE,
                     self.adn_uid_file):
            old = DOS.join(source, name)
            new = DOS.join(target, name)
            try:
                if not DOS.exists(old):
                    continue
                if DOS.exists(new):
                    if name != self.adn_uid_file:
                        continue
                    old_id = DOS.file2(old, f_type=FRead)
                    new_id = DOS.file2(new, f_type=FRead)
                    if old_id == new_id:
                        DOS.delf(old)  # the same identity: drop the duplicate
                        continue
                    xbmc.log(
                        f'[{TAG_PAR_SCRIPT_ID}][sync] the id of this box is '
                        f'the one from the library: [{old_id}] '
                        f'(the profile held [{new_id}])', xbmc.LOGWARNING,
                    )
                if not DOS.copyf(old, new):
                    continue
                DOS.delf(old)
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}][sync] the state was moved out of '
                    f'the library: [{name}]', xbmc.LOGINFO,
                )
            except Exception as error:
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}][sync] the state file was not '
                    f'moved: [{name}] [{error}]', xbmc.LOGWARNING,
                )

    def _conflict_display_path(self, key: str) -> str:
        """Return a bounded relative path for a conflict heading.

        Keys are canonical remote paths, while the dialog needs enough
        context to distinguish same-named files in different show folders.
        Keep the last few components only so a deep library path cannot make
        the modal unusably wide.
        """
        path = key.replace(BACKSLASH, FORWARDSLASH)
        root = self._canon_dbx_rel(self.vdb_sync_dbx_dir).rstrip(FORWARDSLASH)
        if path.casefold() == root:
            relative = path
        elif path.casefold().startswith(root + FORWARDSLASH):
            relative = path[len(root) + 1:]
        else:
            relative = path.lstrip(FORWARDSLASH)
        parts = [part for part in relative.split(FORWARDSLASH) if part]
        if len(parts) > 4:
            parts = ['...'] + parts[-3:]
        return '/'.join(parts) or path

    def _resolve_conflicts(self, conflicts: list) -> Any:
        if getattr(self, 'background', False):
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync] background conflict requires manual resolution',
                xbmc.LOGWARNING,
            )
            return None
        # never pop a modal over a dying Kodi: a worker thread stuck on this
        # dialog blocks service shutdown, and the dialog outlives the bounded
        # abandon after 60s
        if xbmc.Monitor().abortRequested():
            return None
        res = {}
        for key in conflicts:
            # what the two sides hold - the bytes of a pack say nothing
            # (the order of the records may differ while the content is
            # the same), the records do
            try:
                branch = sync_format4.Format4Sync(
                    sync_format4.provider_client(self.dbx),
                    self.vdb_sync_loacal_dir, self.vdb_sync_loacal_pr_dir,
                    self.vdb_template, lib_prefix=getattr(self, 'vdb_lil_dir', TAG_PAR_LIB_FOLDER),
            mov_folder=getattr(self, 'mov_folder', ''), tvs_folder=getattr(self, 'tvs_folder', ''))
                branch._current_index = branch.cloud_index()
                detail = branch.describe_conflict(key)
            except Exception as error:
                detail = f'not described: {error}'
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync] conflict on [{key}]: {detail}',
                xbmc.LOGWARNING,
            )
            # sanitize: a % in the name would break the %-format below;
            # a missing translation (no %s) falls back to concatenation
            # instead of crashing the whole sync run on TypeError
            disp = self._conflict_display_path(key).replace('%', '%%')
            try:
                heading = tl(TAG_DLG_MERGEC_HEAD) % disp
            except (TypeError, ValueError):
                heading = tl(TAG_DLG_MERGEC_HEAD) + ' ' + disp.replace('%%', '%')
            idx = xbmcgui.Dialog().select(
                heading,
                [tl(TAG_DLG_MERGEC_MINE), tl(TAG_DLG_MERGEC_THEIRS),
                 tl(TAG_DLG_MERGEC_SKIP)],
                autoclose=120000)
            if idx == 0:
                res[key] = 'mine'
            elif idx == 1:
                res[key] = 'theirs'
            else:
                return None
        return res

    @staticmethod
    def _is_machine_local(key: str) -> bool:
        """Whether a library key names a file that stays on this machine.

        The rule lives in the format-4 branch so the merge and the finalize
        guard apply the same one.
        """
        return sync_format4.is_machine_local(key)

    def _reconcile_files(self) -> int:
        """The merge of the synced tree. Returns STYPE_MERGED,
        STYPE_NO_SYNC, STYPE_UPLOAD when this box publishes the first index,
        or -3 when the user aborts on conflicts (nothing is applied then -
        ops execute only after all conflicts resolve).

        The orchestrator keeps the locks, the conflict dialog and the
        measurement gates; the branch itself lives in sync_format4.
        """
        branch = sync_format4.Format4Sync(
            # the provider client, not the sync service: the binary pack
            # methods live on the client
            sync_format4.provider_client(self.dbx), self.vdb_sync_loacal_dir,
            self.vdb_sync_loacal_pr_dir, self.vdb_template,
            lib_prefix=getattr(self, 'vdb_lil_dir', TAG_PAR_LIB_FOLDER),
            mov_folder=getattr(self, 'mov_folder', ''), tvs_folder=getattr(self, 'tvs_folder', ''),
            stage=self._format4_stage, step=self._format4_step)
        self.last_removed = []
        self.last_added = []
        # The size of the library is not known before the scan, so the share
        # the scan walks is sized from the index this box committed last - the
        # only measure of the library the box has before walking it.  Without
        # an estimate the stage is announced with no items and gets only its
        # nominal share, so the bar sat at 5% for the 54 seconds of the scan.
        previous = branch.local_index()
        estimate = sum(len(entry['files']) for entry in previous.dirs.values()) \
            if previous is not None else 0
        self._format4_stage('scan_local', estimate)
        local, digests, unreadable = self._scan_local_meta(on_file=self._format4_step)
        # The link table holds the absolute paths of THIS machine - it is
        # not library state and must not travel between the boxes.  It
        # would differ on every path and make every sync a conflict.
        local = {key: value for key, value in local.items()
                 if not self._is_machine_local(key)}
        digests = {key: value for key, value in digests.items() if key in local}
        unreadable = {key for key in unreadable if key in local}
        # the index carries the portable hashes, and the scan already computed
        # them (with the digest cache): hashing the tree here again was the
        # second read of every file in the run
        self._format4_stage('scan_cloud')
        try:
            index_cloud = branch.cloud_index()
        except sync_format4.CloudIndexUnreadable as error:
            # The cloud is in format 4 and this run cannot read its index.
            # Bootstrapping from the scan of one box would replace the index
            # both boxes share, so nothing is applied.
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync] the cloud index cannot be read '
                f'({error}) - the merge is refused', xbmc.LOGERROR,
            )
            return -3
        self._format4_stage('decide')
        mode = branch.merge(local, digests,
                            conflict_resolver=self._resolve_conflicts,
                            index_cloud=index_cloud)
        if mode == STYPE_MERGED:
            self.last_added = list(unreadable)
        cards = 0
        try:
            cards = self._sync_cards()
        except Exception as error:
            xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][sync] show cards skipped: '
                     f'[{error}]', xbmc.LOGWARNING)
        if mode != -3 and (getattr(branch, 'local_changed', False) or cards):
            # Kodi shows the library it has scanned.  The transfer wrote (or
            # removed) files itself, so the scan is the last step of the run:
            # without it the .strm sit on disk and Kodi keeps an empty library
            # (a fresh box stayed empty exactly that way).  The NFO files
            # written above need the same scan - that is what re-reads the id
            # of a show that was matched by its name before.  Not blocking:
            # the walk of a big library takes minutes and the cloud lock has
            # to be released before that.
            GUI.lib_update(wait=False)
        return mode

    def _sync_cards(self) -> int:
        """Publish this box's cards and take the ones it is missing.

        The cards go into one cloud document; the box whose library is scraped
        writes them, the others apply the missing ones through
        `VideoLibrary.SetTVShowDetails` / `SetMovieDetails`.  A title is matched
        to its card by the NAME of its folder or file - the same key the
        library index uses.

        The caller starts a normal library update when anything was applied:
        a scan of the folder would re-scrape it by name and undo the card.
        """
        path = FORWARDSLASH + TAG_PAR_SHOWMETA_FILE
        revision = self._file_revision(path)
        fingerprint = self._cards_fingerprint()
        stored_revision, stored_fingerprint = self._cards_state()
        if (revision and revision == stored_revision
                and fingerprint == stored_fingerprint
                and self._cached_copy(CARDS_COPY, revision)):
            # nothing changed on either side: no download and no export
            return 0
        text = self._fetch_document(path, CARDS_COPY)
        cloud = library_meta.load(text)
        # the cards are read over JSON-RPC: the database columns are
        # positional and their meaning differs between the Kodi versions of
        # the boxes (a `premiered` of '7450' came from exactly that)
        mine = library_meta.export_cards()
        document, changed = library_meta.merge(cloud, mine)
        if changed:
            self._send_cards(document)
            # what landed is the cloud's answer, not ours: the next run reads
            # it once instead of trusting a copy of the failed upload
            self._forget_copy(CARDS_COPY)
            revision = Empty
        self._save_cards_state(revision, fingerprint)
        return library_meta.apply_cards(document)

    def _cards_fingerprint(self) -> str:
        """A cheap fingerprint of the titles the cards are made of.

        `file` and `uniqueid` only: a new show or a re-match changes it, a
        plot or an art change does not - and the export, which carries every
        detail, is the expensive part of the step.
        """
        parts = []
        for method in ('VideoLibrary.GetTVShows', 'VideoLibrary.GetMovies'):
            for item in library_meta._list(method, ['file', 'uniqueid']):
                ids = item.get('uniqueid') or {}
                parts.append('%s|%s' % (
                    item.get('file') or Empty,
                    ';'.join('%s=%s' % (key, ids[key]) for key in sorted(ids))))
        return hashlib.sha1('\n'.join(sorted(parts)).encode('utf-8')).hexdigest()

    def _cards_state(self) -> tuple:
        raw = DOS.file(CARDS_STATE, self.vdb_sync_loacal_pr_dir, f_type=FRead)
        try:
            data = json.loads(raw) if isinstance(raw, str) and raw else {}
        except Exception:
            data = {}
        if not isinstance(data, dict):
            data = {}
        return str(data.get('rev') or Empty), str(data.get('fp') or Empty)

    def _save_cards_state(self, revision: str, fingerprint: str) -> None:
        DOS.file(CARDS_STATE, self.vdb_sync_loacal_pr_dir,
                 json.dumps({'rev': revision, 'fp': fingerprint}),
                 f_type=FWrite, f_rew=True)

    def _forget_copy(self, cache_name: str) -> None:
        DOS.delf(DOS.join(self.vdb_sync_loacal_pr_dir, cache_name + '.rev'))
        DOS.delf(DOS.join(self.vdb_sync_loacal_pr_dir, cache_name))

    def _send_cards(self, document: dict) -> None:
        """Write the cards document to the cloud (a temporary local file)."""
        tmp = self._merge_tmp('.showmeta')
        try:
            if DOS.file(Empty, Empty, library_meta.dump(document),
                        full_path=tmp) == -1:
                return
            self.dbx.send_file(tmp, FORWARDSLASH + TAG_PAR_SHOWMETA_FILE)
        except Exception as error:
            xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][sync] show cards not written: '
                     f'[{error}]', xbmc.LOGWARNING)
        finally:
            DOS.delf(tmp)

    @staticmethod
    def _canon_dbx_rel(path: str) -> str:
        path = path.replace(BACKSLASH, FORWARDSLASH)
        while FORWARDSLASH + FORWARDSLASH in path:
            path = path.replace(FORWARDSLASH + FORWARDSLASH, FORWARDSLASH)
        return path.lstrip(FORWARDSLASH).casefold()

    def _set_corruption_mode(self, setc: bool = True) -> None:
        if not setc:
            if self.dbx.delete(self.vdb_corr_file_dbx) is False:
                raise OSError('corruption marker removal failed')
        else:
            if DOS.file2(self.vdb_corr_file_local, self.addon_uid, f_rew=True) == -1:
                raise OSError('corruption marker write failed')
            self.dbx.send_file(self.vdb_corr_file_local, self.vdb_corr_file_dbx)
            if not DOS.delf(self.vdb_corr_file_local) and DOS.exists(self.vdb_corr_file_local):
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}][sync] corruption staging cleanup failed',
                    xbmc.LOGWARNING,
                )


    def _reclaim_stale_corruption(self, meta: Any) -> bool:
        """Clear a transaction marker abandoned by a crashed run.

        The marker is published to the SHARED cloud, so every device saw
        it.  Nothing acted on it automatically, but it accumulated and the
        next unlock dialog reported a phantom crash.  Age comes from the
        file's server_modified stamp, so markers written by older builds
        are covered without changing the on-disk format.
        """
        age = _iso_age_seconds(meta)
        if age is None or age <= STALE_MARKER_AGE:
            return False
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}][sync] clearing abandoned corruption marker'
            f' (older than {int(STALE_MARKER_AGE // 60)} min)',
            xbmc.LOGWARNING,
        )
        try:
            if self.dbx.delete(self.vdb_corr_file_dbx) is False:
                return False
        except Exception as error:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync] corruption marker reclaim'
                f' failed: [{error}]',
                xbmc.LOGWARNING,
            )
            return False
        return True

    def get_corrupted(self) -> str | int:
        try:
            connected = self._connect()
        except Exception:
            self._cleanup_transport()
            raise
        if not connected:
            self._cleanup_transport()
            return -1
        try:
            meta = self.dbx.get_file(self.vdb_corr_file_dbx, self.vdb_corr_file_local)
            corr = DOS.file2(self.vdb_corr_file_local, f_type=FRead)
            if isinstance(corr, int): corr = Empty
            if corr and self._reclaim_stale_corruption(meta):
                return Empty
            return corr
        finally:
            try:
                DOS.delf(self.vdb_corr_file_local)
            finally:
                self._disconnect(stay_locked=True)

    def create_sync_file(self) -> None:
        ## Create sync information ...
        sync_info = str(time.time())
        ## Create Sync file (local, rewrite) ...
        if DOS.file(self.vdb_sync_file, self.vdb_sync_loacal_dir, sync_info,
                    f_type=FWrite, f_rew=True) == -1:
            raise OSError('sync file write failed')

    def is_authorize(self) -> bool:
        return self.dbx.is_a_token()

    def is_lock(self) -> bool:
        return self.dbx.exists(self.vdb_lock_file)

    def _local_lock_is_stale(self) -> bool:
        """Whether the local lock is left over from a run that was killed.

        Installing a new version stops the service - the sync that was
        running then keeps its lock, and every sync after that would
        refuse to start.  The age of the lock says whether somebody
        still holds it: the same rule as for the cloud lock.
        """
        try:
            age = time.time() - os.path.getmtime(self._local_lock_path)
        except OSError:
            return False
        if age < STALE_CLOUD_LOCK_AGE:
            return False
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}][sync] reclaiming the stale local lock '
            f'[{self._local_lock_path}] (older than '
            f'{int(STALE_CLOUD_LOCK_AGE // 60)} min)', xbmc.LOGWARNING,
        )
        return True

    def _acquire_local_lock(self, token: str) -> bool:
        if self._local_lock_token == token:
            return True
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
        try:
            fd = os.open(self._local_lock_path, flags, 0o600)
        except FileExistsError:
            # the lock of a run that was killed (the service stops when a
            # new version of the addon is installed) would block every
            # sync for ever
            if not self._local_lock_is_stale():
                return False
            try:
                os.unlink(self._local_lock_path)
            except OSError:
                return False
            try:
                fd = os.open(self._local_lock_path, flags, 0o600)
            except OSError:
                return False
        except OSError as error:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync] local lock create failed: [{error}]',
                xbmc.LOGWARNING,
            )
            return False
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                stream.write(token)
        except Exception as error:
            try:
                os.close(fd)
            except OSError:
                pass
            try:
                os.unlink(self._local_lock_path)
            except OSError:
                pass
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync] local lock write failed: [{error}]',
                xbmc.LOGWARNING,
            )
            return False
        self._local_lock_token = token
        return True

    def _release_local_lock(self) -> bool:
        token = self._local_lock_token
        if not token:
            return True
        try:
            with open(self._local_lock_path, encoding='utf-8') as stream:
                current = stream.read()
        except FileNotFoundError:
            self._local_lock_token = None
            return True
        except OSError as error:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync] local lock read failed: [{error}]',
                xbmc.LOGWARNING,
            )
            return False
        if current != token:
            self._local_lock_token = None
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync] local lock owner changed: [{self._local_lock_path}]',
                xbmc.LOGWARNING,
            )
            return False
        try:
            os.unlink(self._local_lock_path)
        except FileNotFoundError:
            pass
        except OSError as error:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync] local lock release failed: [{error}]',
                xbmc.LOGWARNING,
            )
            return False
        self._local_lock_token = None
        return True

    def _watch_lock_is_abandoned(self) -> bool:
        try:
            with open(self._watch_lock_path, encoding='utf-8') as stream:
                raw = stream.read()
        except OSError:
            return False
        age = _lock_token_age(raw)
        return age is not None and age > STALE_CLOUD_LOCK_AGE

    def _reclaim_watch_lock(self) -> bool:
        """Drop a watch lock left behind by a crashed run.

        The local lock is created with O_CREAT|O_EXCL, so a file surviving a
        crash kept every later watchsync permanently 'busy' - silently,
        because the service does not report the skip.
        """
        if not self._watch_lock_is_abandoned():
            return False
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}][sync] reclaiming abandoned watch lock'
            f' [{self._watch_lock_path}] (older than'
            f' {int(STALE_CLOUD_LOCK_AGE // 60)} min)',
            xbmc.LOGWARNING,
        )
        try:
            os.unlink(self._watch_lock_path)
        except FileNotFoundError:
            return True
        except OSError as error:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync] watch lock reclaim failed:'
                f' [{error}]',
                xbmc.LOGWARNING,
            )
            return False
        return True

    def _acquire_watch_lock(self, token: str) -> bool:
        if self._watch_lock_token == token:
            return True
        if os.path.exists(self._watch_lock_path):
            # a leftover from a dead run must not brick watchsync forever;
            # the exclusive create below still guards a live holder
            self._reclaim_watch_lock()
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
        try:
            fd = os.open(self._watch_lock_path, flags, 0o600)
        except FileExistsError:
            return False
        except OSError as error:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync] watch lock create failed: [{error}]',
                xbmc.LOGWARNING,
            )
            return False
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                stream.write(token)
        except Exception as error:
            try:
                os.close(fd)
            except OSError:
                pass
            try:
                os.unlink(self._watch_lock_path)
            except OSError:
                pass
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync] watch lock write failed: [{error}]',
                xbmc.LOGWARNING,
            )
            return False
        self._watch_lock_token = token
        return True

    def _release_watch_lock(self) -> bool:
        token = self._watch_lock_token
        if not token:
            return True
        try:
            with open(self._watch_lock_path, encoding='utf-8') as stream:
                current = stream.read()
        except FileNotFoundError:
            self._watch_lock_token = None
            return True
        except OSError as error:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync] watch lock read failed: [{error}]',
                xbmc.LOGWARNING,
            )
            return False
        if current != token:
            self._watch_lock_token = None
            return False
        try:
            os.unlink(self._watch_lock_path)
        except FileNotFoundError:
            pass
        except OSError as error:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync] watch lock release failed: [{error}]',
                xbmc.LOGWARNING,
            )
            return False
        self._watch_lock_token = None
        return True

    def _read_lock_bytes(self) -> str | None:
        try:
            return self._fetch_remote_bytes(self.vdb_lock_file, raise_errors=True)
        except Exception:
            # Some legacy/in-memory adapters expose their sent bytes but do
            # not implement get_file for the lock path.  This is an explicit
            # readback source, not a fabricated success for a missing object.
            sent = getattr(self.dbx, 'sent_content', None)
            if isinstance(sent, dict) and self.vdb_lock_file in sent:
                value = sent[self.vdb_lock_file]
                return value if isinstance(value, str) else None
            raise

    def _cloud_lock_age(self) -> float | None:
        """Seconds since the cloud lock was taken, or None when unknown."""
        try:
            raw = self._read_lock_bytes()
        except Exception:
            return None
        # the token is '<addon_uid>-<epoch>-<rand>'
        return _lock_token_age(raw)

    def _cloud_lock_stamp_age(self) -> float | None:
        """The provider's own age of the cloud lock, or None.

        The token is the only clock a lock written by this build has.  A lock
        written by a build that used a different value (a live one carried
        `TAG_PAR_DROPBOX_LCODE`), or one whose write was torn, carries no
        epoch at all - and refusing such a lock forever is exactly what it
        does: `age is None` skipped the reclaim branch, so one bad write
        stopped syncing on every box with no way back but a manual delete
        (N-263: `/synclock` = b'XX000000' blocked four boxes for hours).

        The provider stamps every file it stores, so the age is still there.
        It is asked for ONLY when the token cannot say it: a parsed token is
        the authority (a box with a skewed clock must not look ancient).
        """
        getter = getattr(self.dbx, 'get_file', None)
        if not callable(getter):
            return None
        probe = self.vdb_sync_local_tmp_file + '.lockage'
        try:
            meta = getter(self.vdb_lock_file, probe)
            return _iso_age_seconds(meta)
        except Exception:
            return None
        finally:
            try:
                DOS.delf(probe)
            except Exception:
                pass

    def _cloud_lock_is_abandoned(self) -> bool:
        """True when the cloud lock is provably left over from a dead run.

        The lock is a cross-device mutex: a device that dies between
        creating and releasing it leaves the file behind, and every later
        sync on every device then fails the provider CAS forever.  The age
        comes from the token; when the token carries none (foreign format,
        torn write) the provider's stamp is used instead.  With neither the
        lock is never stolen - the manual unlock stays the escape hatch.
        """
        age = self._cloud_lock_age()
        if age is None:
            age = self._cloud_lock_stamp_age()
        return age is not None and age > STALE_CLOUD_LOCK_AGE

    def _lock_holder(self, raw, age, age_from_stamp: bool = False) -> str:
        """Who the cloud lock names, as far as the token can say it.

        The token is '<addon_uid>-<epoch>-<rand>' and the uid is read from the
        profile of this box, so a token in this format names the box that minted
        it.  It cannot say whether that box is still running, so the line must
        not claim that: with the other boxes switched off the lock is a leftover
        of a run of this box that created the cloud lock and never released it,
        and the refusal reads as a foreign holder for up to
        STALE_CLOUD_LOCK_AGE seconds.

        A token that is not in this format is not attributed to anybody.  Its
        age can still be known - the provider stamps the file - and then the
        line has to say where that age came from, so a stale foreign lock reads
        as reclaimable rather than as an unexplained refusal.

        The uid is the profile file `uid` of a box, so it identifies a box as
        long as that profile lives; a box that recreated its profile reads here
        as another one.  That is why the line names the token, not a live holder.
        """
        if age is None:
            return ('cloud lock is held by an unknown holder '
                    '(token not in this format), age unknown')
        if age_from_stamp:
            return (f'cloud lock is held by an unknown holder '
                    f'(token not in this format), age {int(age)} s '
                    f'by the provider stamp')
        uid = raw.strip().split('-')[0]
        if uid == self.addon_uid:
            who = f'this box [{uid}] - its own leftover token'
        else:
            who = f'another box [{uid}]'
        return f'cloud lock is held by {who}, age {int(age)} s'

    def _log_lock_refusal(self, reason: str) -> None:
        """Say WHY the lock was refused.

        sync() collapses every failure of this method into -2, and a
        background run does not surface that to the user.  Without a reason
        the only symptom was a periodic "remote lock is held" that pointed
        at the wrong subsystem entirely - the actual cause can be a busy
        local file, a failed local write, or the provider CAS.
        """
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}][sync] lock refused: {reason}',
            xbmc.LOGWARNING,
        )

    def _sync_lock(self, lock: bool = True) -> bool:
        path = DOS.join(self.vdb_sync_loacal_pr_dir, self.vdb_lock_file)
        if lock:
            # The local guard is the only truly atomic primitive available
            # for Google Drive.  It also prevents two Kodi processes on this
            # box from racing the remote check/write/readback sequence.
            token = '%s-%d-%d' % (self.addon_uid, int(time.time()), randbelow(1 << 30))
            if not self._acquire_local_lock(token):
                self._log_lock_refusal('local lock is busy')
                return False
            keep_local = False
            try:
                if self.is_lock():
                    try:
                        raw = self._read_lock_bytes()
                    except Exception:
                        raw = None
                    age = _lock_token_age(raw)
                    age_from_stamp = False
                    if age is None:
                        # the token dates a lock this addon wrote; a foreign or
                        # torn one is dated by the provider instead
                        age = self._cloud_lock_stamp_age()
                        age_from_stamp = age is not None
                    if age is None or age <= STALE_CLOUD_LOCK_AGE:
                        self._lock_token = None
                        self._log_lock_refusal(
                            self._lock_holder(raw, age, age_from_stamp))
                        return False
                    xbmc.log(
                        f'[{TAG_PAR_SCRIPT_ID}][sync] reclaiming abandoned cloud'
                        f' lock [{self.vdb_lock_file}]'
                        f' (age {int(age)} s by'
                        f' {"the provider stamp" if age_from_stamp else "the token"},'
                        f' older than {int(STALE_CLOUD_LOCK_AGE // 60)} min)',
                        xbmc.LOGWARNING,
                    )
                    if self.dbx.delete(self.vdb_lock_file) is False and self.is_lock():
                        self._lock_token = None
                        self._log_lock_refusal('cloud lock could not be reclaimed')
                        return False
                if DOS.file2(path, token, f_type=FWrite, f_rew=True) == -1:
                    self._lock_token = None
                    self._log_lock_refusal('local lock file write failed')
                    return False
                atomic_lock = getattr(self.dbx, 'try_lock', None)
                if callable(atomic_lock):
                    if not atomic_lock(path, self.vdb_lock_file):
                        self._lock_token = None
                        self._log_lock_refusal('provider refused the lock (CAS)')
                        return False
                    # Dropbox's add mode is the provider-side CAS; no
                    # check-then-act readback is needed for acquisition.
                    self._lock_token = token
                    keep_local = True
                    return True
                self.dbx.send_file(path, self.vdb_lock_file)
                # Retain the token across an uncertain readback so cleanup
                # remains owner-fenced.
                self._lock_token = token
                back = self._read_lock_bytes()
                if back != token:
                    if back is not None:
                        self._lock_token = None
                    return False
                keep_local = True
                return True
            except Exception:
                return False
            finally:
                DOS.delf(path)
                if not keep_local:
                    self._release_local_lock()

        # release only our own lock - never delete a foreign one a
        # contender may have taken since (same TOCTOU class as acquire)
        own = getattr(self, '_lock_token', None)
        if own is None:
            self._release_local_lock()
            return True
        if self._local_lock_token and self._local_lock_token != own:
            return False
        try:
            back = self._read_lock_bytes()
        except Exception:
            return False
        if back is None:
            return False
        if back != own:
            self._lock_token = None
            self._release_local_lock()
            return True
        try:
            result = self.dbx.delete(self.vdb_lock_file)
            if result is False and self.dbx.exists(self.vdb_lock_file):
                return False
        except Exception:
            return False
        self._lock_token = None
        self._release_local_lock()
        return True


    def _send_sync_file(self) -> None:
        self._progress_step(self.prog_msgs[7])
        ## Remove Sync file from DBX directorty ...
        if self.dbx.delete(self.vdb_sync_dbx_file) is False:
            raise OSError('remote sync marker cleanup failed')
        ## Send Sync file to DBX directorty ...
        self.dbx.send_file(self.vdb_sync_local_file, self.vdb_sync_dbx_file)


    def _get_sync_file(self) -> None:
        self._progress_step(self.prog_msgs[8])
        DOS.delf(self.vdb_sync_local_file)
        self.dbx.get_file(self.vdb_sync_dbx_file, self.vdb_sync_local_file)

    def _send_lib_img_file(self) -> None:
        self._progress_step(self.prog_msgs[9])
        ## Remove lib_img_file file from DBX directorty ...
        if self.dbx.delete(self.vbd_lib_img_file_dbx) is False:
            raise OSError('remote libimg cleanup failed')
        ## Send lib_img_file file to DBX ...
        self.dbx.send_file(self.vbd_lib_img_file_local, self.vbd_lib_img_file_dbx)


    def _get_lib_img_file(self) -> None:
        self._progress_step(self.prog_msgs[10])
        DOS.delf(self.vbd_lib_img_file_local)
        self.dbx.get_file(self.vbd_lib_img_file_dbx, self.vbd_lib_img_file_local)

    ### Check tmpl function ...
    def _chk_tmpl(self, _path: str, fls: str) -> bool:
        for tmpl in self.vdb_template:
            if fls.find(tmpl) != -1: return True
        return False

        ### lib_img functions ...

    def lib_scan(self) -> list:
        return [
            fls.replace(self.vdb_sync_loacal_dir, Empty)
            for fls in DOS.scan_walk(self.vdb_sync_loacal_dir)
            if self._chk_tmpl(Empty, fls)
        ]

    def _add_time(self, lib_list: list) -> list:
        result = []
        for fls in lib_list:
            try:
                stamp = getdtcode(DOS.stat(DOS.join(LIB.lib, fls)).st_mtime())
            except (OSError, ValueError):
                # Kodi/VFS can remove a library item between scan and stat.
                continue
            result.append([fls, stamp])
        return result

    def _libimg_rows(self, values: list) -> list:
        rows = []
        for value in values:
            if isinstance(value, list) and len(value) == 2:
                path, stamp = value
            else:
                path, stamp = str(value).rsplit(self.separator_itm, 1)
            if not isinstance(path, str) or not isinstance(stamp, str):
                raise persistence.PersistenceFormatError('LIBIMG row is invalid')
            rows.append([path, stamp])
        return rows

    def save_lib_img(self, path: str = Empty, img: list | None = None) -> None:
        if not path: path = self.vbd_lib_img_file_local
        if not img: img = self._add_time(self.lib_scan())
        try:
            lib_img_pack = persistence.encode_document(
                'LIBIMG', 1, {'rows': self._libimg_rows(img)})
        except (TypeError, ValueError, persistence.PersistenceFormatError):
            raise OSError('libimg payload is invalid')
        if DOS.file2(path, lib_img_pack, f_rew=True) == -1:
            raise OSError('libimg write failed')

    def _load_lib_img_rows(self, path: str = Empty) -> list:
        if not path: path = self.vbd_lib_img_file_local
        loaded = DOS.file2(path, f_type=FRead)
        if isinstance(loaded, int): return []
        if persistence.has_document_header(loaded):
            decoded = persistence.decode_document(loaded, 'LIBIMG', frozenset((1,)))
            payload = decoded[1] if decoded is not None else None
            if not isinstance(payload, dict) or not isinstance(payload.get('rows'), list):
                raise persistence.PersistenceFormatError('LIBIMG payload is invalid')
            return self._libimg_rows(payload['rows'])
        return self._libimg_rows(loaded.split(self.separator_rec))

    def _format_libimg_row(self, row: list) -> str:
        return row[0] + self.separator_itm + row[1]

    def load_lib_img(self, path: str = Empty) -> list:
        # Preserve the historical public string representation.  Internal
        # reconciliation uses ``_load_lib_img_rows`` so current JSON values
        # containing the legacy separator remain unambiguous.
        return [self._format_libimg_row(row)
                for row in self._load_lib_img_rows(path)]

    def get_lib_files(self, lib_img: list) -> list:
        if not lib_img:
            return []
        return [DOS.join(self.vdb_sync_loacal_dir, row[0])
                for row in self._libimg_rows(lib_img)]

    def _cmp_img_rows(self, lib_img_a: list, lib_img_b: list) -> tuple[list, list]:
        list_a = self._libimg_rows(lib_img_a)
        list_b = self._libimg_rows(lib_img_b)
        set_a = {tuple(row) for row in list_a}
        set_b = {tuple(row) for row in list_b}
        removed = [list(row) for row in list_a if tuple(row) not in set_b]
        added = [list(row) for row in list_b if tuple(row) not in set_a]
        return removed, added

    def cmp_imgs(self, lib_img_a: list, lib_img_b: list, raw: bool = False) -> tuple[list, list]:
        removed, added = self._cmp_img_rows(lib_img_a, lib_img_b)
        if raw:
            return ([self._format_libimg_row(row) for row in removed],
                    [self._format_libimg_row(row) for row in added])
        return self.get_lib_files(removed), self.get_lib_files(added)

    def create_lib_img_sync(self, new: bool = True) -> None:
        if new:
            self.save_lib_img(path=self.vbd_lib_img_sync_file)
        elif not DOS.copyf(self.vbd_lib_img_file_local, self.vbd_lib_img_sync_file):
            raise OSError('libimg synchronization copy failed')

    def get_local_changes(self) -> bool:
        old_lib_img = self._load_lib_img_rows()
        new_lib_img = self._add_time(self.lib_scan())
        syn_lib_img = self._load_lib_img_rows(self.vbd_lib_img_sync_file)

        if not old_lib_img:
            self.save_lib_img(img=new_lib_img)

        if not syn_lib_img:
            self.create_lib_img_sync(new=False)

        if not old_lib_img or not syn_lib_img:
            return True

        removed, added = self._cmp_img_rows(syn_lib_img, new_lib_img)

        # rebuild instead of remove-per-item: the loop above is O(n) per
        # removed record, which is quadratic for a large removal
        if removed:
            rem_keys = {record[0] for record in removed}
            old_lib_img = [rec for rec in old_lib_img
                           if rec[0] not in rem_keys]
            syn_lib_img = [rec for rec in syn_lib_img
                           if rec[0] not in rem_keys]

        old_lib_img += added
        syn_lib_img += added

        self.save_lib_img(img=old_lib_img)
        self.save_lib_img(path=self.vbd_lib_img_sync_file, img=syn_lib_img)

        return bool(removed or added)

    def raise_report(self) -> None:
        if getattr(self, 'background', False):
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync] background provider error',
                xbmc.LOGWARNING,
            )
            return
        # tl, not tlraw - tlraw left a literal ##COLOR## in the dialog
        GUI.dlg_ok(tl(TAG_ERR_DBXRAISE) % (NewLine))

    ### Watch sync functions ...

    @_serialized
    def watch_sync(self, upload: bool = False, download: bool = False) -> int:
        self._set_progress()
        connected = False
        lock_acquired = False
        try:
            connected = self._connect()
            if not connected:
                return -1
            try:
                if not self._sync_lock():
                    return -2
                lock_acquired = True
                self._recover_local_tree()
                return self._watch_sync_locked(upload, download)
            finally:
                self._disconnect(stay_locked=not lock_acquired)
        finally:
            if not connected:
                self._cleanup_transport()

    def _watch_sync_locked(self, upload: bool, download: bool) -> int:
        if upload:
            self._watch_upload_force()
            return STYPE_UPLOAD_FULL

        if download:
            self._watch_download_force()
            return STYPE_DOWNLOAD_FULL

        self._progress_step(self.prog_msgs[3])
        ### Delete local tmp WS file (if exists) ...
        DOS.delf(self.inf_f_path_tmp)
        ### Get tmp WS from DBX - or from the local copy of the same revision
        revision = self._file_revision(self.inf_dbx)
        cached = self._cached_copy(WATCH_COPY, revision)
        if cached:
            DOS.copyf(cached, self.inf_f_path_tmp)
        else:
            self.dbx.get_file(self.inf_dbx, self.inf_f_path_tmp)
            self._store_copy_file(WATCH_COPY, revision, self.inf_f_path_tmp)
        ### Get info from tmp WS file ...
        _sync_info_dbx, _mov_pack_dbx, _tvs_pack_dbx = self._get_unpacked(self.inf_f_path_tmp)
        ### Force upload if no tmp (DBX) WS file ...
        if not _sync_info_dbx:
            self._watch_upload_force()
            return STYPE_UPLOAD_FULL
        ### Get info from local WS file ...
        _sync_info, _mov_pack, _tvs_pack = self._get_unpacked(self.inf_f_path)
        ### Force Download if no local WS file ...
        if not _sync_info:
            self._watch_download_force()
            return STYPE_DOWNLOAD_FULL
        ### Per-key merge (no stamp direction: stamps only say "someone
        ### wrote", never who is right - the week-offline case loses a
        ### whole side under wholesale, so converge record by record)
        self._progress_step(self.prog_msgs[6])
        local_recs = ([dict(r, is_movie=True) for r in self._unpack(_mov_pack)]
                      + [dict(r, is_movie=False) for r in self._unpack(_tvs_pack)])
        remote_recs = ([dict(r, is_movie=True) for r in self._unpack(_mov_pack_dbx)]
                       + [dict(r, is_movie=False) for r in self._unpack(_tvs_pack_dbx)])

        mov_items = self._getmovies(extreserve=900)
        tvs_items = self._gettvshows(extreserve=600)
        # The local side is the library, not only the file.  What the user marks
        # as watched in the Kodi UI changes the DB and nothing else, and the
        # merge only unions the keys that are already in the two documents: a
        # state the library holds, or an episode the library has and the file
        # does not, never entered the document, so it was never uploaded and
        # never reached the other boxes.  The scan joins the local side with the
        # flag rule: it can add a record and raise a flag, and it lowers a flag
        # only for the records that are this box's own memory of a row (see
        # _flag_rule), so a record that came from another box is not overwritten
        # by this box's local view.  The same rule has to hold in the merge with
        # the shared document, otherwise the document puts the flag back and the
        # action taken here never travels.
        scan = ([dict(r, is_movie=True) for r in mov_items]
                + [dict(r, is_movie=False) for r in tvs_items])
        markers = self._scan_markers(scan)
        owner = (self.addon_uid, markers)
        watch_started = time.time()
        changes = self._local_watch_changes(scan, markers)
        local_side, _, _ = self.merge_watched(
            local_recs, scan, self._flag_rule(markers, True, changes), owner)

        merged, _, changed_remote = self.merge_watched(
            local_side, remote_recs, self._flag_rule(markers, False), owner)
        merged_mov = [r for r in merged if r.get('is_movie', False)]
        merged_tvs = [r for r in merged if not r.get('is_movie', False)]

        # What has to be written is decided against the library, not against
        # the local file.  A box that lost its flags in the library is
        # perfectly self-consistent as a file: the merge reports "nothing
        # changed", the apply list is empty, and the library is never brought
        # back to what the file remembers - which is what the owner sees in
        # Kodi.  A record is applied when the library holds a different state
        # for it; a record the library does not have is not a difference, there
        # is no row to write, and a record the scan brought in is the state the
        # library already holds, so writing it would commit a row for nothing.
        local_idx = self._identity_index(local_recs)
        mov_index, mov_sem = self._identity_index(mov_items, True), self._sem_index(mov_items)
        tvs_index, tvs_sem = self._identity_index(tvs_items, False), self._sem_index(tvs_items)
        # An empty scan is not "nothing to do" when the document holds records
        # for that side.  A command Kodi cannot parse answers exactly like an
        # empty library, and the run then says "statuses are actual" instead of
        # the repair it did not do - so the empty scan is named in the log.
        self._warn_empty_scan('movies', mov_items, merged_mov)
        self._warn_empty_scan('episodes', tvs_items, merged_tvs)

        apply_mov = [r for r in merged_mov if self._differs_from_library(r, mov_index, mov_sem)]
        apply_tvs = [r for r in merged_tvs if self._differs_from_library(r, tvs_index, tvs_sem)]

        # The file can still be behind even when the merge reports nothing: the
        # scan brought the library into the merge, so the merged state can be
        # ahead of the file without either side changing.  The document is what
        # the other boxes read, so the file is brought to it as well.
        document_changed = any(self._watched_differs(r, local_idx) for r in merged)

        if not apply_mov and not apply_tvs and not document_changed and not changed_remote:
            self._save_watch_base(merged, markers)
            import resources.lib.services.watch_events as watch_events
            watch_events.prune(watch_started)
            DOS.delf(self.inf_f_path_tmp)
            self._nosync_progress_steps()
            return STYPE_NO_SYNC
        self._progress_step(self.prog_msgs[11])
        self._calc_progress_steps(len(apply_mov) + len(apply_tvs))
        if apply_mov and not self._set_info(apply_mov, is_movie=True, skip_equal=True,
                                            index=mov_index, sem=mov_sem):
            DOS.delf(self.inf_f_path_tmp)
            return -1
        if apply_tvs and not self._set_info(apply_tvs, is_movie=False, skip_equal=True,
                                            index=tvs_index, sem=tvs_sem):
            DOS.delf(self.inf_f_path_tmp)
            return -1
        self._write_watched_packs(merged_mov, merged_tvs)
        self._save_watch_base(merged, markers)
        import resources.lib.services.watch_events as watch_events
        watch_events.prune(watch_started)
        if changed_remote:
            self._progress_step(self.prog_msgs[12], blank=True)
            self._send_watched_file()
        DOS.delf(self.inf_f_path_tmp)
        self._calc_progress_steps(2, 0)
        return STYPE_MERGED

    @staticmethod
    def _watched_key(rec: dict) -> tuple:
        return _watch_state(rec)

    @staticmethod
    def _resume_key(rec: dict) -> tuple:
        """The resume part of a state - the half that can be equal while the
        playcount is not, and that needs no write when it is.

        At RESUME_PRECISION, for the same reason `_watch_state` compares it
        there: a write for a sub-millisecond difference is a write for nothing.

        The raw resume is read here even for a watched record: the write decision
        has to see a bookmark the library still holds, so that it can be cleared
        (see `_differs_from_library`).
        """
        return (_resume_round(rec.get('position', 0.0)),
                _resume_round(rec.get('total', 0.0)))

    def _identity_index(self, items: list, is_movie: bool = False) -> dict:
        """One pass over the items: canonical identity -> item.

        Comparing every record with every item recomputes the key of each item
        for every record: 100K x 100K keys, 13.7 ms per record - 23 minutes for
        a full pass on a desktop and 60-100 minutes on a weak ARM box.  One
        pass is 36 ms.
        """
        index = {}
        for item in items:
            key = _ws_id(item.get('file'), item.get('is_movie', is_movie))
            if key not in index:
                index[key] = item
        return index

    def _sem_index(self, items: list) -> dict:
        """The rows the path identity cannot find, keyed by their semantics.

        Only a row whose name is a provider URL gets a semantic key when it is
        read, so this index holds those rows and nothing else.
        """
        sem = {}
        for item in items:
            key = item.get('sem')
            if key and key not in sem:
                sem[key] = item
        return sem

    def _identity_lookup(self, file: Any, index: dict, sem: dict | None,
                         is_movie: bool) -> dict | None:
        """The library row of a record, fast path first.

        The keys as they arrive are already canonical in most cases, so the
        dictionary is probed with the string that came in and the canonical
        form is computed only on a miss.  `is None` is the test: a truthiness
        test would treat an id of 0 as a miss.
        """
        raw = _ws_key(file)
        hit = index.get(raw)
        if hit is None:
            hit = index.get(_ws_id(file, is_movie))
        if hit is None and sem:
            sem_key = _ws_semantic_name(file, is_movie)
            if sem_key:
                hit = sem.get(sem_key)
        return hit

    def _warn_empty_scan(self, side: str, items: list, recs: list) -> None:
        """Name a scan that answered nothing when there was something to check.

        Kodi answers an unparseable command with an error the caller reads as an
        empty library, so a run that repaired nothing looks like a run that had
        nothing to repair, and the user is told the statuses are actual.
        """
        if items or not recs:
            return
        cmd = self.cmd_mov if side == 'movies' else self.cmd_tvs_tvs
        try:
            value = json.loads(xbmc.executeJSONRPC(cmd))
        except (ValueError, TypeError):
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync] {side}: the answer to the scan '
                f'could not be read, the {len(recs)} records were not checked',
                xbmc.LOGWARNING,
            )
            return
        if isinstance(value, dict) and 'error' in value:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync] {side}: the scan command was '
                f'rejected ({value["error"]}), the {len(recs)} records were not '
                f'checked against the library',
                xbmc.LOGWARNING,
            )
            return
        # An empty result with no error is not a fault: this box has no rows for
        # these records, so there is nothing to write and the run is honest.
        # Box 3 logged this as a failure every run for 10 days while its movie
        # library held 0 rows (MyVideos131.db: 73 shows, 1588 episodes, 0 movies).
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}][sync] {side}: the library holds no rows for '
            f'the {len(recs)} records of the document, nothing to write here',
            xbmc.LOGINFO,
        )

    def _needs_write(self, hit: dict, rec: dict) -> bool:
        """Whether this library row has to be written for this record.

        One rule for both callers - the apply list and the write loop - so the
        decision cannot disagree with the write.  Both sides are read through
        `_watch_normal`, so "watched" and "a resume" mean what Kodi means by
        them, not just what the playcount says.
        """
        want = _watch_normal(rec)
        have = _watch_normal(hit)
        if have['watched'] and not want['watched']:
            # A record that names the row it was written about is that box's own
            # state of a real row: a lower in it is an unmark the user made
            # there, and it has to travel (the rule that orders it against this
            # box's own change is in `_flag_rule`).  A record without the writer
            # and the row marker (legacy, or one whose row was rebuilt) proves
            # nothing, and the one-sided rule stays: it does not un-watch.
            if not _named(rec):
                return False
        if (hit.get('position', 0.0)
                and _is_no_resume(hit.get('position', 0.0), hit.get('total', 0.0))):
            # A bookmark Kodi would not keep, still sitting on the row: a
            # leftover that makes the row look unfinished.  Clear it once.
            return True
        return not _states_equal(_watch_state(have), _watch_state(want))

    def _differs_from_library(self, rec: dict, index: dict, sem: dict | None) -> bool:
        """Whether the library holds a different state for this record.

        A record the library does not have is not a difference - there is no
        row to write.  This is the repair the file comparison could never do:
        a box that lost its flags in the library is perfectly self-consistent
        as a file, so the merge reports "nothing changed" and the library is
        never brought back to what the file remembers.
        """
        old = self._identity_lookup(rec.get('file'), index, sem, rec.get('is_movie', False))
        if old is None:
            return False
        return self._needs_write(old, rec)

    def _watched_differs(self, rec: dict, recs) -> bool:
        """recs is the identity index built by _identity_index, or a plain list."""
        identity = _ws_id(rec.get('file'), rec.get('is_movie', False))
        if isinstance(recs, dict):
            old = recs.get(identity)
        else:
            old = None
            for item in recs:
                if _ws_id(item.get('file'), item.get('is_movie', rec.get('is_movie', False))) == identity:
                    old = item
                    break
        if old is None:
            return True
        return not _states_equal(self._watched_key(old), self._watched_key(rec))

    @staticmethod
    def _scan_markers(scan: list) -> dict:
        """identity -> dateadded of this box's row, from the scan."""
        return {_ws_id(r.get('file'), r.get('is_movie', False)): r.get('added', 0.0)
                for r in scan}

    def _load_watch_base(self) -> dict:
        """This box's memory of the watched state it saw on the last run.

        Shape: identity -> [watched, dateadded of the row].  A missing or
        unreadable file is an empty baseline: the run then reports no local
        changes and only records the state - the conservative direction.
        """
        if self._watch_base_cache is not None:
            return self._watch_base_cache
        base = {}
        try:
            raw = DOS.file2(self.inf_base_path, f_type=FRead)
            if isinstance(raw, str) and raw:
                data = json.loads(raw)
                if isinstance(data, dict):
                    base = data
        except Exception as error:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync] watch baseline unreadable: [{error}]',
                xbmc.LOGWARNING,
            )
        self._watch_base_cache = base
        return base

    def _baseline_changes(self, scan: list, markers: dict) -> set:
        """Identities whose flag changed on THIS box since the last run.

        The baseline names the row it saw (dateadded).  A different flag on the
        SAME row is a click in the Kodi UI - that is the observation an unmark
        has, and it is what lets the change travel to every box.  A rebuilt
        library recreates its rows, so dateadded changes and nothing is
        reported: that guard is what keeps a rescan from clearing every
        checkmark everywhere.

        This is the FALLBACK: the service hears every click as it happens
        (`watch_events`), so the diff only covers the changes made while the
        service was not running.
        """
        base = self._load_watch_base()
        changed = set()
        for rec in scan:
            ident = _ws_id(rec.get('file'), rec.get('is_movie', False))
            item = base.get(ident)
            if not isinstance(item, (list, tuple)) or len(item) != 2:
                continue
            try:
                was_watched = int(item[0])
                was_added = float(item[1])
            except (TypeError, ValueError):
                continue
            marker = float(markers.get(ident, 0.0) or 0.0)
            if not marker or marker != was_added:
                continue
            if bool(was_watched) != bool(rec.get('watched')):
                changed.add(ident)
        return changed

    def _local_watch_changes(self, scan: list, markers: dict) -> dict:
        """identity -> the moment the change was seen, for every change here.

        The exact time comes from Kodi's own announcement (`watch_events`); a
        change the service did not hear (it was stopped) is dated now by the
        baseline diff.  A pending observation is only trusted when it is about
        the SAME row (its dateadded is this box's row marker) and its flag is
        the one the library holds now - the row may have been changed again.
        """
        import resources.lib.services.watch_events as watch_events

        stamps = {}
        index = {_ws_id(r.get('file'), r.get('is_movie', False)): r for r in scan}
        for entry in watch_events.load_pending():
            ident = entry.get('file')
            rec = index.get(ident)
            if rec is None:
                continue
            marker = float(markers.get(ident, 0.0) or 0.0)
            try:
                added = float(entry.get('added') or 0.0)
                stamp = float(entry.get('ts') or 0.0)
            except (TypeError, ValueError):
                continue
            if not marker or marker != added or not stamp:
                continue
            if bool(entry.get('watched')) != bool(rec.get('watched')):
                continue
            stamps[ident] = stamp
        now = time.time()
        for ident in self._baseline_changes(scan, markers):
            stamps.setdefault(ident, now)
        return stamps

    def _save_watch_base(self, merged: list, markers: dict) -> None:
        """Remember the state this run leaves behind, for the next comparison."""
        base = {}
        for rec in merged:
            ident = _ws_id(rec.get('file'), rec.get('is_movie', False))
            if not ident:
                continue
            base[ident] = [int(bool(rec.get('watched'))),
                           float(markers.get(ident, 0.0) or 0.0)]
        if base == self._watch_base_cache:
            return
        try:
            if DOS.file2(self.inf_base_path,
                         json.dumps(base, separators=(',', ':')),
                         f_type=FWrite, f_rew=True) == -1:
                raise OSError('write failed')
        except Exception as error:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync] watch baseline write failed: [{error}]',
                xbmc.LOGWARNING,
            )
            return
        self._watch_base_cache = base

    def _flag_rule(self, markers: dict, document_is_local: bool,
                   changes: dict | None = None):
        """The flag rule for a merge where one side is this box's own library.

        markers maps identity -> dateadded of this box's row.  A document record
        is this box's memory only when this box wrote it (uid) and the row it was
        written about is still the same row (its marker is this box's row marker);
        a record with another uid belongs to the box that wrote it, and this box
        cannot lower its flag.

        `changes` maps identity -> the moment this box saw its flag change (see
        `_local_watch_changes`).  That moment is the one clock an unmark has, and
        it is what makes a click travel in BOTH directions regardless of which
        box wrote the record: the row is the same row (the baseline or the
        announcement says so), so the user acted here, and the record is stamped
        with that moment in the join with this box's own copy.

        The rule replaces the flag comparison only - the stamp tie is untouched.

        Two things make an UNMARK travel, and both are here:

        * The moment a change was SEEN is the only clock an unmark has.  Kodi
          keeps no modified column, and lastplayed is the time of the play, not
          of the unmark, so when this box sees its own row change it stamps the
          record with now - that is what orders the change against the other
          boxes.
        * A record that names its row (`uid` + `dateadded`, see `_named`) carries
          that moment, so in the join with the shared document the later stamp
          wins in BOTH directions: a lower made on another box has to land here,
          and a re-watch made here has to land there.  A record without the
          names cannot prove either, and the old one-sided rule ("watched
          beats unwatched") stays for it.
        """
        uid = self.addon_uid

        def rule(local: dict, remote: dict) -> dict:
            document, own = (local, remote) if document_is_local else (remote, local)
            ident = _ws_id(document.get('file'), document.get('is_movie', False))
            marker = markers.get(ident, 0.0)
            if document_is_local and changes:
                stamp = changes.get(ident)
                if stamp and bool(own.get('watched')) != bool(document.get('watched')):
                    # the moment this box saw the flag change: the user acted
                    # here, so this state is the newest one whatever box wrote
                    # the record the merge is comparing against
                    own['ts'] = stamp
                    return own
            if document.get('uid') == uid and marker \
                    and document.get('added', 0.0) == marker:
                # the record is this box's memory of this box's row: the row is
                # the current state, whatever the record says
                if bool(own.get('watched')) != bool(document.get('watched')):
                    # the change was seen here and now: the observation is the
                    # only clock an unmark has (see the docstring)
                    own['ts'] = time.time()
                return own
            if _named(document) and _named(own):
                doc_ts, own_ts = _stamp_of(document), _stamp_of(own)
                if doc_ts != own_ts:
                    if doc_ts > own_ts:
                        # the other box saw its row later than this box saw its
                        # own: take the state, keep this box's row identity so
                        # the next change here starts from a record this box owns
                        return dict(own,
                                    watched=document.get('watched', 0),
                                    position=document.get('position', 0.0),
                                    total=document.get('total', 0.0),
                                    ts=doc_ts)
                    return own
            return local if local.get('watched') else remote
        return rule

    @staticmethod
    def _pick_watched(a: dict, b: dict, flag_rule=None) -> dict:
        if bool(a.get('watched')) != bool(b.get('watched')):
            if flag_rule is not None:
                return flag_rule(a, b)
            return a if a.get('watched') else b
        if a.get('ts', 0.0) != b.get('ts', 0.0):
            return a if a.get('ts', 0.0) > b.get('ts', 0.0) else b
        if a.get('position', 0.0) != b.get('position', 0.0):
            return a if a.get('position', 0.0) > b.get('position', 0.0) else b
        # The tie-breaks must not depend on WHICH side is local: the bool() test
        # above folds "has a count" and "has no count" into two groups, and then
        # each box would keep its own record and upload it forever - the merge
        # would ping-pong instead of settling.  Below the groups the counts are
        # compared as numbers, which is an arbitrary but stable choice.
        if a.get('watched', 0) != b.get('watched', 0):
            return a if a.get('watched', 0) < b.get('watched', 0) else b
        if a.get('total', 0.0) != b.get('total', 0.0):
            return a if a.get('total', 0.0) > b.get('total', 0.0) else b
        return a

    @staticmethod
    def _index_watched(local_recs: list, remote_recs: list) -> tuple[list, dict]:
        """Grouped by canonical identity, not by the spelling it arrived in.

        Two boxes can write the same episode with two spellings (case, Unicode
        form, the depth of the path), and the merge would then keep both as two
        records forever.  Grouping by identity makes one record per episode, and
        the record is stored with the canonical spelling, so the shared file
        converges instead of growing.  The spelling written by
        put_changes_record stays as _ws_key gives it - the document contract
        pins that.
        """
        order = []
        box: dict = {}
        for rec in local_recs:
            key = _ws_id(rec.get('file'), rec.get('is_movie', False))
            if key not in box:
                order.append(key)
            box.setdefault(key, {})['local'] = dict(rec, file=key)
        for rec in remote_recs:
            key = _ws_id(rec.get('file'), rec.get('is_movie', False))
            if key not in box:
                order.append(key)
            box.setdefault(key, {})['remote'] = dict(rec, file=key)
        return order, box

    @staticmethod
    def merge_watched(local_recs: list, remote_recs: list, flag_rule=None,
                      owner=None) -> tuple[list, bool, bool]:
        """Per-key watched merge. watched=1 wins over 0; same flag ->
        later ts wins (put_changes_record stamps real watches, the scan stamps
        only rows it really played and defers with 0.0 for the rest); ts tie ->
        larger position, then the smaller watched value, then the larger total
        (all three tie-breaks are content, not side: a side tie-break ping-pongs
        between the boxes).  The watched field is a COUNT of plays, so "smaller"
        is not a more complete state - it is just the smaller count.  The choice
        is arbitrary, and what matters is that both boxes make the same one: a
        tie-break that depends on which side the record came from makes every run
        write the document again.
        flag_rule replaces the flag comparison for a merge where one side is this
        box's own library state - see _flag_rule.
        owner is (uid, markers) of this box: the marker names the row as the box
        that wrote the record saw it, so when both sides are this box's records
        they are the same row and the marker the merge did not pick is kept - it
        is metadata, not state, and keeping it decides nothing.
        Returns (merged, changed_vs_local, changed_vs_remote); comparison
        is semantic (watched/position/total) - Kodi ids are box-local.
        The count and the resume are two facts, not one state: a counted record
        can still hold a bookmark (11 rows in the real library), so both travel
        and both are compared."""
        def sem(rec):
            return _watch_state(rec)

        order, box = DbxSync._index_watched(local_recs, remote_recs)
        merged = []
        changed_local = False
        changed_remote = False
        for file in order:
            sides = box[file]
            if 'local' in sides and 'remote' in sides:
                winner = DbxSync._pick_watched(sides['local'], sides['remote'], flag_rule)
                merged_rec = dict(winner)
                if owner is not None:
                    uid, markers = owner
                    marker = markers.get(file, 0.0)
                    if marker and merged_rec.get('uid') == uid and not merged_rec.get('added'):
                        other = sides['remote'] if winner is sides['local'] else sides['local']
                        if other.get('uid') == uid and other.get('added') == marker:
                            merged_rec['added'] = marker
                if 'local' in sides:
                    merged_rec['id'] = sides['local'].get('id', -1)
                merged.append(merged_rec)
                if not _states_equal(sem(merged_rec), sem(sides['local'])):
                    changed_local = True
                if not _states_equal(sem(merged_rec), sem(sides['remote'])):
                    changed_remote = True
            elif 'local' in sides:
                merged.append(sides['local'])
                changed_remote = True
            else:
                merged.append(sides['remote'])
                changed_local = True
        return merged, changed_local, changed_remote

    def _watch_document(self, stamp: str, movies: list, episodes: list) -> str:
        # The document is what the other boxes read, so it holds the state this
        # box can actually write: the count and the resume, which Kodi can hold at
        # the same time.  The resume is stored at RESUME_PRECISION so the file
        # does not carry a double nobody else can reproduce.
        def _stored(item: dict) -> dict:
            # What Kodi would hold for this record (see _watch_normal): the
            # document is what the other boxes apply, so the rule has to leave
            # here, not only be applied on the way in.
            normal = _watch_normal(item)
            return dict(normal, file=_ws_key(item.get('file')))

        return persistence.encode_document('WATCHSYNC', 1, {
            'stamp': str(stamp),
            'movies': [_stored(item) for item in movies],
            'episodes': [_stored(item) for item in episodes],
        })

    def _write_watched_packs(self, merged_mov: list, merged_tvs: list) -> None:
        packed = self._watch_document(time.time(), merged_mov, merged_tvs)
        if DOS.file2(self.inf_f_path, packed, f_type=FWrite, f_rew=True) == -1:
            raise OSError('watchsync write failed')

    def _put_changes_record(self, file: str, watched: int, position: float, total: float, is_movie: bool) -> None:
        def _ch_record(file, watched, position, total, vlist):
            key = _ws_key(file)
            # Exact identity, not a suffix test. A movie key of one segment
            # ("a.strm") is a suffix of a TV record ("show/a.strm"), so the
            # stamp landed on the wrong row and carried its box-local id into
            # the shared document. The key written stays as _ws_key gives it:
            # that is the spelling of this box, the document contract is pinned
            # by tests, and the comparison tier is what joins the spellings.
            identity = _ws_id(file, is_movie)
            Id = -1
            added = 0.0
            for itm in vlist:
                if _ws_id(itm['file'], is_movie) == identity:
                    Id = itm['id']
                    # The marker names the row as the box that WROTE the record
                    # saw it, so it may be carried only when this box wrote that
                    # record.  A foreign marker would make this box's write look
                    # like the other box's memory, and the flag rule would then
                    # let this box lower a state it did not take.
                    if itm.get('uid') == self.addon_uid:
                        added = itm.get('added', 0.0)
                    vlist.remove(itm)
                    break

            record = {'id': Id, 'file': key, 'watched': watched,
                      'position': position, 'total': total,
                      'ts': time.time(), 'uid': self.addon_uid}
            if added:
                record['added'] = added
            vlist.append(record)
            return vlist

        _sync_info, _mov_pack, _tvs_pack = self._get_unpacked(self.inf_f_path)

        tmp_list = self._unpack(_mov_pack if is_movie else _tvs_pack)
        tmp_list = _ch_record(file.replace(self.vdb_sync_loacal_dir, Empty), watched, position, total, tmp_list)
        if is_movie: _mov_pack = self._pack(tmp_list)
        else: _tvs_pack = self._pack(tmp_list)

        _sync_info = str(time.time())
        packed = self._watch_document(
            _sync_info,
            self._unpack(_mov_pack),
            self._unpack(_tvs_pack),
        )
        if DOS.file2(self.inf_f_path, packed, f_type=FWrite, f_rew=True) == -1:
            raise OSError('watchsync record write failed')

    @_serialized
    def put_changes_record(self, file: str, watched: int, position: float, total: float, is_movie: bool):
        token = 'watch-%s-%d-%d' % (
            self.addon_uid, int(time.time()), randbelow(1 << 30))
        if not self._acquire_watch_lock(token):
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync] watch record lock is busy',
                xbmc.LOGWARNING,
            )
            return False
        try:
            self._put_changes_record(file, watched, position, total, is_movie)
        finally:
            self._release_watch_lock()

    def _pack(self, info_list: list) -> str:
        return persistence.encode_document('WATCH_RECORDS', 1, {
            'rows': [dict(item) for item in info_list],
        })

    def _create_watched_info(self, standalone_progress: bool = False) -> None:
        movies_list = self._getmovies(standalone_progress, extreserve=600)
        tvshows_list = self._gettvshows(standalone_progress, extreserve=100)

        # The scan merges into the file instead of replacing it. A rebuild
        # writes only what THIS box has, so two things disappear: the records
        # of the shows that live on the other box, and every record stamped by
        # put_changes_record - in a real file 1799 of 1817 records carry ts=0
        # (they are snapshots), so the stamped ones are exactly what a rebuild
        # destroys. Merging with the same rule the sync uses (watched wins,
        # later ts wins) can add records but never forget them, and a box that
        # has nothing local keeps everything the file remembers.  The scan now
        # carries the play stamp of its own row, so a row this box really played
        # is evidence, and a row Kodi only stamped at add time still defers.
        # The scan joins with the flag rule of the sync: it lowers a flag only for
        # the records that are this box's own memory of a row, so a record that
        # arrived from another box keeps the memory of the box that wrote it.
        _sync_info, _mov_pack, _tvs_pack = self._get_unpacked(self.inf_f_path)
        existing = ([dict(r, is_movie=True) for r in self._unpack(_mov_pack)]
                    + [dict(r, is_movie=False) for r in self._unpack(_tvs_pack)])
        scan = ([dict(r, is_movie=True) for r in movies_list]
                + [dict(r, is_movie=False) for r in tvshows_list])
        if existing:
            markers = self._scan_markers(scan)
            merged, _cl, _cr = self.merge_watched(
                existing, scan, self._flag_rule(markers, True),
                (self.addon_uid, markers))
        else:
            merged = scan
        merged_mov = [r for r in merged if r.get('is_movie', False)]
        merged_tvs = [r for r in merged if not r.get('is_movie', False)]

        _sync_info = str(time.time())
        packed = self._watch_document(_sync_info, merged_mov, merged_tvs)

        if DOS.file(self.inff_name, self.vdb_sync_loacal_dir, packed, f_type=FWrite, f_rew=True) == -1:
            raise OSError('watchsync snapshot write failed')

    @_serialized
    def create_watched_info(self, standalone_progress: bool = False):
        token = 'watch-create-%s-%d-%d' % (
            self.addon_uid, int(time.time()), randbelow(1 << 30))
        if not self._acquire_watch_lock(token):
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync] watch snapshot lock is busy',
                xbmc.LOGWARNING,
            )
            return False
        try:
            self._create_watched_info(standalone_progress)
        finally:
            self._release_watch_lock()

    def _set_watched_info(self) -> None:
        _sync_info, _mov_pack, _tvs_pack = self._get_unpacked(self.inf_f_path)
        self._set_unpacked(_mov_pack, _tvs_pack)

    def _watch_download_force(self) -> None:
        self._progress_step(self.prog_msgs[11])
        ### Delete local tmp WS file ...
        if DOS.delf(self.inf_f_path_tmp) is False and DOS.exists(self.inf_f_path_tmp):
            raise OSError('watch staging cleanup failed')
        ### Get tmp WS from DBX ...
        try:
            self.dbx.get_file(self.inf_dbx, self.inf_f_path_tmp)
        except Exception:
            if DOS.exists(self.inf_f_path_tmp):
                DOS.delf(self.inf_f_path_tmp)
            raise
        ### Exit if no tmp(DBX) WS file ...
        if not DOS.exists(self.inf_f_path_tmp):
            return

        live = self.inf_f_path
        backup = live + '.restore-old'
        had_old = DOS.exists(live)
        if had_old and not DOS.rename(live, backup):
            raise OSError('watch file backup failed')
        try:
            if not DOS.rename(self.inf_f_path_tmp, live):
                raise OSError('watch file publication failed')
            ### Parse only after publication; a malformed remote document
            ### rolls the previous local file back instead of leaving a
            ### half-accepted state.
            self._set_watched_info()
        except Exception:
            if DOS.exists(live):
                DOS.delf(live)
            if had_old and DOS.exists(backup) and not DOS.rename(backup, live):
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}][sync] watch rollback failed: [{backup}]',
                    xbmc.LOGWARNING,
                )
            if DOS.exists(self.inf_f_path_tmp):
                DOS.delf(self.inf_f_path_tmp)
            raise
        if had_old and DOS.exists(backup) and not DOS.delf(backup):
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync] stale watch backup left: [{backup}]',
                xbmc.LOGWARNING,
            )
        ## Calc progress final steps (2) ...
        self._calc_progress_steps(2, 0)

    def _send_watched_file(self) -> None:
        ### Delete DBX WS file ...
        if self.dbx.delete(self.inf_dbx) is False:
            raise OSError('remote watch file cleanup failed')
        ### Send local WS file to DBX ...
        self.dbx.send_file(self.inf_f_path, self.inf_dbx)
        # the copy the next run reads instead of the 496 KB download; the
        # revision is read back, so a failed upload leaves the old one
        self._store_copy_file(WATCH_COPY, self._file_revision(self.inf_dbx),
                              self.inf_f_path)

    def _watch_upload_force(self) -> None:
        ### Create WS file ... 
        self._create_watched_info()
        ## Calc progress steps (2) ...
        self._calc_progress_steps(2)
        self._progress_step(self.prog_msgs[12], blank=True)
        ## Send Watched Info file ...
        self._send_watched_file()
        ## Calc progress final steps (2) ...
        self._calc_progress_steps(2, 0)

    @_serialized
    def send_watched_info(self) -> int:
        self._set_progress()
        connected = False
        lock_acquired = False
        try:
            connected = self._connect()
            if not connected:
                return -1
            if not self._sync_lock():
                return -2
            lock_acquired = True
            self._calc_progress_steps(4)
            self._progress_step(self.prog_msgs[12], blank=True)
            self._send_watched_file()
            return 0
        finally:
            if connected:
                self._disconnect(stay_locked=not lock_acquired)
            else:
                self._cleanup_transport()

    def _get_unpacked(self, info_file: str) -> tuple[str, str, str]:
        packed = DOS.file2(info_file, f_type=FRead)
        if isinstance(packed, int): return Empty, Empty, Empty
        if persistence.has_document_header(packed):
            decoded = persistence.decode_document(packed, 'WATCHSYNC', frozenset((1,)))
            payload = decoded[1] if decoded is not None else None
            if (not isinstance(payload, dict)
                    or not isinstance(payload.get('stamp'), str)
                    or not payload['stamp']
                    or not isinstance(payload.get('movies'), list)
                    or not isinstance(payload.get('episodes'), list)):
                raise persistence.PersistenceFormatError('WATCHSYNC payload is invalid')
            return payload['stamp'], self._pack(payload['movies']), self._pack(payload['episodes'])
        # an empty/truncated sync file must not ValueError here and crash the
        # whole sync action: degrade to empty parts
        try:
            _sync_info, _mov_pack, _tvs_pack = packed.split(self.separator_ws3)
        except ValueError:
            return Empty, Empty, Empty
        import resources.lib.common as common
        payload = common._parse_legacy_watchsync(
            packed, self.separator_ws1, self.separator_ws2,
            self.separator_ws3 + NewLine)
        if payload:
            common.convert_state(
                'WATCHSYNC', 1, payload,
                os.path.basename(info_file), os.path.dirname(info_file))
            return _sync_info, self._pack(payload['movies']), self._pack(payload['episodes'])
        return _sync_info, _mov_pack, _tvs_pack

    def _set_unpacked(self, _mov_pack: str, _tvs_pack: str) -> None:
        movies_list = self._unpack(_mov_pack)
        tvshows_list = self._unpack(_tvs_pack)

        if not self._set_info(movies_list, is_movie=True):
            raise OSError('Kodi movie watched-state update failed')
        if not self._set_info(tvshows_list, is_movie=False):
            raise OSError('Kodi episode watched-state update failed')

    def _unpack(self, packed: str) -> list:
        tmp_list = []
        if persistence.has_document_header(packed):
            decoded = persistence.decode_document(packed, 'WATCH_RECORDS', frozenset((1,)))
            payload = decoded[1] if decoded is not None else None
            if not isinstance(payload, dict) or not isinstance(payload.get('rows'), list):
                raise persistence.PersistenceFormatError('WATCH_RECORDS payload is invalid')
            for row in payload['rows']:
                # Same contract as the legacy branch below: a record this
                # build cannot use is skipped, never fatal.  Raising here
                # took the whole sync action down over data the legacy form
                # shrugged off in one line.
                if not isinstance(row, dict):
                    continue
                try:
                    rec_id = row['id']
                    watched = row['watched']
                    position = row['position']
                    total = row['total']
                    stamp = row.get('ts', 0.0)
                    added = row.get('added', 0.0)
                    if (isinstance(rec_id, bool) or not isinstance(rec_id, int)
                            or not isinstance(row['file'], str)
                            or not row['file'] or isinstance(watched, bool)
                            # playCount is a COUNT of plays, not a state enum:
                            # a real library holds 2, 3 and 4 as well as 0/1,
                            # and those rows do not behave like "partially
                            # watched" (3 and 4 carry no bookmark).  Any count
                            # is accepted, including one above 4: a count grows
                            # past the highest value this box has seen.
                            or not isinstance(watched, int) or watched < 0
                            or isinstance(position, bool)
                            or isinstance(total, bool)
                            or isinstance(stamp, bool)
                            or isinstance(added, bool)
                            or not isinstance(position, (int, float))
                            or not isinstance(total, (int, float))
                            or not isinstance(stamp, (int, float))
                            or not isinstance(added, (int, float))
                            or not math.isfinite(float(position))
                            or not math.isfinite(float(total))
                            or not math.isfinite(float(stamp))
                            or not math.isfinite(float(added))
                            or position < 0 or total < 0 or added < 0):
                        continue
                except (KeyError, TypeError, ValueError, OverflowError):
                    continue
                record = {
                    'id': rec_id, 'file': row['file'],
                    'watched': watched, 'position': float(position),
                    'total': float(total), 'ts': float(stamp),
                }
                # added is what tells a row this box wrote the record about from
                # a row it only received; a record written before the field
                # existed stays without it and cannot be lowered.
                if 'added' in row:
                    record['added'] = float(added)
                # uid is the box that wrote the record.  Without it the merge
                # cannot tell whose action the state is, so the record cannot be
                # lowered by anyone but the box that wrote it.
                if isinstance(row.get('uid'), str) and row['uid']:
                    record['uid'] = row['uid']
                tmp_list.append(record)
            return tmp_list
        # skip records with a wrong field count (a corrupt or
        # foreign-format file must not crash the sync action)
        for rec in packed.split(self.separator_ws2):
            fields = rec.split(self.separator_ws1)
            # 5-field legacy records (no ts) merge with ts 0.0 and defer
            # to any real timestamp; anything else is foreign/corrupt
            if len(fields) == 5:
                fields.append('0.0')
            if len(fields) != 6: continue
            rec_id, file, watched, position, total, ts = fields
            try:
                tmp_list.append({
                    'id': int(rec_id), 'file': file,
                    'watched': int(watched),
                    'position': float(position),
                    'total': float(total),
                    'ts': float(ts),
                })
            except ValueError:
                continue
        return tmp_list

    def _set_info(self, info_list: list, is_movie: bool, skip_equal: bool = False,
                  index: dict | None = None, sem: dict | None = None) -> bool:
        def _set_resume(Id, watched, position, total, is_movie,
                        write_resume: bool = True,
                        write_count: bool = True) -> bool:
            if is_movie: cmd = self.cmd_set_mov; cmd2 = self.cmd_set_movw
            else: cmd = self.cmd_set_tvs; cmd2 = self.cmd_set_tvsw

            if write_count:
                # The count is written as the count. Writing 1 for a record that
                # holds 2 makes the library disagree with the document by one, and
                # every next run sees that difference and commits the row again -
                # the same non-convergence the semantic layer exists to stop.
                # Zero is written too: that is how a checkmark is removed (see
                # the loop below - `write_count` is true for a lower).
                if not _execute_mutation(cmd2 % (str(Id), str(watched))):
                    return False

            if not write_resume:
                # The record came here for the playcount. Writing a resume the
                # library already holds is a second commit of the same row for
                # nothing, and every commit makes Kodi announce
                # VideoLibrary.OnUpdate: the windows the user is looking at are
                # redrawn for that announcement, which he sees as the tiles
                # blinking.  Most watched rows hold no bookmark at all, so that
                # write would change nothing and double the announcements.
                return True

            return _execute_mutation(cmd % (str(Id), _resume_text(position),
                                            _resume_text(total)))

        if index is None:
            if is_movie:
                vids_list = self._getmovies(extreserve=900)
                self._calc_progress_steps(len(vids_list), 800)
            else:
                vids_list = self._gettvshows(extreserve=600)
                self._calc_progress_steps(len(vids_list), 100)
            index = self._identity_index(vids_list, is_movie)
            sem = self._sem_index(vids_list)

        self._progress_step(self.prog_msgs[19], blank=True)

        # One step per show, the way the update check steps. The records come in
        # the order of the scan, so a show is a run of neighbours: the bar moves
        # by the records of the show and the screen is redrawn once for the show,
        # not once for every record. The budget is the same - the counts add up
        # to the records, so the bar still reaches 100% at the end.
        show = None
        pending = 0
        for itm in info_list:
            itm = _watch_normal(itm)
            name = _ws_dir(itm['file'])
            if show is not None and name != show:
                self._progress_step(count=pending)
                pending = 0
            show = name
            pending += 1

            hit = self._identity_lookup(itm['file'], index, sem, is_movie)
            if hit is None:
                continue  # no row for this record in this box's library
            if skip_equal and not self._needs_write(hit, itm):
                continue  # the library already holds this state
            rec_id = int(hit['id'])
            started = time.monotonic()
            # A record that takes the checkmark away from the row is an unmark
            # the user made on another box: the count goes out as 0, and the
            # bookmark is cleared with it - a leftover bookmark at 97% reads as
            # "watched" again on the next scan (see `_reached_watched`) and the
            # checkmark would come back.
            lowered = bool(hit.get('watched')) and not itm.get('watched')
            # The count is written for a watched record (as it always was) and
            # for a lower - zero is the removal; for an unwatched record that
            # only changed its bookmark the count is already right and a write
            # would be one more OnUpdate announcement for nothing.
            write_count = (not skip_equal) or bool(itm['watched']) or lowered
            # The playcount is what the record came for; the resume is written
            # only when the library does not already hold it. Without this the
            # run commits every row twice - the second commit changes nothing
            # and still fires the change announcement to the GUI.  The record is
            # normalized above, so a resume here is one Kodi would keep.
            write_resume = (lowered or (not skip_equal)
                            or not _resumes_equal(self._resume_key(hit),
                                                  self._resume_key(itm)))
            if not _set_resume(rec_id, itm['watched'], itm['position'],
                               itm['total'], is_movie, write_resume, write_count):
                return False
            # The throttle is a rate limit on the library, not a pause per
            # record: pay only what the mutation did not already take.  On a
            # weak box the mutation is itself longer than the interval, so
            # nothing is paid; on a desktop the behaviour is what it was.
            remainder = addon.JSIVAL - (time.monotonic() - started)
            if remainder > 0:
                wait(remainder)
        if pending:
            # the last show has no boundary after it
            self._progress_step(count=pending)
        return True

    def apply_watch_document(self, info_file: str) -> int:
        """Write the marks a backup carries into this library; returns how
        many rows were written, -1 when the document cannot be read.

        Only raises: a row the library reports as watched is never lowered
        and a bookmark it holds is never replaced - the archive may be older
        than the library.  It runs after the scan, not with the restore: the
        rows it writes exist only then.
        """
        try:
            stamp, mov_pack, tvs_pack = self._get_unpacked(info_file)
            if not stamp:
                return -1
            movies = self._unpack(mov_pack)
            episodes = self._unpack(tvs_pack)
        except (OSError, persistence.PersistenceFormatError) as error:
            xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][sync] watch document is not '
                     f'readable: [{error}]', xbmc.LOGWARNING)
            return -1

        self.progress_show_always = True
        self._set_progress()
        applied = 0
        try:
            for is_movie, records in ((True, movies), (False, episodes)):
                if not records:
                    continue
                if is_movie:
                    rows = self._getmovies(extreserve=900)
                else:
                    rows = self._gettvshows(extreserve=600)
                index = self._identity_index(rows, is_movie)
                sem = self._sem_index(rows)
                wanted = self._raise_only(records, is_movie, index, sem)
                if not wanted:
                    continue
                if not self._set_info(wanted, is_movie, skip_equal=True,
                                      index=index, sem=sem):
                    return -1
                applied += len(wanted)
        finally:
            self._del_progress()
        return applied

    def _raise_only(self, records: list, is_movie: bool,
                    index: dict, sem: dict) -> list:
        """The records that raise the library; everything else is dropped.

        A restore is one-sided while `_needs_write` orders this box's own
        change against a record: the archive may be older, so it can only add.
        """
        keep = []
        for rec in records:
            hit = self._identity_lookup(rec.get('file'), index, sem, is_movie)
            if hit is None:
                continue  # no row for this record in this box's library
            want = _watch_normal(rec)
            have = _watch_normal(hit)
            if want['watched'] < have['watched']:
                continue  # a mark is never taken away by a restore
            if have['position'] and want['watched'] <= have['watched']:
                continue  # the library's bookmark is at least as new
            if want['watched'] == have['watched'] and not want['position']:
                continue  # nothing to raise
            keep.append(rec)
        return keep

    def _getmovies(self, standalone_progress: bool = False, extreserve: int = 0) -> list:
        if standalone_progress:
            self.progress_show_always = True
            self._set_progress()

        self._progress_step(msg=self.prog_msgs[20])

        movies_list = []
        mov_list = self._js(self.cmd_mov, 'movies')

        self._calc_progress_steps(len(mov_list), reserve=extreserve)

        for mov in mov_list:
            self._progress_step()

            m_id = mov['movieid']
            tmp_file = mov['file']
            m_file = DOS.getdir(tmp_file)
            # The listing carries the state when the properties are asked for,
            # so the per-item call is not needed.  If a build does not put it
            # in the listing, fall back to the detail call for that item
            # instead of assuming it is there.
            in_listing = 'playcount' in mov and 'resume' in mov
            m_details = mov if in_listing else self._js(self.cmd_mov_w % m_id, 'moviedetails')
            if not isinstance(m_details, dict):
                continue  # movie vanished from the DB between listing and details
            watched = m_details.get('playcount') or 0
            m_resume = m_details.get('resume') or Empty
            position = m_resume.get('position', 0.0) if isinstance(m_resume, dict) else 0.0
            total = m_resume.get('total', 0.0) if isinstance(m_resume, dict) else 0.0
            r_movie = {'id': m_id, 'file': m_file, 'watched': watched,
                       'position': position, 'total': total,
                       'ts': _play_stamp(m_details), 'added': _row_added(m_details),
                       'uid': self.addon_uid}
            # A movie row keyed by a provider URL has no semantic identity:
            # a movie has no season and episode, and the bridge would have to
            # come from the link table, which is machine-local.  Nothing is
            # invented here for those rows.
            movies_list.append(r_movie)

        if standalone_progress:
            self._del_progress()
            self.progress_show_always = True

        return movies_list

    def _gettvshows(self, standalone_progress: bool = False, extreserve: int = 0) -> list:
        if standalone_progress:
            self.progress_show_always = True
            self._set_progress()

        self._progress_step(msg=self.prog_msgs[21])

        tvshows_list = []
        page = self._EPISODES_PAGE
        start = 0
        expected = 0
        steps = 0
        while True:
            result = self._js_result(self.cmd_tvs_eps_page % (start, start + page))
            if result is None:
                break
            eps_list = result.get('episodes')
            if not isinstance(eps_list, list):
                eps_list = []
            if not expected:
                # the first page names the size of the listing; the bar gets
                # one step per episode, so it walks the same way it did when
                # the episodes came show by show
                expected = self._js_total(result)
                if expected:
                    self._calc_progress_steps(expected, reserve=extreserve)
                else:
                    self._calc_progress_steps(1 + (len(eps_list) // page),
                                              reserve=extreserve)
            for eps in eps_list:
                if not isinstance(eps, dict):
                    continue
                steps += 1
                self._progress_step()
                ep_id = eps.get('episodeid')
                tmp_file = eps.get('file') or Empty
                tmp_fl = DOS.getdir(tmp_file)
                tmp_dir = DOS.getdir(DOS.gettail(tmp_file))
                eps_file = DOS.join(tmp_dir, tmp_fl)
                # One call per show instead of one per episode: the listing
                # already carries the state when the properties are asked for.
                # If a build does not put it in the listing, fall back to the
                # detail call for that item instead of assuming it is there.
                in_listing = 'playcount' in eps and 'resume' in eps
                ep_details = eps if in_listing else self._js(self.cmd_tvs_w % ep_id, 'episodedetails')
                if not isinstance(ep_details, dict):
                    continue  # episode vanished from the DB between listing and details
                watched = ep_details.get('playcount') or 0
                ep_resume = ep_details.get('resume') or Empty
                position = ep_resume.get('position', 0.0) if isinstance(ep_resume, dict) else 0.0
                total = ep_resume.get('total', 0.0) if isinstance(ep_resume, dict) else 0.0
                r_episode = {'id': ep_id, 'file': eps_file, 'watched': watched,
                             'position': position, 'total': total,
                             'ts': _play_stamp(ep_details),
                             'added': _row_added(ep_details),
                             'uid': self.addon_uid}
                if _RX_URL_SHAPE.search(tmp_file):
                    # The row is keyed by the provider URL, so the path of the
                    # record can never find it: the URL is percent-encoded,
                    # provider-specific and resolved differently on every box.
                    # Only the show with the season and the episode number
                    # survives between boxes, so those are kept for the
                    # fallback tier, and only for these rows.
                    sem_key = _ws_semantic(eps.get('showtitle'), eps.get('season'), eps.get('episode'))
                    if sem_key:
                        r_episode['sem'] = sem_key
                tvshows_list.append(r_episode)
            start += page
            if not eps_list:
                break
            if expected and start >= expected:
                break
            if not expected and len(eps_list) < page:
                break

        if standalone_progress:
            self._del_progress()
            self.progress_show_always = True

        return tvshows_list

    # The size of one page of the episode listing (see `cmd_tvs_eps_page`).
    _EPISODES_PAGE = 1000

    @staticmethod
    def _js_total(result: dict) -> int:
        """The size of the listing a page of it names (0 when not named)."""
        limits = result.get('limits')
        if not isinstance(limits, dict):
            return 0
        try:
            return max(int(limits.get('total') or 0), 0)
        except (TypeError, ValueError):
            return 0

    def _js_result(self, cmd: str) -> dict | None:
        """The whole `result` of a JSON-RPC call, None when it cannot be read."""
        try:
            result = json.loads(xbmc.executeJSONRPC(cmd))['result']
        except (ValueError, KeyError, TypeError):
            return None
        return result if isinstance(result, dict) else None

    def _js(self, cmd: str, key: str) -> Any:
        try: return json.loads(xbmc.executeJSONRPC(cmd))['result'][key]
        except (ValueError, KeyError, TypeError): return []

        ### Addon UID ...

    def get_addon_uid(self) -> str:
        uid = DOS.file(self.adn_uid_file, self.vdb_sync_loacal_pr_dir, f_type=FRead)
        if isinstance(uid, int):
            uid = '{:0>12d}'.format(int(time.time() * 100)) + '{:0>5d}'.format(randbelow(100000))
            if DOS.file(self.adn_uid_file, self.vdb_sync_loacal_pr_dir, uid) == -1:
                raise OSError('addon uid write failed')
        return uid

