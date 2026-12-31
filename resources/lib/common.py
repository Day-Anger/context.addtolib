# resources/lib/common.py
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
########## COMMON:

### Import modules ...
from resources.lib.constants import (
    CR, Dash, Dot, Empty, FRead, FWrite, NewLine, STRM, Space, TAG_ACT_REMBACK, TAG_ACT_RENAMER,
    TAG_ACT_RESTBACK, TAG_CFR_DEFNM, TAG_CFR_DELETE, TAG_CFR_JOIN, TAG_CFR_REMBACK,
    TAG_CFR_REMSRC, TAG_CFR_RENAMER, TAG_CFR_RESCAN, TAG_CFR_RESCANALLS, TAG_CFR_RESCANFULL,
    TAG_CFR_RESTBACK, TAG_CFR_RESTORE, TAG_CFR_RESTOREALL, TAG_CFR_TVSREN, TAG_CFR_UNLOCK,
    TAG_CON_EXT, TAG_CON_LOCAL, TAG_CON_PVD, TAG_CON_STARTSW_EXT, TAG_CON_STARTSW_PVD,
    TAG_CON_STARTSW_VID, TAG_CON_VID, TAG_DLG_SCLNDB, TAG_DLG_SREMEF, TAG_ERR_ABORT,
    TAG_ERR_BADZIP, TAG_ERR_BROKENLINK, TAG_ERR_BROKENLINK2, TAG_ERR_DBXISLOCK,
    TAG_ERR_DEDLINK, TAG_ERR_INCINPUT, TAG_ERR_LIB, TAG_ERR_LIBACT, TAG_ERR_LISTEMPTY,
    TAG_ERR_LOCK, TAG_ERR_MERGEABORT, TAG_ERR_NOBCKPATH, TAG_ERR_NOBCKPATHM, TAG_ERR_NODBXCONNECT,
    TAG_ERR_NONAME, TAG_ERR_NONAME2, TAG_ERR_NOTFILE, TAG_ERR_NOTOJOIN, TAG_ERR_OK,
    TAG_ERR_OL, TAG_ERR_SRCMISSING, TAG_ERR_SRCMISSING2, TAG_MNU_DEFNM, TAG_MNU_DELETE, TAG_MNU_JOIN, TAG_MNU_REMSRC, TAG_MNU_RESCAN,
    TAG_MNU_RESCANALLS, TAG_MNU_RESCANFULL, TAG_MNU_RESTORE, TAG_MNU_RESTOREALL, TAG_MNU_SRE,
    TAG_MNU_TVSREN, TAG_PAR_CALLURLTMPL, TAG_PAR_FSET_FILE, TAG_PAR_LAACTT, TAG_PAR_LIBPLACEHOLDER, TAG_PAR_REPFN, TAG_PAR_STL_FILE, TAG_PAR_SYSFLSTMPL,
    TAG_PAR_TMP, TAG_PAR_TMPA, TAG_PAR_PTYPETABLE_FILE, TAG_PAR_TVSPACK_ESEP, TAG_PAR_TVSPACK_FILE,
    TAG_PAR_TVSPACK_CURRENT_VERSION, TAG_PAR_WS_FILE,
    TAG_PAR_ATL_DIR, TAG_PAR_SETTINGS_FILE, TAG_PAR_SECRET_SETTINGS, TAG_PAR_RUNTIME_SETTINGS,
    TAG_PAR_MEMBER_TMP, TAG_PAR_WS_RESTORE_FILE,
    TAG_CFR_WMARK, TAG_CFR_RESTCFG, TAG_ERR_OK_WMARK, TAG_ERR_NOWMARK,
    TAG_ERR_OK_RESTCFG, TAG_ERR_NORESTCFG,
    TAG_PAR_TVSPACK_FSEP, TAG_PAR_TVSPACK_LSEP, TAG_PAR_TVSPACK_PSEP, TAG_PAR_TVSPACK_SSEP,
    TAG_PAR_TVSPACK_VERSEP,
    TAG_PAR_TVSRAWFILE, TAG_PAR_TVSUPDNOW_FILE, TAG_PAR_TVSUPD_FILE,     TAG_PAR_ZIPCN, TAG_PAR_ZIPST, TAG_PAR_ZIPTMPL,
    TAG_PAR_PORTYEAR, TAG_PAR_SCRIPT_ID,
    TAG_SET_RENAMER, TAG_TTL_BACKUP, TAG_TTL_CHKUPDGL, TAG_TTL_CLRERRD, TAG_TTL_CLRERRDT,
    TAG_TTL_NM, TAG_TTL_PACK, TAG_TTL_REMOLDBCK, TAG_TTL_RESTAT, TAG_TTL_RESTATC,
    TAG_TTL_RESTCHK, TAG_TTL_RESTLIB, TAG_TTL_RESTOREALL, TAG_TTL_RESTRL, TAG_TTL_RESTRTMP,
    TAG_TTL_RESTUL, TAG_TYP_FILE, TAG_TYP_FOLDER, TAG_TYP_PREFILE, TAG_TYP_SRC, TAG_TYP_TVS,
)
from resources.lib.utils.tools import getunftime, inte, norm_name, set_cap, set_lower, sbool
from resources.lib import persistence
from resources.lib.kodi.un import CMP, LIB, addon, tl, tla
from resources.lib.kodi.progress import CProgress
import resources.lib.kodi.gui as GUI
import resources.lib.models.ctvsobj as CTVS
import resources.lib.models.call as call
import resources.lib.repositories.dos as DOS
import resources.lib.repositories.zip as ZIP
import json
import os
import re
import time
from datetime import date
from xml.etree import ElementTree
import xbmc


def _parse_legacy_fset(text: str) -> dict:
    parts = text.replace(CR, Empty).split(TAG_PAR_TVSPACK_FSEP)
    if len(parts) != 2:
        return {}
    return {'movies': parts[0], 'tvshows': parts[1]}


def _parse_legacy_eraw(text: str) -> dict:
    rows = []
    for item in text.replace(CR, Empty).split(TAG_PAR_TVSPACK_ESEP + NewLine):
        row = item.split(TAG_PAR_TVSPACK_LSEP)
        if len(row) == 2 and row[0] and row[1]:
            rows.append(row)
    return {'rows': rows}


def _parse_legacy_linktable(text: str, sep_rec: str = TAG_PAR_TVSPACK_SSEP) -> dict:
    rows = []
    for item in text.replace(CR, Empty).split(sep_rec):
        row = item.split(TAG_PAR_TVSPACK_LSEP)
        if len(row) == 2:
            rows.append(row)
    return {'rows': rows}


def _parse_legacy_pttable(text: str) -> dict:
    import resources.lib.models.call as call_model
    rows = []
    for record in text.replace(CR, Empty).split(TAG_PAR_TVSPACK_SSEP + NewLine):
        row = record.split(TAG_PAR_TVSPACK_LSEP)
        if len(row) == 2 and row[0] and call_model._coerce_playback_type(row[1]):
            rows.append([row[0], str(row[1])])
    return {'rows': rows}


def _parse_legacy_laactt(text: str) -> dict:
    actions = {}
    for record in text.replace(CR, Empty).split(TAG_PAR_TVSPACK_PSEP + NewLine):
        row = record.split(TAG_PAR_TVSPACK_LSEP)
        if len(row) != 2:
            continue
        try:
            actions[int(row[0])] = row[1]
        except (TypeError, ValueError):
            continue
    return {'actions': [[key, value] for key, value in sorted(actions.items())]}


def _parse_legacy_tvsupd(text: str) -> dict:
    def records(raw: str) -> list:
        parsed = []
        for record in raw.split(TAG_PAR_TVSPACK_ESEP + NewLine):
            if not record:
                continue
            fields = record.split(TAG_PAR_TVSPACK_FSEP)
            if len(fields) != 4:
                continue
            up_fields = fields[3].split(TAG_PAR_TVSPACK_SSEP)
            if len(up_fields) != 2:
                continue
            parsed.append([fields[0], fields[1], fields[2], [
                [value for value in up_fields[0].split(TAG_PAR_TVSPACK_LSEP) if value],
                [value for value in up_fields[1].split(TAG_PAR_TVSPACK_LSEP) if value],
            ]])
        return parsed

    parts = text.replace(CR, Empty).split(TAG_PAR_TVSPACK_PSEP + NewLine)
    if len(parts) != 2:
        return {'sources': [], 'folders': []}
    return {'sources': records(parts[0]), 'folders': records(parts[1])}


def _parse_legacy_tvs_pack(text: str) -> dict:
    def records(raw: str, width: int) -> list:
        parsed = []
        for item in raw.split(TAG_PAR_TVSPACK_SSEP + NewLine):
            fields = item.split(TAG_PAR_TVSPACK_LSEP)
            if len(fields) != width:
                continue
            parsed.append(fields)
        return parsed

    text = text.replace(CR, Empty)
    # The delimiter pack carries its version in front of the parts; the
    # document form has no version marker, so the parser is what reads it.
    if TAG_PAR_TVSPACK_VERSEP in text:
        text = text.split(TAG_PAR_TVSPACK_VERSEP + NewLine, 1)[1]
    parts = text.split(TAG_PAR_TVSPACK_PSEP + NewLine)
    if len(parts) != 4:
        return {}
    src, frc, eps, seq = parts
    # The document shape is the typed one: the delimiter form stores every
    # field as text, so the parser is what gives the numbers and the flags back
    return {
        'seq': int(seq),
        'sources': [[name, link, int(src_id), sbool(upd), season,
                     int(numb), sbool(folmode), '']
                    for name, link, src_id, upd, season, numb, folmode
                    in records(src, 7)],
        'folders': [[name, link, int(inum), sbool(upd)]
                    for name, link, inum, upd in records(frc, 4)],
        'episodes': [[old, new, link, int(src_id), season]
                     for old, new, link, src_id, season in records(eps, 5)],
    }


def _parse_legacy_watchsync(text: str, sep1: str = TAG_PAR_TVSPACK_LSEP,
                            sep2: str = TAG_PAR_TVSPACK_SSEP,
                            sep3: str = TAG_PAR_TVSPACK_PSEP + NewLine) -> dict:
    def rows(raw: str) -> list:
        # A mixed file is possible: the frame is the old one while a part inside
        # it was already written as a document.
        if persistence.has_document_header(raw):
            decoded = persistence.decode_document(raw, 'WATCH_RECORDS', frozenset((1,)))
            payload = decoded[1] if decoded is not None else None
            if not isinstance(payload, dict) or not isinstance(payload.get('rows'), list):
                raise persistence.PersistenceFormatError('WATCH_RECORDS payload is invalid')
            return [dict(row) for row in payload['rows']]
        parsed = []
        for record in raw.split(sep2):
            fields = record.split(sep1)
            if len(fields) == 5:
                fields.append('0.0')
            if len(fields) != 6:
                continue
            try:
                parsed.append({
                    'id': int(fields[0]), 'file': fields[1],
                    'watched': int(fields[2]), 'position': float(fields[3]),
                    'total': float(fields[4]), 'ts': float(fields[5]),
                })
            except (TypeError, ValueError):
                continue
        return parsed

    parts = text.replace(CR, Empty).split(sep3)
    if len(parts) != 3:
        return {}
    return {'stamp': parts[0], 'movies': rows(parts[1]), 'episodes': rows(parts[2])}


# One parser per state file: the delimiter form can only be read by a delimiter
# parser, so these stay while the fallback branches they came from go. The name
# is what the backup archive calls the file, and it is also what tells the
# restore path which parser to use.
LEGACY_PARSERS = {
    'FSET': _parse_legacy_fset,
    'ERAW': _parse_legacy_eraw,
    'LINKTABLE': _parse_legacy_linktable,
    'PTTABLE': _parse_legacy_pttable,
    'LAACTT': _parse_legacy_laactt,
    'TVSUPD': _parse_legacy_tvsupd,
    'TVS_PACK': _parse_legacy_tvs_pack,
    'WATCHSYNC': _parse_legacy_watchsync,
}
LEGACY_VERSION = {'TVS_PACK': int(TAG_PAR_TVSPACK_CURRENT_VERSION)}
LEGACY_KIND_BY_NAME = {
    TAG_PAR_FSET_FILE: 'FSET',
    TAG_PAR_TVSRAWFILE: 'ERAW',
    TAG_PAR_STL_FILE: 'LINKTABLE',
    TAG_PAR_PTYPETABLE_FILE: 'PTTABLE',
    TAG_PAR_LAACTT: 'LAACTT',
    TAG_PAR_TVSUPD_FILE: 'TVSUPD',
    TAG_PAR_TVSPACK_FILE: 'TVS_PACK',
}


def convert_state(kind: str, version: int, payload, fname: str, path: str) -> bool:
    """Write a legacy delimiter file back as a persistence document.

    The delimiter parsers stay - only what was written before the document
    writers can still be read - but a legacy file is converted on the first
    read, so the delimiter branch is entered once per file per box.

    Best effort: a failed conversion never changes the result of the read.
    The file is left exactly as it was and the caller keeps the parsed rows.
    """
    try:
        text = persistence.encode_document(kind, version, payload)
    except (TypeError, ValueError, persistence.PersistenceFormatError) as error:
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}] cannot convert legacy [{kind}] [{fname}]: [{error}]',
            xbmc.LOGWARNING,
        )
        return False
    if DOS.file(fname, path, text, f_rew=True) == -1:
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}] legacy [{kind}] [{fname}] not converted: write failed',
            xbmc.LOGWARNING,
        )
        return False
    xbmc.log(
        f'[{TAG_PAR_SCRIPT_ID}] legacy [{kind}] [{fname}] converted to a document',
        xbmc.LOGINFO,
    )
    return True


def confirm(tag: int, tvs_name: str = Empty, src_name: str = Empty) -> bool:
    text: str
    if tag == TAG_MNU_RESCAN:
        text = tl(TAG_CFR_RESCAN) % (src_name)
    elif tag == TAG_MNU_REMSRC:
        text = tl(TAG_CFR_REMSRC) % (src_name)
    elif tag == TAG_ACT_RESTBACK:
        text = tl(TAG_CFR_RESTBACK) % (src_name)

    elif tag == TAG_ACT_REMBACK:
        text = tl(TAG_CFR_REMBACK)
    elif tag == TAG_CFR_WMARK:
        text = tl(TAG_CFR_WMARK) % (src_name)
    elif tag == TAG_CFR_RESTCFG:
        text = tl(TAG_CFR_RESTCFG)
    elif tag == TAG_ACT_RENAMER:
        text = tl(TAG_CFR_RENAMER)
    elif tag == TAG_MNU_RESCANFULL:
        text = tl(TAG_CFR_RESCANFULL)
    elif tag == TAG_MNU_RESCANALLS:
        text = tl(TAG_CFR_RESCANALLS)
    elif tag == TAG_MNU_RESTORE:
        text = tl(TAG_CFR_RESTORE)
    elif tag == TAG_MNU_RESTOREALL:
        text = tl(TAG_CFR_RESTOREALL)
    elif tag == TAG_MNU_DELETE:
        text = tl(TAG_CFR_DELETE)
    elif tag == TAG_MNU_TVSREN:
        text = tl(TAG_CFR_TVSREN)
    elif tag == TAG_MNU_JOIN:
        text = tl(TAG_CFR_JOIN)
    elif tag == TAG_MNU_DEFNM:
        text = tl(TAG_CFR_DEFNM) % (tvs_name)
        tvs_name = Empty

    elif tag == TAG_CFR_UNLOCK:
        text = tl(TAG_CFR_UNLOCK)
        tvs_name = Empty

    else:
        # unknown tag - fail closed with a log instead of an
        # empty yes/no dialog the user cannot answer meaningfully
        xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][common] confirm: unknown tag {tag}', xbmc.LOGWARNING)
        return False

    if tvs_name:
        kwargs = {'title': tvs_name}
    else:
        kwargs = dict()

    return GUI.dlg_yn(text, **kwargs)


def errord(error: int, error_ok=Empty, tvs_name=Empty, exten=Empty) -> bool:
    if tvs_name:
        txt_ttl = tl(TAG_TTL_NM) % (tvs_name)
    else:
        txt_ttl = tl(TAG_TTL_NM) % (addon.name)

    # the name of the source (from collected rescan errors) belongs in the
    # message: without it the user cannot tell WHICH source failed
    def _ext(txt): return txt + (NewLine + exten if exten else Empty)

    if error == TAG_ERR_OK:
        if not error_ok:
            # success message missing - tl('') would ValueError
            # on int(''); treat as silent OK, callers pass text in practice
            xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][common] errord: TAG_ERR_OK without message', xbmc.LOGWARNING)
            return False
        text = tl(error_ok)
        if '%s' in text and tvs_name:
            # the name of the object belongs INTO the message
            try:
                text = text % tvs_name
            except (TypeError, ValueError):
                pass
        GUI.msg(txt_ttl, _ext(text))
        return False

    elif error == TAG_ERR_NOTFILE:
        GUI.msgf(txt_ttl, _ext(tl(TAG_ERR_NOTFILE)), nottype=GUI.NOT_WARNING)
    elif error == TAG_ERR_NOTOJOIN:
        GUI.msgf(txt_ttl, _ext(tl(TAG_ERR_NOTOJOIN)), nottype=GUI.NOT_WARNING)
    elif error == TAG_ERR_DEDLINK:
        GUI.msgf(txt_ttl, _ext(tl(TAG_ERR_DEDLINK)), nottype=GUI.NOT_WARNING)
    elif error == TAG_ERR_LIBACT:
        GUI.msgf(txt_ttl, _ext(tl(TAG_ERR_LIBACT)), nottype=GUI.NOT_ERROR)
    elif error == TAG_ERR_LOCK:
        GUI.msgf(txt_ttl, _ext(tl(TAG_ERR_LOCK)), nottype=GUI.NOT_WARNING)
    elif error == TAG_ERR_NOBCKPATHM:
        GUI.msgf(txt_ttl, _ext(tl(TAG_ERR_NOBCKPATHM)), nottype=GUI.NOT_ERROR)
    elif error == TAG_ERR_NODBXCONNECT:
        GUI.msgf(txt_ttl, _ext(tl(TAG_ERR_NODBXCONNECT)), nottype=GUI.NOT_ERROR)
    elif error == TAG_ERR_BROKENLINK:
        GUI.msgf(txt_ttl, _ext(tl(TAG_ERR_BROKENLINK)), nottype=GUI.NOT_ERROR)

    elif error == TAG_ERR_INCINPUT:
        GUI.dlg_ok(tl(TAG_ERR_INCINPUT), _ext(tl(TAG_ERR_ABORT)), title=tvs_name)
    elif error == TAG_ERR_LISTEMPTY:
        GUI.dlg_ok(tl(TAG_ERR_LISTEMPTY), _ext(tl(TAG_ERR_ABORT)), title=tvs_name)
    elif error == TAG_ERR_NONAME:
        GUI.dlg_ok(tl(TAG_ERR_NONAME), tl(TAG_ERR_NONAME2), title=tvs_name)
    elif error == TAG_ERR_SRCMISSING:
        # a source answered with nothing - the provider may have dropped
        # the series or be unreachable right now.  The user is told which
        # source it was; nothing is marked and nothing is skipped.
        body = exten + (NewLine + tl(TAG_ERR_SRCMISSING2) if exten
                        else tl(TAG_ERR_SRCMISSING2))
        GUI.dlg_ok(tl(TAG_ERR_SRCMISSING), body, title=tvs_name)

    elif error == TAG_ERR_LIB:
        GUI.dlg_ok(_ext(tl(TAG_ERR_LIB)))
    elif error == TAG_ERR_OL:
        GUI.dlg_ok(_ext(tl(TAG_ERR_OL)))
    elif error == TAG_ERR_BADZIP:
        GUI.dlg_ok(_ext(tl(TAG_ERR_BADZIP)))
    elif error == TAG_ERR_NOWMARK:
        GUI.msgf(txt_ttl, _ext(tl(TAG_ERR_NOWMARK)), nottype=GUI.NOT_WARNING)
    elif error == TAG_ERR_NORESTCFG:
        GUI.msgf(txt_ttl, _ext(tl(TAG_ERR_NORESTCFG)), nottype=GUI.NOT_WARNING)
    elif error == TAG_ERR_NOBCKPATH:
        GUI.dlg_ok(_ext(tl(TAG_ERR_NOBCKPATH)))
    elif error == TAG_ERR_DBXISLOCK:
        GUI.dlg_ok(tl(TAG_ERR_DBXISLOCK) % (NewLine))
    elif error == TAG_ERR_MERGEABORT:
        GUI.msgf(txt_ttl, tl(TAG_ERR_MERGEABORT), nottype=GUI.NOT_WARNING)

    else:
        # unknown code - keep the historical True ("notified")
        # so hypothetical callers do not flip to success paths, but log it
        xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][common] errord: unknown code {error}', xbmc.LOGWARNING)

    return True


def tit_name(tag, tvs_name=Empty):
    return f'{tla(tag)}  ( {norm_name(tvs_name)} )' if tvs_name else tla(tag)


def norm_target_name(path): return norm_name(DOS.getdir(path))


def _json_backup_transform(data: bytes, restore: bool = False) -> bytes:
    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError as error:
        raise persistence.PersistenceFormatError('backup document is not UTF-8') from error
    if not persistence.has_document_header(text):
        raise ValueError('not a current persistence document')
    header = text.split('\n', 1)[0].split('\t')
    if len(header) != 4:
        raise persistence.PersistenceFormatError('malformed backup document header')
    try:
        version = int(header[3])
    except (TypeError, ValueError) as error:
        raise persistence.PersistenceFormatError('malformed backup document version') from error
    kind = header[2]
    decoded = persistence.decode_document(text, kind, frozenset((version,)))
    if decoded is None:
        raise persistence.PersistenceFormatError('unrecognized backup document')
    root = LIB.lib
    placeholder = TAG_PAR_LIBPLACEHOLDER
    root_seps = ('/', '\\')

    def transform(value):
        if isinstance(value, list):
            return [transform(item) for item in value]
        if isinstance(value, dict):
            return {key: transform(item) for key, item in value.items()}
        if not isinstance(value, str):
            return value
        if restore:
            if placeholder not in value:
                return value
            return value.replace(placeholder, root).replace('/', os.sep)
        marker = root
        if not marker or not (
                value == marker
                or any(value.startswith(marker + sep) for sep in root_seps)
                or any((marker + sep) in value for sep in root_seps)):
            return value
        return value.replace(marker, placeholder).replace('\\', '/')

    payload = transform(decoded[1])
    return persistence.encode_document(kind, version, payload).encode('utf-8')


def _portable(data: bytes) -> bytes:
    """Make legacy files and versioned JSON state portable."""
    if data.startswith(b'ATL-JSON\t'):
        return _json_backup_transform(data, restore=False)
    root = LIB.lib.encode('utf-8', 'surrogateescape')
    data = re.sub(re.escape(root) + rb'(?=[\\/]|$)', TAG_PAR_LIBPLACEHOLDER.encode(), data)
    return data.replace(b'\\', b'/')

def _restore(data: bytes, name: str = Empty) -> bytes:
    """Restore legacy files and versioned JSON state.

    A member that was written before the document writers is not restored as it
    was: it is parsed with the delimiter parser and written back as a document,
    so a box that restores an old archive ends up in the protocol this build
    writes.
    """
    if data.startswith(b'ATL-JSON\t'):
        return _json_backup_transform(data, restore=True)
    sep = os.sep.encode()
    root = LIB.lib.encode('utf-8', 'surrogateescape')
    ph = TAG_PAR_LIBPLACEHOLDER.encode()

    def _fix(m: re.Match) -> bytes:
        seg = m.group(0)
        seg = seg.replace(ph, root)
        return seg.replace(b'/', sep)

    # A local path segment runs from the placeholder up to the next delimiter
    # token ('<'), newline, end-of-string, or (for .strm CALLURL content) the
    # '.strm' filename suffix.
    def substitute(value: bytes) -> bytes:
        return re.sub(ph + rb'[^<\n]*?(?:\.strm|(?=[<\n]|$))', _fix, value)

    kind = LEGACY_KIND_BY_NAME.get(name)
    if kind is None:
        return substitute(data)
    try:
        payload = LEGACY_PARSERS[kind](data.decode('utf-8'))
    except (TypeError, ValueError, persistence.PersistenceFormatError):
        return substitute(data)
    if not payload:
        return substitute(data)
    try:
        return persistence.encode_document(
            kind, LEGACY_VERSION.get(kind, 1), payload).encode('utf-8')
    except (TypeError, ValueError, persistence.PersistenceFormatError):
        return substitute(data)



def backup(auto: bool = False) -> int:
    extpath = Empty if DOS.isvfs(LIB.lib) == 0 else LIB.lib

    if DOS.isvfs(addon.BKUPPATH) == -1: DOS.mkdirs(addon.BKUPPATH)
    isvfs = DOS.isvfs(addon.BKUPPATH)

    if isvfs == -1: return TAG_ERR_NOBCKPATHM if auto else TAG_ERR_NOBCKPATH

    extbckpath = Empty if isvfs == 0 else addon.BKUPPATH

    return _backup(extpath, extbckpath, auto)


def _derived_strm_contents(root: str, prefix: str) -> dict:
    """The `.strm` bodies the packs of the library already hold.

    A show keeps every episode twice: as a record in `tvs.pack` and as the
    `.strm` file that record was exported to.  The file is derived data - the
    pack is the source of truth (`os_create` rewrites the files from it, and
    the export drops the files it does not name) - so the backup generates the
    member instead of opening every small file.

    The saving is the whole point: opening every `.strm` file one by one costs
    the whole backup on a weak box (65-82 s for 1835 files on Android), and the
    packs of the shows hold the same bytes.

    Only a file the pack names is substituted: anything else (a stray file, a
    folder without a pack, an unreadable pack) is read from disk as before.
    The body is built the way `CTVS._os_create_strm` builds it, so the member
    is the same the archive carried before.
    """
    derived: dict = {}
    if not root or not os.path.isdir(root):
        return derived
    for folder, _dirs, files in os.walk(root):
        if TAG_PAR_TVSPACK_FILE not in files:
            continue
        try:
            tvs = CTVS.TVS(TAG_PAR_TVSPACK_FILE, folder, True)
            episodes = tvs.get_eps_names_and_links()
        except Exception:
            continue  # an unreadable pack only costs the file read
        show = os.path.basename(folder)
        for name, link in episodes.items():
            if not name or not isinstance(link, str):
                continue
            if prefix:
                body = prefix % DOS.join(show, name + STRM) + link
            else:
                body = link
            derived[DOS.join(folder, name + STRM)] = body.encode('utf-8')
    return derived


def _settings_ids() -> list:
    """The settings this build declares, secrets excluded.

    `settings.xml` is the only list of them: Kodi has no API to enumerate
    the settings of an add-on, and a hard-coded copy goes stale.  A
    `type="action"` setting is a RunScript command, not a user value - Kodi
    rejects a `setSetting()` on it, so it is not part of the document.
    """
    path = os.path.join(addon.path, 'resources', 'settings.xml')
    try:
        root = ElementTree.parse(path).getroot()
    except (OSError, ElementTree.ParseError):
        return []
    names = []
    for element in root.iter('setting'):
        name = element.get('id')
        if not name or name in TAG_PAR_SECRET_SETTINGS:
            continue
        if name in TAG_PAR_RUNTIME_SETTINGS:
            continue
        if element.get('type') == 'action':
            continue
        names.append(name)
    return names


def _settings_document() -> str:
    """The settings of this box as a JSON text, secrets left out."""
    values = {}
    for name in _settings_ids():
        try:
            values[name] = addon.addon.getSetting(name)
        except Exception:
            continue  # a setting this Kodi build does not know
    return json.dumps(values, ensure_ascii=False, sort_keys=True)


def _add_member(zipfile, name: str, source: str) -> int:
    """One member of `_atl`; 0 when it was not written.

    `add_file` takes the body and the timestamp from the file on disk, which
    only works for a local path: a library on a VFS path is copied into the
    profile first, the same way the backup itself stages it.
    """
    local = source
    staged = Empty
    if not os.path.isfile(source):
        staged = DOS.join(addon.profile, name)
        if not DOS.copyf(source, staged):
            return 0
        local = staged
    try:
        return 1 if zipfile.add_file(TAG_PAR_ATL_DIR + '/' + name, local) != -1 else 0
    finally:
        if staged:
            DOS.delf(staged)


def _system_members(zipfile) -> int:
    """The archive members that are not library files; returns how many.

    `pttable` names the play method of every provider prefix and lives at
    the root of `libpath`, so the walk of `LIB` never sees it: a restored
    box would have to learn the table again from sources it no longer has.
    The settings and the watched-state document are not library data
    either - they travel under one directory and are read from the archive,
    never unpacked into the library.
    """
    added = 0
    for name, source in (
        (TAG_PAR_PTYPETABLE_FILE, DOS.join(LIB.libpath, TAG_PAR_PTYPETABLE_FILE)),
        (TAG_PAR_WS_FILE, DOS.join(LIB.lib, TAG_PAR_WS_FILE)),
    ):
        if not source or not DOS.exists(source):
            continue
        added += _add_member(zipfile, name, source)

    document = _settings_document()
    if document:
        tmp = DOS.join(addon.profile, TAG_PAR_SETTINGS_FILE)
        try:
            if DOS.file2(tmp, document, f_type=FWrite, f_rew=True) != -1:
                added += _add_member(zipfile, TAG_PAR_SETTINGS_FILE, tmp)
        finally:
            DOS.delf(tmp)
    return added


def backup_member(bckname: str, member: str) -> str:
    """One member of a backup archive as text, `Empty` when it is not there.

    The archive may sit on a VFS path, so it is staged in the profile first -
    the same way the restore reads it.  The staging directory is removed in
    every case, including a failed read.
    """
    extbckpath = Empty if DOS.isvfs(addon.BKUPPATH) == 0 else addon.BKUPPATH
    stage = DOS.join(addon.profile, TAG_PAR_MEMBER_TMP)
    if not DOS.mkdirs(stage):
        return Empty
    try:
        if extbckpath:
            archive = DOS.join(stage, bckname)
            if not DOS.copyf(DOS.join(extbckpath, bckname), archive):
                return Empty
        else:
            archive = DOS.join(addon.BKUPPATH, bckname)
        unpack = DOS.join(stage, 'member')
        if not DOS.mkdirs(unpack):
            return Empty
        try:
            zipfile = ZIP.CZIP(archive, FRead)
        except Exception as error:
            xbmc.log(f'[{TAG_PAR_SCRIPT_ID}] backup member: cannot open '
                     f'[{bckname}] [{error}]', xbmc.LOGWARNING)
            return Empty
        try:
            if not zipfile.crc():
                return Empty
            extracted = zipfile.unzip_subset(unpack, [member])
        except Exception as error:
            xbmc.log(f'[{TAG_PAR_SCRIPT_ID}] backup member: cannot read '
                     f'[{member}] of [{bckname}] [{error}]', xbmc.LOGWARNING)
            return Empty
        finally:
            zipfile.close()
        if extracted != 1:
            return Empty
        data = DOS.file2(DOS.join(unpack, member.replace('/', os.sep)), f_type=FRead)
        return data if isinstance(data, str) else Empty
    finally:
        DOS.remove(stage)


def restore_settings(bckname: str) -> int:
    """Write the settings a backup carried.

    The document holds no secrets, and only the settings this build knows
    are written: an archive of another version must not put values into
    keys that no longer exist.  `libpath` and the other paths are part of
    the document - the archive is made for the same box.
    """
    text = backup_member(bckname, TAG_PAR_ATL_DIR + '/' + TAG_PAR_SETTINGS_FILE)
    if not text:
        return TAG_ERR_NORESTCFG
    try:
        values = json.loads(text)
    except ValueError:
        return TAG_ERR_NORESTCFG
    if not isinstance(values, dict):
        return TAG_ERR_NORESTCFG
    known = set(_settings_ids())
    written = 0
    for name, value in values.items():
        if name not in known or not isinstance(value, str):
            continue
        try:
            addon.addon.setSetting(name, value)
        except Exception as error:
            xbmc.log(f'[{TAG_PAR_SCRIPT_ID}] settings restore: [{name}] '
                     f'[{error}]', xbmc.LOGWARNING)
            continue
        written += 1
    return TAG_ERR_OK if written else TAG_ERR_NORESTCFG


def _take_reserved(stage: str) -> str:
    """Move the provider table out of the staging tree; returns its path.

    An archive of this build carries `_atl/` next to the library members.
    Unpacking it as it is would leave a folder of the add-on inside the
    user's library, so the table is copied out and the folder dropped; the
    settings and the watched-state document are read from the archive
    itself and are not needed here.
    """
    folder = DOS.join(stage, TAG_PAR_ATL_DIR)
    if not DOS.exists(folder):
        return Empty
    source = DOS.join(folder, TAG_PAR_PTYPETABLE_FILE)
    kept = Empty
    if DOS.exists(source):
        kept = stage + '.' + TAG_PAR_PTYPETABLE_FILE
        if not DOS.copyf(source, kept):
            kept = Empty
    DOS.remove(folder)
    return kept


def _backup(extpath: str, extbckpath: str, auto: bool = False) -> int:
    steps = 140
    if extpath: steps += 20
    if extbckpath: steps += 15

    bckp_template: list = list(TAG_PAR_SYSFLSTMPL) if addon.FASTBCKP else []

    progress = CProgress(steps, bg=addon.BGUPD if not auto else True)
    if not addon.HIDEBCKPRGS or not auto: progress.show(tla(TAG_TTL_BACKUP))

    remtmp(progress, 20)

    tmp = Empty
    tmpa = Empty
    if not extpath:
        libpath = LIB.lib
    else:
        tmp = DOS.join(addon.profile, TAG_PAR_TMP)
        if not DOS.mkdirs(tmp):
            del progress
            return TAG_ERR_LIBACT if auto else TAG_ERR_LIB
        libpath = tmp
        progress.step(tla(TAG_TTL_RESTATC), 10)
        if not DOS.copyfls(extpath, tmp, template=bckp_template):
            if DOS.exists(tmp):
                DOS.remove(tmp)
            del progress
            return TAG_ERR_LIBACT if auto else TAG_ERR_LIB

    if not extbckpath:
        bckpath = addon.BKUPPATH
    else:
        tmpa = DOS.join(addon.profile, TAG_PAR_TMPA)
        if not DOS.mkdirs(tmpa):
            if extpath and DOS.exists(tmp):
                DOS.remove(tmp)
            del progress
            return TAG_ERR_LIBACT if auto else TAG_ERR_LIB
        bckpath = tmpa

    zipname = TAG_PAR_ZIPTMPL % (time.strftime('%Y-%m-%d'), getunftime())
    fullname = DOS.join(bckpath, zipname)

    # The .strm bodies come from the packs of the shows: 1835 small files
    # opened one by one was the whole cost of the backup on a weak box.
    prefix = TAG_PAR_CALLURLTMPL % (addon.id, TAG_TYP_TVS, TAG_PAR_REPFN) if addon.CALLURL else Empty
    derived = _derived_strm_contents(libpath, prefix)

    zipfile = ZIP.CZIP(fullname)
    # a mid-archive error must not leave a partial CN.zip on disk: the
    # restore menu would list it as a bogus BADZIP entry
    try:
        flcount = zipfile.zipdir(libpath, progress, tla(TAG_TTL_PACK), template=bckp_template,
                                 transform=_portable, content_map=derived)
        if flcount > 0:
            # the members that are not library files: the provider table,
            # the settings and the watched-state document
            flcount += _system_members(zipfile)
    except Exception:
        zipfile.close()
        DOS.delf(fullname)
        raise

    try:
        zipfile.close()
    except Exception:
        try:
            DOS.delf(fullname)
        except Exception:
            pass
        del zipfile
        raise
    del zipfile

    if not flcount:
        # an empty archive means the library vanished or is unreadable -
        # report the failure: a "successful" empty backup displaces real
        # ones via remove_old_backups
        DOS.delf(fullname)
        del progress
        errord(TAG_ERR_LIBACT if auto else TAG_ERR_LIB, Empty)
        return TAG_ERR_LIBACT if auto else TAG_ERR_LIB

    newname = zipname.replace(TAG_PAR_ZIPCN, str(flcount))
    newfullname = fullname.replace(zipname, newname)
    if not DOS.rename(fullname, newfullname):
        DOS.delf(fullname)
        del progress
        return TAG_ERR_LIBACT if auto else TAG_ERR_LIB

    if extbckpath:
        progress.step(tla(TAG_TTL_RESTAT), 10)
        if not DOS.copyfls(tmpa, extbckpath):
            DOS.delf(newfullname)
            if DOS.exists(tmpa):
                DOS.remove(tmpa)
            del progress
            return TAG_ERR_LIBACT if auto else TAG_ERR_LIB
        progress.step(tla(TAG_TTL_RESTRTMP), 5)
        if DOS.exists(tmpa) and not DOS.remove(tmpa):
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}] backup staging cleanup failed: [{tmpa}]',
                xbmc.LOGWARNING,
            )

    if extpath:
        progress.step(tla(TAG_TTL_RESTRTMP), 10)
        if DOS.exists(tmp) and not DOS.remove(tmp):
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}] backup source staging cleanup failed: [{tmp}]',
                xbmc.LOGWARNING,
            )

    progress.step(tla(TAG_TTL_REMOLDBCK), 10)
    if addon.BKUPREMOLD: remove_old_backups()

    progress.step(Empty, 10)
    del progress
    return TAG_ERR_OK


def _copy_restore_system_files(src_root: str, dst_root: str, maskfn) -> bool:
    try:
        dirs, files = DOS.listdir(src_root)
    except Exception:
        return False
    for name in files:
        if not maskfn(src_root, name):
            continue
        src = DOS.join(src_root, name)
        dst = DOS.join(dst_root, name)
        if not DOS.mkdirs(DOS.gettail(dst)) or not DOS.copyf(src, dst):
            return False
    for name in dirs:
        if not _copy_restore_system_files(DOS.join(src_root, name), DOS.join(dst_root, name), maskfn):
            return False
    return True


def restore_lib(bckname: str) -> int:
    extpath = Empty if DOS.isvfs(LIB.lib) == 0 else LIB.lib
    extbckpath = Empty if DOS.isvfs(addon.BKUPPATH) == 0 else addon.BKUPPATH
    return _restore_lib(bckname, extpath, extbckpath)


def _declared_backup_count(name: str) -> int:
    parsed = parse_backupname(name)
    if not isinstance(parsed, tuple) or len(parsed) < 7:
        return -1
    token = parsed[6]
    try:
        count = int(token)
    except (TypeError, ValueError):
        return -1
    return count if count >= 0 else -1


def _restore_lib(bckname: str, extpath: str, extbckpath: str) -> int:
    def maskfnc(_path, fls):
        for tmpl in TAG_PAR_SYSFLSTMPL:
            if fls.find(tmpl) != -1: return True
        return False

    def cleanup(path: str) -> None:
        if not path or not DOS.exists(path): return
        if not DOS.remove(path):
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}] restore cleanup failed: [{path}]',
                xbmc.LOGWARNING,
            )

    def fail_restore(code: int) -> int:
        cleanup(stage)
        cleanup(tmpa)
        return code

    steps = 6
    if extbckpath: steps += 1

    progress = CProgress(steps, bg=False)
    progress.show(tla(TAG_TTL_RESTLIB))

    remtmp(progress, 2)

    rlibpath = LIB.lib if not extpath else extpath
    tmpa = Empty
    stage = DOS.join(addon.profile, TAG_PAR_TMP)
    old_path = rlibpath + '.restore-old'

    if not extbckpath:
        bckpath = addon.BKUPPATH
    else:
        tmpa = DOS.join(addon.profile, TAG_PAR_TMPA)
        if not DOS.mkdirs(tmpa):
            del progress
            return TAG_ERR_BADZIP
        bckpath = tmpa
        progress.step(tla(TAG_TTL_RESTAT))
        if not DOS.copyf(DOS.join(extbckpath, bckname), DOS.join(tmpa, bckname)):
            cleanup(tmpa)
            del progress
            return TAG_ERR_BADZIP

    zipfile = None
    extracted = 0
    try:
        zipfile = ZIP.CZIP(DOS.join(bckpath, bckname), FRead)
        progress.step(tla(TAG_TTL_RESTCHK))
        if not zipfile.crc():
            return fail_restore(TAG_ERR_BADZIP)
        cleanup(stage)
        if not DOS.mkdirs(stage):
            return fail_restore(TAG_ERR_BADZIP)
        progress.step(tla(TAG_TTL_RESTUL))
        extracted = zipfile.unzip(stage, transform=_restore)
    except Exception as error:
        xbmc.log(f'[{TAG_PAR_SCRIPT_ID}] restore archive error: [{error}]', xbmc.LOGWARNING)
        return fail_restore(TAG_ERR_BADZIP)
    finally:
        if zipfile is not None:
            zipfile.close()

    if extracted <= 0:
        return fail_restore(TAG_ERR_BADZIP)

    # The old library is still intact while the staged archive is validated.
    if progress.is_canceled():
        cleanup(stage)
        cleanup(tmpa)
        del progress
        return TAG_ERR_ABORT

    declared_count = _declared_backup_count(bckname)
    if declared_count < 0 or extracted != declared_count:
        return fail_restore(TAG_ERR_BADZIP)

    progress.step(tla(TAG_TTL_RESTRL))
    # the members of the archive that are not library files: the provider
    # table is put back next to the library, the rest is read from the
    # archive itself and must not be unpacked into the library
    reserved = _take_reserved(stage)
    cleanup(old_path)
    if not DOS.rename(rlibpath, old_path):
        if reserved: DOS.delf(reserved)
        cleanup(stage)
        cleanup(tmpa)
        del progress
        return TAG_ERR_LIBACT

    try:
        if not DOS.mkdirs(rlibpath) or not DOS.copyfls(stage, rlibpath):
            raise OSError('restore copy failed')
        if reserved:
            # the table of this box is newer when it has one: a restore
            # must not replace it with the state of the archive
            target = DOS.join(LIB.libpath, TAG_PAR_PTYPETABLE_FILE)
            if not DOS.exists(target) and not DOS.copyf(reserved, target):
                raise OSError('restore provider table failed')
        if addon.SAVEONREST and not _copy_restore_system_files(old_path, rlibpath, maskfnc):
            raise OSError('restore system files failed')
    except Exception as error:
        if reserved: DOS.delf(reserved)
        xbmc.log(f'[{TAG_PAR_SCRIPT_ID}] restore swap failed: [{error}]', xbmc.LOGWARNING)
        cleanup(rlibpath)
        if not DOS.rename(old_path, rlibpath):
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}] restore rollback failed, library kept at [{old_path}]',
                xbmc.LOGWARNING,
            )
        cleanup(stage)
        cleanup(tmpa)
        del progress
        return TAG_ERR_LIBACT

    if reserved: DOS.delf(reserved)
    cleanup(old_path)
    cleanup(stage)
    cleanup(tmpa)
    progress.step(Empty)
    del progress
    return TAG_ERR_OK


def parse_backupname(name: str) -> tuple | str:
    if not name: return Empty
    # 1.0.16 wrote DD-MM-YY, this build writes YY-MM-DD. Disambiguate:
    #  - if the YY-MM-DD reading lands in the future, the legacy order is meant;
    #  - if its year predates the format (TAG_PAR_PORTYEAR), the legacy order
    #    is meant too (such a backup can only come from 1.0.16).
    try:
        parts = name.split(Dot)
        d = parts[2].split(Dash)
        t = parts[3].split(Dash)
        c = parts[4]
        y1_raw, m1, d1 = int(d[0]), int(d[1]), int(d[2])  # YY-MM-DD or YYYY-MM-DD
        y2_raw, m2, d2 = int(d[2]), int(d[1]), int(d[0])  # DD-MM-YY (v1.0.16)
        y1 = y1_raw if y1_raw >= 1000 else 2000 + y1_raw
        y2 = y2_raw if y2_raw >= 1000 else 2000 + y2_raw
    except (IndexError, ValueError):
        # malformed date part -> zeros date, keep parseable time/counter
        # (never a crash on stray 'atl.backup.*' files; OverflowError is
        # unlisted - int() of a str raises ValueError, never OverflowError)
        try:
            parts = name.split(Dot)
            t = parts[3].split(Dash)
            c = parts[4]
            if len(t) != 3: raise IndexError
        except (IndexError, ValueError):
            return ('2000', '00', '00', '00', '00', '00', Empty)
        return ('2000', '00', '00', t[0], t[1], t[2], c)
    if len(t) != 3:
        return ('2000', '00', '00', '00', '00', '00', Empty)
    today = time.localtime()[:3]
    if (y1, m1, d1) > today or y1 < TAG_PAR_PORTYEAR:
        y, m, day = y2, m2, d2
    else:
        y, m, day = y1, m1, d1
    try:
        date(y, m, day)
    except (ValueError, OverflowError):
        # Reject impossible calendar combinations (Feb 31, Apr 31, etc.)
        # while retaining the time/counter fields for sorting/display.
        y, m, day = 2000, '00', '00'
    return str(y), str(m).zfill(2), str(day).zfill(2), t[0], t[1], t[2], c


def _bid(name): return ''.join(parse_backupname(name)[:6])


def get_all_sort_backups() -> list | int:
    bcklist = get_all_backups()
    if isinstance(bcklist, int): return -1

    bckbids = [(_bid(file), file) for file in bcklist]
    bckbids.sort(reverse=True)
    return [file for bid, file in bckbids]


def get_all_backups() -> list | int:
    if DOS.isvfs(addon.BKUPPATH) == -1: return -1
    try:
        files = DOS.listdir(addon.BKUPPATH)[1]
    except Exception:
        return -1  # unreachable VFS degrades to "no backups"
    return [file for file in files if file.startswith(TAG_PAR_ZIPST)]


def remove_all_backups() -> int:
    if DOS.isvfs(addon.BKUPPATH) == -1: return TAG_ERR_NOBCKPATH
    bcklist = get_all_backups()
    if isinstance(bcklist, int): return TAG_ERR_NOBCKPATH
    result = TAG_ERR_OK
    for file in bcklist:
        if DOS.delf(DOS.join(addon.BKUPPATH, file)) is False:
            result = TAG_ERR_LIBACT
    return result


def remove_old_backups() -> None:
    bcklist = get_all_backups()
    if isinstance(bcklist, int): return

    keep_count = max(0, int(addon.BKUPNUM))
    if len(bcklist) <= keep_count: return

    bckbids = [(_bid(file), file) for file in bcklist]
    bckbids.sort()
    # BKUPNUM=0 means retain nothing; ``[-0:]`` would incorrectly retain all.
    wlist = [file for _bid, file in bckbids[-keep_count:]] if keep_count else []
    for file in bcklist:
        if file not in wlist and DOS.delf(DOS.join(addon.BKUPPATH, file)) is False:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}] old backup cleanup failed: [{file}]',
                xbmc.LOGWARNING,
            )


def src_renamer() -> int:
    fname = TAG_PAR_TVSPACK_FILE

    tvs_names, tvs_paths = get_all_tvs()

    if not tvs_names: return TAG_ERR_OK

    progress = CProgress(len(tvs_names), bg=addon.BGUPD)
    progress.show(tla(TAG_SET_RENAMER))
    result = TAG_ERR_OK

    try:
        for path in tvs_paths:
            tvs = CTVS.TVS(fname, path, True)
            state = tvs._state_snapshot()
            episodes, fsources, sources = tvs.get_direct()
            progress.step(norm_name(tvs.lib_name), 1)
            for src in sources:
                src_oldname = src['src_name']
                src_id = src['src_id']
                eps_name = Empty
                for eps in episodes:
                    if eps['src_id'] == src_id: eps_name = eps['new_name']; break

                if eps_name:
                    src_newname = CMP.create_name_once(eps_name, TAG_TYP_SRC, src_folder=src_oldname, season=Empty)
                    if src_newname: tvs.rensource(src_oldname, src_newname)

            if tvs.dexport() == -1:
                tvs._restore_state(state)
                result = TAG_ERR_LIBACT
                del tvs
                break
            del tvs
    except Exception as error:
        xbmc.log(f'[{TAG_PAR_SCRIPT_ID}] source renamer failed: [{error}]', xbmc.LOGWARNING)
        result = TAG_ERR_LIBACT
    finally:
        del progress
    return result


def get_tvs_plugs() -> list:
    fname = TAG_PAR_TVSPACK_FILE

    tvs_names, tvs_paths = get_all_tvs()

    if not tvs_names: return []

    prefixes = []

    for path in tvs_paths:
        tvs = CTVS.TVS(fname, path, True)
        episodes, fsources, sources = tvs.get_direct()

        for src in sources:
            prefix = call.get_url_prefix(src['src_link'])
            if prefix not in prefixes and src['src_upd']: prefixes.append(prefix)

        for frc in fsources:
            prefix = call.get_url_prefix(frc['fsrc_link'])
            if prefix not in prefixes and frc['fsrc_upd']: prefixes.append(prefix)

        del tvs

    return prefixes


def exclude_upd_plug(plugin: str) -> list | int:
    fname = TAG_PAR_TVSPACK_FILE

    tvs_names, tvs_paths = get_all_tvs()

    if not tvs_names: return []

    for path in tvs_paths:
        tvs = CTVS.TVS(fname, path, True)
        state = tvs._state_snapshot()
        episodes, fsources, sources = tvs.get_direct()

        fsources_upd = []
        sources_upd = []

        for src in sources:
            prefix = call.get_url_prefix(src['src_link'])
            if prefix != plugin and src['src_upd']: sources_upd.append(src['src_name'])

        for frc in fsources:
            prefix = call.get_url_prefix(frc['fsrc_link'])
            if prefix != plugin and frc['fsrc_upd']: fsources_upd.append(frc['fsrc_name'])

        tvs.set_upd(fsources_upd, sources_upd)
        if tvs.dexport() == -1:
            tvs._restore_state(state)
            del tvs
            return TAG_ERR_LIBACT
        del tvs

    return TAG_ERR_OK


def remtmp(progress: CProgress, stepv: int) -> None:
    tmp = DOS.join(addon.profile, TAG_PAR_TMP)
    tmpa = DOS.join(addon.profile, TAG_PAR_TMPA)

    prt = 0.0
    if DOS.exists(tmp): prt += 1
    if DOS.exists(tmpa): prt += 1
    if not prt: progress.step(tla(TAG_TTL_CLRERRDT), stepv); return

    progress.step(tla(TAG_TTL_CLRERRD), stepv / prt)
    if DOS.exists(tmp) and not DOS.remove(tmp):
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}] temporary cleanup failed: [{tmp}]',
            xbmc.LOGWARNING,
        )
    progress.step(tla(TAG_TTL_CLRERRD), stepv / prt)
    if DOS.exists(tmpa) and not DOS.remove(tmpa):
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}] temporary archive cleanup failed: [{tmpa}]',
            xbmc.LOGWARNING,
        )


def check_lib_folders(now: bool = True) -> None:
    fname = TAG_PAR_FSET_FILE

    err = False

    if now:
        oldtvsfol = LIB.tvsf
        oldmovfol = LIB.mov

    else:
        try:
            fdata = DOS.file(fname, LIB.lib, f_type=FRead)
            if isinstance(fdata, int):
                err = True
            elif persistence.has_document_header(fdata):
                decoded = persistence.decode_document(fdata, 'FSET', frozenset((1,)))
                payload = decoded[1] if decoded is not None else None
                if (not isinstance(payload, dict)
                        or not isinstance(payload.get('movies'), str)
                        or not isinstance(payload.get('tvshows'), str)):
                    raise persistence.PersistenceFormatError('FSET payload is invalid')
                oldmovfol, oldtvsfol = payload['movies'], payload['tvshows']
            else:
                payload = _parse_legacy_fset(fdata)
                if not payload:
                    err = True  # empty/corrupt fset: nothing to rename
                else:
                    oldmovfol, oldtvsfol = payload['movies'], payload['tvshows']
                    convert_state('FSET', 1, payload, fname, LIB.lib)
        except persistence.PersistenceFormatError as error:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}] malformed current fset: [{error}]',
                xbmc.LOGWARNING,
            )
            err = True
        except Exception:
            import deb
            deb.addraise(DOS.join(addon.profile, '_errors_'))
            err = True

    try:
        # The writer emits only the document, and it emits it even when the
        # read failed: an empty or torn fset has nothing to rename, but the
        # file still has to become a document for the next run.
        pack = persistence.encode_document(
            'FSET', 1, {'movies': LIB.mov, 'tvshows': LIB.tvsf})
        if DOS.file(fname, LIB.lib, pack, f_rew=True) == -1:
            err = True
    except (TypeError, ValueError, persistence.PersistenceFormatError) as error:
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}] fset persistence failed: [{error}]',
            xbmc.LOGWARNING,
        )
        err = True

    if err: return

    if (not DOS.compath(oldtvsfol, LIB.tvsf)
            and DOS.rename(oldtvsfol, LIB.tvsf) is False):
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}] TVS folder rename failed: [{oldtvsfol}]',
            xbmc.LOGWARNING,
        )
    if (not DOS.compath(oldmovfol, LIB.mov)
            and DOS.rename(oldmovfol, LIB.mov) is False):
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}] movie folder rename failed: [{oldmovfol}]',
            xbmc.LOGWARNING,
        )


def get_all_tvs() -> tuple:
    fname = TAG_PAR_TVSPACK_FILE

    tvs_names = []
    tvs_paths = []
    try:
        folder_list = DOS.listdir(LIB.tvs(Empty))[0]
    except Exception:
        return (tvs_names, tvs_paths)  # unreachable lib degrades to empty

    for fldr in folder_list:
        path = LIB.tvs(fldr)
        if DOS.exists(DOS.join(path, fname)):
            tvs_names.append(set_cap(fldr.replace(Dot, Space)))
            tvs_paths.append(path)

    return (tvs_names, tvs_paths)


def join_tvs(join_paths: list, main_tvs_path: str, new_name: str, link_table: CTVS.CLinkTable) -> tuple:
    fname = TAG_PAR_TVSPACK_FILE

    # main_tvs_path can be TAG_MNU_NEW (int) when the caller
    # picked "New TVS" but entered an empty name - TVS() would crash on it.
    if not isinstance(main_tvs_path, str):
        return TAG_ERR_INCINPUT, Empty, Empty

    if new_name:
        new_form_name = CMP.create_name_once(new_name, TAG_TYP_FOLDER)
        if not new_form_name: return TAG_ERR_INCINPUT, Empty, Empty
        main_path = LIB.tvs(new_form_name)  # sanitized name, not raw input
        # A new-name join must never silently replace an existing show.
        if DOS.exists(main_path):
            return TAG_ERR_LIB, Empty, Empty
        is_found = False
    else:
        main_path = main_tvs_path
        is_found = True

    # filter, don't mutate: remove() rewrote the caller's list in place
    join_paths = [path for path in join_paths if path != main_path]

    stage = main_path + '.join-stage'
    old_path = main_path + '.join-old'

    def cleanup(path: str) -> None:
        if path and DOS.exists(path):
            DOS.remove(path)

    cleanup(stage)
    cleanup(old_path)
    if not DOS.mkdirs(DOS.gettail(main_path)) or not DOS.mkdirs(stage):
        cleanup(stage)
        return TAG_ERR_LIB, Empty, Empty

    raw_link_table = getattr(link_table, '_table', None)
    saved_link_table = [dict(itm) for itm in raw_link_table] if isinstance(raw_link_table, list) else None
    main_tvs = None
    swapped = False
    had_old = DOS.exists(main_path)

    def fail(code: int) -> tuple:
        nonlocal swapped
        if swapped:
            cleanup(main_path)
            if had_old and DOS.exists(old_path):
                DOS.rename(old_path, main_path)
        elif had_old and DOS.exists(old_path):
            DOS.rename(old_path, main_path)
        if saved_link_table is not None:
            link_table._table = saved_link_table
        cleanup(stage)
        cleanup(old_path)
        return code, Empty, Empty

    try:
        if had_old and not DOS.copyfls(main_path, stage):
            return fail(TAG_ERR_LIBACT)

        main_tvs = CTVS.TVS(fname, main_path, is_found)
        for path in join_paths:
            target_tvs = CTVS.TVS(fname, path, True)
            main_tvs.join_tvs(target_tvs)
            link_table.chpath(target_tvs.lib_path, main_path, False)
            if not DOS.copyfls(path, stage):
                return fail(TAG_ERR_LIBACT)
            del target_tvs

        if not main_tvs.has_valid_episode_names():
            return fail(TAG_ERR_INCINPUT)

        # Write the merged pack into staging first.  The source and the

        # live destination remain untouched if serialization or VFS I/O
        # fails.
        main_tvs.lib_path = stage
        if main_tvs.dexport() == -1:
            return fail(TAG_ERR_LIBACT)
        main_tvs.lib_path = main_path

        if had_old and not DOS.rename(main_path, old_path):
            return fail(TAG_ERR_LIBACT)
        if not DOS.rename(stage, main_path):
            return fail(TAG_ERR_LIBACT)
        swapped = True

        if link_table.save() == -1:
            return fail(TAG_ERR_LIBACT)

        # Only after the destination pack and link table are durable is it
        # safe to remove source folders.  A failed cleanup leaves duplicates
        # but never destroys the only copy of a show.
        for path in join_paths:
            if DOS.exists(path) and not DOS.remove(path):
                xbmc.log(f'[{TAG_PAR_SCRIPT_ID}] join source cleanup failed: [{path}]', xbmc.LOGWARNING)
        cleanup(old_path)

        name = main_tvs.lib_name or main_tvs.lib_defname or DOS.getdir(main_path)
        return TAG_ERR_OK, main_path, name
    except Exception as error:
        xbmc.log(f'[{TAG_PAR_SCRIPT_ID}] join transaction failed: [{error}]', xbmc.LOGWARNING)
        return fail(TAG_ERR_LIBACT)
    finally:
        if main_tvs is not None:
            del main_tvs


def rebuild_link_table() -> int:
    fname = TAG_PAR_TVSPACK_FILE

    if DOS.isvfs(LIB.tvsf) == -1:
        return TAG_ERR_LIBACT

    link_table = CTVS.CLinkTable(TAG_PAR_STL_FILE, LIB.lib, load=False)

    tvs_paths = get_all_tvs()[1]

    for path in tvs_paths:
        tvs = CTVS.TVS(fname, path, Import=True)
        _, src_links, _, frc_links = tvs.get_names_and_links()
        del tvs
        for link in src_links + frc_links: link_table.add(path, link, save=False)

    if link_table.save() == -1:
        del link_table
        return TAG_ERR_LIBACT
    del link_table

    return TAG_ERR_OK


def save_tvs_upd(s_list: list, f_list: list) -> int:
    fname = TAG_PAR_TVSUPD_FILE
    def records(items):
        result = []
        for itm in items:
            name, path, pack = itm['name'], itm['path'], itm['pack']
            if not all(isinstance(value, str) for value in (name, path, pack)):
                raise persistence.PersistenceFormatError('TVSUPD text field is invalid')
            ups = itm['ups']
            if (not isinstance(ups, (list, tuple)) or len(ups) != 2
                    or not all(isinstance(value, list)
                               and all(isinstance(item, str) for item in value)
                               for value in ups)):
                raise persistence.PersistenceFormatError('TVSUPD update field is invalid')
            result.append([name, path, pack, [list(ups[0]), list(ups[1])]])
        return result
    try:
        pack = persistence.encode_document(
            'TVSUPD', 1, {'sources': records(s_list), 'folders': records(f_list)})
    except (TypeError, ValueError, persistence.PersistenceFormatError):
        return TAG_ERR_LIBACT
    return TAG_ERR_LIBACT if DOS.file(fname, LIB.lib, pack, f_rew=True) == -1 else TAG_ERR_OK


def load_tvs_upd(strict: bool = False) -> tuple:
    fname = TAG_PAR_TVSUPD_FILE

    pack = DOS.file(fname, LIB.lib, f_type=FRead)

    f_list: list = []
    s_list: list = []

    if isinstance(pack, int): return s_list, f_list

    if persistence.has_document_header(pack):
        try:
            decoded = persistence.decode_document(pack, 'TVSUPD', frozenset((1,)))
            payload = decoded[1] if decoded is not None else None
            if not isinstance(payload, dict):
                raise persistence.PersistenceFormatError('TVSUPD payload is invalid')
            def current_records(name):
                if name not in payload:
                    raise persistence.PersistenceFormatError('TVSUPD schema is incomplete')
                rows = payload[name]
                if not isinstance(rows, list):
                    raise persistence.PersistenceFormatError('TVSUPD rows are invalid')
                result = []
                for row in rows:
                    if (not isinstance(row, list) or len(row) != 4
                            or not isinstance(row[3], list) or len(row[3]) != 2
                            or not all(isinstance(value, str) for value in row[:3])
                            or not all(isinstance(value, list) and all(isinstance(item, str) for item in value)
                                       for value in row[3])):
                        raise persistence.PersistenceFormatError('TVSUPD row is invalid')
                    result.append({'name': row[0], 'path': row[1], 'pack': row[2],
                                   'ups': [list(row[3][0]), list(row[3][1])]})
                return result
            return current_records('sources'), current_records('folders')
        except persistence.PersistenceFormatError as error:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}] malformed current tvsupd: [{error}]',
                xbmc.LOGWARNING,
            )
            raise

    l_sep = TAG_PAR_TVSPACK_LSEP
    s_sep = TAG_PAR_TVSPACK_SSEP
    f_sep = TAG_PAR_TVSPACK_FSEP
    e_sep = TAG_PAR_TVSPACK_ESEP + NewLine
    p_sep = TAG_PAR_TVSPACK_PSEP + NewLine

    parts = pack.split(p_sep)
    if len(parts) != 2:
        if any(parts):
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}] malformed tvsupd framing',
                xbmc.LOGWARNING,
            )
            if strict:
                raise persistence.PersistenceFormatError('TVSUPD framing is malformed')
        return s_list, f_list  # legacy compatibility: empty/truncated -> empty
    s_list_parts, f_list_parts = parts

    def parse_records(raw: str) -> list:
        parsed = []
        for index, record in enumerate(raw.split(e_sep)):
            if not record:
                continue
            fields = record.split(f_sep)
            if len(fields) != 4:
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}] malformed tvsupd record {index}',
                    xbmc.LOGWARNING,
                )
                if strict:
                    raise persistence.PersistenceFormatError('TVSUPD record is malformed')
                continue
            name, path, pack_path, ups = fields
            up_fields = ups.split(s_sep)
            if len(up_fields) != 2:
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}] malformed tvsupd ups {index}',
                    xbmc.LOGWARNING,
                )
                if strict:
                    raise persistence.PersistenceFormatError('TVSUPD update is malformed')
                continue
            up_names = [value for value in up_fields[0].split(l_sep) if value]
            up_links = [value for value in up_fields[1].split(l_sep) if value]
            if up_names and up_links and len(up_names) != len(up_links):
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}] malformed tvsupd link count {index}',
                    xbmc.LOGWARNING,
                )
                if strict:
                    raise persistence.PersistenceFormatError('TVSUPD link count is invalid')
                continue
            parsed.append({
                'name': name, 'path': path, 'pack': pack_path,
                'ups': [up_names, up_links],
            })
        return parsed

    if s_list_parts:
        s_list = parse_records(s_list_parts)
    if f_list_parts:
        f_list = parse_records(f_list_parts)

    if s_list or f_list:
        convert_state('TVSUPD', 1, _parse_legacy_tvsupd(pack), fname, LIB.lib)

    return s_list, f_list


def clear_tvs_upd() -> int:
    ok = True
    for fname in (TAG_PAR_TVSUPD_FILE, TAG_PAR_TVSUPDNOW_FILE):
        path = DOS.join(LIB.lib, fname)
        if DOS.exists(path) and not DOS.delf(path):
            ok = False
    return TAG_ERR_OK if ok else TAG_ERR_LIBACT


def is_gl_up_process() -> bool:
    fname = TAG_PAR_TVSUPD_FILE
    fname2 = TAG_PAR_TVSUPDNOW_FILE
    return DOS.exists(DOS.join(LIB.lib, fname)) and DOS.exists(DOS.join(LIB.lib, fname2))


def updnow(updflag: bool) -> int:
    fname2 = TAG_PAR_TVSUPDNOW_FILE
    path = DOS.join(LIB.lib, fname2)
    if updflag:
        return TAG_ERR_LIBACT if DOS.file(fname2, LIB.lib, Empty, f_rew=True) == -1 else TAG_ERR_OK
    if DOS.exists(path) and not DOS.delf(path):
        return TAG_ERR_LIBACT
    return TAG_ERR_OK


def is_upd_now() -> bool:
    fname2 = TAG_PAR_TVSUPDNOW_FILE
    return DOS.exists(DOS.join(LIB.lib, fname2))


def is_no_gl_up() -> bool:
    fname = TAG_PAR_TVSUPD_FILE
    return not DOS.exists(DOS.join(LIB.lib, fname))


def rem_link_tvs_upd(path: str, link: str) -> int:
    try:
        s_list, f_list = load_tvs_upd(strict=True)
    except persistence.PersistenceFormatError:
        return TAG_ERR_LIBACT
    lfind = False
    for itm in f_list[:]:
        if itm['path'] == path:
            for idx, itm2 in enumerate(itm['ups'][1]):
                if itm2 == link:
                    itm['ups'][0].pop(idx)
                    itm['ups'][1].pop(idx)
                    lfind = True
                    break

        if not itm['ups'][0]: f_list.remove(itm)
        if lfind: break

    if s_list or f_list:
        return save_tvs_upd(s_list, f_list)
    return clear_tvs_upd()


def rename_tvs(new_name: str, tvs: CTVS.TVS, prefix: str) -> int:
    new_form_name = CMP.create_name_once(new_name, TAG_TYP_FOLDER)
    if not new_form_name: return TAG_ERR_INCINPUT

    old_path = tvs.lib_path
    old_name = tvs.lib_name
    if tvs.os_rename(new_form_name) == -1: return TAG_ERR_LIBACT
    try:
        created = tvs.os_create(prefix, overwrite=True)
    except Exception as error:
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}] rename export failed: [{error}]',
            xbmc.LOGWARNING,
        )
        created = -1
    if created == 0:
        return TAG_ERR_OK

    # os_create can roll back the .strm set, but it does not know about
    # the folder rename performed above.  Restore the old folder as one
    # transaction so linktable/library callers do not observe a half rename.
    if DOS.rename(tvs.lib_path, old_path):
        tvs.lib_path = old_path
        tvs.lib_name = old_name
    else:
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}] rename rollback failed: [{tvs.lib_path}] -> [{old_path}]',
            xbmc.LOGWARNING,
        )
    return TAG_ERR_LIBACT


def delete_tvs(tvs: CTVS.TVS, on_file=None) -> int:
    return TAG_ERR_LIBACT if tvs.os_delete(on_file=on_file) == -1 else TAG_ERR_OK


def restore_tvs(tvs: CTVS.TVS, prefix: str) -> int:
    try:
        if tvs.os_create(prefix, overwrite=True) == -1:
            return TAG_ERR_LIBACT
    except Exception as error:
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}] restore TVS export failed: [{error}]',
            xbmc.LOGWARNING,
        )
        return TAG_ERR_LIBACT
    return TAG_ERR_OK


def restore_all_tvs(prefix: str) -> int:
    fname = TAG_PAR_TVSPACK_FILE

    try:
        tvss = DOS.listdir(LIB.tvsf)[0]
    except Exception:
        return TAG_ERR_LIBACT  # unreachable lib instead of crash

    progress = CProgress(len(tvss), bg=addon.BGUPD)
    progress.show(tla(TAG_TTL_RESTOREALL))

    for deftvs in tvss:
        tvs = CTVS.TVS(fname, DOS.join(LIB.tvsf, deftvs), True)
        progress.step(norm_name(tvs.lib_name), 1)
        try:
            result = tvs.os_create(prefix, overwrite=True)
        except Exception as error:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}] restore-all TVS export failed: [{error}]',
                xbmc.LOGWARNING,
            )
            result = -1
        if result == -1:
            del tvs
            del progress
            return TAG_ERR_LIBACT
        del tvs

    del progress

    return TAG_ERR_OK


def rescan_src(
    items, tvs: CTVS.TVS, prefix: str,
    resc_season=Empty, cornum: list | None = None, ask: bool = True,
) -> int:
    """Replace the episodes of one source with what the provider holds.

    `ask=False` is for the queued rescan: a run without a user in front of
    it must not pop a modal.  The broken-link case then returns the error,
    and the task is reported instead of confirmed.
    """
    if cornum is None: cornum = []
    if len(tvs.get_eps_names_and_links_forsrc(items.vid_c_path)[0]) > len(items.vid_list_items) and not resc_season:
        src_name = tvs.get_src_name_by_link(items.vid_c_path)
        if not ask:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}] rescan of [{src_name}] is not '
                f'applied: the provider answered with fewer episodes',
                xbmc.LOGWARNING,
            )
            return TAG_ERR_BROKENLINK
        if not GUI.dlg_yn(
            tl(TAG_ERR_BROKENLINK),
            tl(TAG_ERR_BROKENLINK2) % (NewLine, src_name),
            title=norm_name(tvs.lib_name),
        ):
            return TAG_ERR_BROKENLINK

    season, _, mode = tvs.get_scr_numb_season_mode(items.vid_c_path)
    remove_src = False
    if mode: items.convert_to_folder_mode()
    if resc_season == -1:
        resc_season = season = Empty
        remove_src = True
    elif resc_season:
        season = resc_season
    state = tvs._state_snapshot()
    backups = tvs._source_file_backup(
        tvs.get_src_id(items.vid_c_path), resc_season
    )
    if backups is None:
        return TAG_ERR_LIBACT
    if tvs.os_exclude_src(
        items.vid_c_path, dexport=False, season=resc_season, remove_src=remove_src
    ) == -1:
        return TAG_ERR_LIBACT

    old_names = {eps['new_name'] + STRM for eps in state[2]}

    def rollback_rescan() -> None:
        for eps in tvs._episodes:
            name = eps['new_name'] + STRM
            if name in old_names: continue
            if not DOS.delf(DOS.join(tvs.lib_path, name)):
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}] rescan rollback left stale file: [{name}]',
                    xbmc.LOGWARNING,
                )
        tvs._restore_state(state)
        if not tvs._restore_files(backups):
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}] rescan rollback file restore incomplete: [{tvs.lib_path}]',
                xbmc.LOGWARNING,
            )

    try:
        err = add_tvs(items, tvs, prefix, season, 0, cornum, folmode=mode)
    except Exception as error:
        xbmc.log(f'[{TAG_PAR_SCRIPT_ID}] rescan replacement failed: [{error}]', xbmc.LOGWARNING)
        err = TAG_ERR_LIBACT
    if err != TAG_ERR_OK:
        rollback_rescan()
    return err




def _save_tvs_state(tvs: CTVS.TVS, state: tuple) -> int:
    if tvs.dexport() == -1:
        tvs._restore_state(state)
        return TAG_ERR_LIBACT
    return TAG_ERR_OK


def rename_src(old_name: str, new_name: str, isfrc: bool, tvs: CTVS.TVS) -> int:
    state = tvs._state_snapshot()
    if isfrc:
        tvs.renfsource(old_name, new_name)
    else:
        tvs.rensource(old_name, new_name)
    return _save_tvs_state(tvs, state)


def remove_src(link: str, isfrc: bool, tvs: CTVS.TVS, _prefix: str) -> int:
    if not isfrc:
        on_file = getattr(tvs, '_file_progress', None)
        result = tvs.os_exclude_src(link, dexport=True, on_file=on_file)
        return TAG_ERR_LIBACT if result == -1 else TAG_ERR_OK

    state = tvs._state_snapshot()
    tvs.exclude_folsource(link)
    return _save_tvs_state(tvs, state)


def add_fol_src(items, tvs: CTVS.TVS) -> int:
    state = tvs._state_snapshot()
    tvs.exclude_folsource(items.vid_c_path)
    tvs.append_fsource(items.vid_c_name, items.vid_c_path, items.vid_fol_count)
    return _save_tvs_state(tvs, state)


def upd_fol_src(items, tvs: CTVS.TVS) -> int:
    state = tvs._state_snapshot()
    tvs.reset_inum(items.vid_c_path, items.vid_fol_count)
    result = _save_tvs_state(tvs, state)
    if result != TAG_ERR_OK:
        return result
    return TAG_ERR_LIBACT if rem_link_tvs_upd(tvs.lib_path, items.vid_c_path) != TAG_ERR_OK else TAG_ERR_OK


def set_upd_src(fnames: list, snames: list, tvs: CTVS.TVS) -> int:
    state = tvs._state_snapshot()
    tvs.set_upd(fnames, snames)
    return _save_tvs_state(tvs, state)


def ren_eps(tvs: CTVS.TVS, src_id: int, new_name: str, oldname: str, prefix: str) -> int:
    # Reject unsafe/colliding names before touching the filesystem; the UI
    # already has a dedicated input-error path for this case.
    if not CTVS.is_valid_episode_name(new_name) or not tvs.can_rename_eps(
        src_id, new_name, oldname
    ):
        return TAG_ERR_INCINPUT
    if tvs.os_rename_eps(src_id, new_name, oldname, prefix) == -1:
        return TAG_ERR_LIBACT

    return TAG_ERR_OK


def remove_eps(tvs: CTVS.TVS, src_id: int, eps_name: str) -> int:
    if not CTVS.is_valid_episode_name(eps_name):
        return TAG_ERR_INCINPUT
    if tvs.os_remove_eps(src_id, eps_name) == -1:
        return TAG_ERR_LIBACT

    return TAG_ERR_OK


def add_mov(items, new_name: str, prefix: str, rawadd: bool = False) -> int:
    if not rawadd and items.vid_is_folder: return TAG_ERR_NOTFILE

    mov_name = CMP.create_name_once(new_name if new_name else items.vid_curr, TAG_TYP_PREFILE, TAG_TYP_FILE)
    if prefix:
        try:
            sv_link = prefix % (mov_name + STRM) + items.vid_link
        except TypeError:
            # a prefix without a placeholder must not kill the add -
            # fall back to the plain link instead of crashing
            xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][common] add_mov: bad prefix [{prefix}], using plain link', xbmc.LOGWARNING)
            sv_link = items.vid_link
    else:
        sv_link = items.vid_link
    DOS.mkdirs(LIB.mov)
    if DOS.isvfs(LIB.mov) == -1: return TAG_ERR_LIB
    # f_rew=True: re-adding a movie with the same name REPLACES the link -
    # without it the stale one stays while the add reports success
    if DOS.file(mov_name + STRM, LIB.mov, sv_link, FWrite, True) == -1:
        return TAG_ERR_LIBACT

    return TAG_ERR_OK


def clean_orphan_strm(tvs: CTVS.TVS, prefix: str) -> list:
    """Delete strm files the pack no longer references.

    When a provider renames a series the addon writes the new names and
    abandons the old ones, so the show folder keeps stale duplicates.  The
    pack is the source of truth, but only files carrying the addon's own
    strm wrapper are removed: a hand-made link dropped into the folder is
    never in the pack and must survive.  With CALLURL off there is no marker
    to prove ownership, so nothing is removed.
    """
    head = prefix.split('%s', 1)[0] if prefix else Empty
    if not head or not tvs.lib_path or not tvs._raw_readable:
        return []
    keep = set(tvs.get_eps_names_and_links())
    # an emptied or unreadable pack is never proof that every file is stale
    if not keep:
        return []
    removed: list = []
    for name in DOS.listdir(tvs.lib_path)[1]:
        if not name.endswith(STRM):
            continue
        stem = name[: -len(STRM)]
        if stem in keep or not CTVS.is_valid_episode_name(stem):
            continue
        content = DOS.file(name, tvs.lib_path, f_type=FRead)
        if content == -1 or not content.startswith(head):
            continue
        if DOS.delf(DOS.join(tvs.lib_path, name)):
            removed.append(name)
        else:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][common] clean_orphan_strm: cannot remove [{name}]',
                xbmc.LOGWARNING,
            )
    if removed:
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}][common] clean_orphan_strm: removed '
            f'{len(removed)} unreferenced strm [{removed}]', xbmc.LOGINFO,
        )
    return removed


def clean_orphan_strm_tree() -> list:
    """Remove strm files that no pack references, across the library.

    The per-show cleanup only runs when a show is updated, so a stray file
    that arrived with a sync - or was left behind when a provider error was
    materialised as an episode once - stayed in the library forever and
    travelled to the other box with every sync.  The pack is the source of
    truth: a file it does not name is not an episode.
    """
    prefix = (TAG_PAR_CALLURLTMPL % (addon.id, TAG_TYP_TVS, TAG_PAR_REPFN)
              if addon.CALLURL else Empty)
    if not prefix:
        return []
    try:
        dirs, _files = DOS.listdir(LIB.tvsf)
    except Exception:
        return []
    removed: list = []
    for tvsname in dirs:
        tvsfile = DOS.join(LIB.tvsf, tvsname)
        try:
            tvs = CTVS.TVS(TAG_PAR_TVSPACK_FILE, tvsfile, Import=True)
        except Exception:
            continue
        try:
            removed += clean_orphan_strm(tvs, prefix)
        except Exception:
            continue
    if removed:
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}][common] clean_orphan_strm_tree: removed '
            f'{len(removed)} unreferenced strm [{removed}]', xbmc.LOGINFO,
        )
    return removed


def add_tvs(
    items, tvs: CTVS.TVS, prefix: str,
    def_season: str = Empty, def_numb=Empty,
    cornum: list | None = None, folmode: bool = False,
) -> int:
    if cornum is None: cornum = []
    if not items.vid_list_items:
        return TAG_ERR_LISTEMPTY

    state = tvs._state_snapshot()
    old_lib_path = tvs.lib_path
    if not tvs.lib_path:
        if items.vid_path:
            tvs.lib_path = items.vid_path
        else:
            return TAG_ERR_NONAME
    file_name = CMP.Comps()
    # The name of the source is shown in the menu of the sources of THIS
    # show, so the name of the show itself is noise there - only the
    # difference between the provider folder and the name of the show
    # tells the sources of one show apart (the dub of the same season).
    src_name = CMP.create_name_once(items.vid_folder_name_def, TAG_TYP_SRC,
                                   src_folder=items.vid_c_name, season=def_season,
                                   show_name=tvs.lib_name or Empty)
    if not src_name:
        tvs._restore_state(state)
        tvs.lib_path = old_lib_path
        return TAG_ERR_INCINPUT  # never append a nameless source (mirror rename_tvs guard)
    src_id = tvs.append_source(src_name, items.vid_c_path, def_season, src_folmode=folmode, src_numb=inte(def_numb))

    # A provider that has no playback type yet would stop the first
    # playback with a question ("cannot define the playback type").  Set
    # the default one right away - the user can change it later in the
    # menu of the playback types.
    try:
        url_prefix = call.get_url_prefix(items.vid_c_path)
        if url_prefix:
            p_table = call.PlayersTable(items.vid_c_path)
            if p_table.get_p_type() == -1:
                p_table.set_p_type(url_prefix, 3)
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}] playback type of [{url_prefix}] '
                    f'set to the default one', xbmc.LOGINFO,
                )
    except Exception as error:
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}] playback type of the new source not set: '
            f'[{error}]', xbmc.LOGWARNING,
        )

    # What the source link holds decides whether episodes can be added
    # at all: a link to the series itself (not to a season) lists the
    # seasons, and seasons are not episodes.  Say it out loud - the
    # source is registered either way and the user has to know that it
    # brought no episodes with it.
    listed = len(items.vid_list_items)
    raw_items = getattr(items, 'vid_list_items_raw', items.vid_list_items)
    raw_listed = len(raw_items)
    xbmc.log(
        f'[{TAG_PAR_SCRIPT_ID}] source added: [{src_name}] link='
        f'[{items.vid_c_path}] listing items={listed} raw={raw_listed}',
        xbmc.LOGINFO,
    )
    # The listing above IS the provider's answer: `VidItems(dir_path)` read it
    # with one `Files.GetDirectory`, and the raw items are kept.  A second read
    # of the same path would be a second provider invoke, and on a Pi 3 one
    # invoke costs seconds.
    provider = [itm[1] for itm in raw_items[:3]]
    xbmc.log(
        f'[{TAG_PAR_SCRIPT_ID}] provider listing of [{items.vid_c_path}]: '
        f'{raw_listed} items [{provider}]', xbmc.LOGINFO,
    )
    if raw_listed and not listed:
        # every item of the listing was filtered out - the provider hands
        # out items that carry neither a playable flag nor a file name
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}] every item of the listing was filtered '
            f'out ({raw_listed} raw): '
            f'{[itm[1] for itm in raw_items[:3]]}',
            xbmc.LOGWARNING,
        )
    if not listed:
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}] the source link holds no items - no '
            f'episodes can be added from it.  Open the season of the '
            f'series and add the show from there.', xbmc.LOGWARNING,
        )

    CMP.create_name(file_name, TAG_TYP_PREFILE)
    maxcorn = max(cornum) if cornum else 0
    eps = 0
    for item in items.vid_list_items:
        # A provider that cannot resolve an episode answers with the show
        # listing instead of the episode.  Materialising that would put a
        # listing - not an episode - into the library, and the record would
        # travel to the other box with the pack.
        if (not CTVS.is_episode_link_of_source(item[1], items.vid_c_path)
                or CTVS.is_provider_error_title(item[0])):
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][common] skipped a non-episode item '
                f'from [{items.vid_c_path}]: [{item[1]}]',
                xbmc.LOGWARNING,
            )
            continue
        if tvs.seq or def_season:
            file_name(tvs.lib_name)
        else:
            file_name(item[0])

        season = Empty if tvs.seq else def_season
        seq = True if tvs.seq else False

        while True:
            episode = tvs.seq if tvs.seq else inte(def_numb) + eps + 1
            if not cornum: break
            if episode in cornum: break
            if episode > maxcorn: break

            if tvs.seq:
                tvs.inc_seq()
            else:
                tvs.inc_sn()
                eps += 1

        CMP.create_name(file_name, TAG_TYP_FILE, Season=season, Episode=episode, Seq=seq)
        tvs.append_episode(item[0], file_name() or Empty, item[1], src_id, season=def_season)

        eps += 1

    del file_name

    try:
        result = tvs.os_create(prefix, overwrite=True)
    except Exception:
        tvs._restore_state(state)
        tvs.lib_path = old_lib_path
        raise
    if result == -1:
        tvs._restore_state(state)
        tvs.lib_path = old_lib_path
        return TAG_ERR_LIBACT

    # the pack is written and exported - drop strm files it no longer names
    clean_orphan_strm(tvs, prefix)

    return TAG_ERR_OK


def create_name(name: str) -> str:
    if not name: return Empty
    ndir = CMP.create_name_once(name, TAG_TYP_FOLDER)
    ntvs = CMP.create_name_once(name, TAG_TYP_FOLDER, TAG_TYP_TVS)
    return ntvs if ntvs else ndir


def _looks_like_episode(path: str) -> bool:
    """Whether a local file name carries a season and an episode.

    A torrent client puts the series into the movies folder, so the folder
    alone does not tell a movie from a series - the name does.  Both
    spellings count: "S01.E01" and "1x01".
    """
    if not path:
        return False
    from resources.lib.kodi.comps import PATTERN
    name = os.path.basename(path)
    return bool(re.search(PATTERN.season_and_eps, name)
                or re.search(PATTERN.season_and_eps_x, name))


def checkfile(items, link_table: CTVS.CLinkTable, recurse: bool = False) -> tuple:
    # contract: narrows items.vid_path in place AND returns
    # (is_found, container, path, is_ol, is_movie) - setFile relies on both
    fname = TAG_PAR_TVSPACK_FILE

    is_ol = False

    container_path = items.vid_c_path
    if container_path.startswith(TAG_CON_STARTSW_EXT):
        container = TAG_CON_EXT
    elif container_path.startswith(TAG_CON_STARTSW_VID):
        container = TAG_CON_VID
    elif container_path.startswith(TAG_CON_STARTSW_PVD):
        container = TAG_CON_PVD
    else:
        container = TAG_CON_LOCAL

    is_movie = False
    if container in [TAG_CON_VID, TAG_CON_LOCAL]:
        ml_path = items.vid_link
        if (ml_path and DOS.compath_start(ml_path, LIB.mov)
                and not _looks_like_episode(ml_path)):
            is_found = False
            is_movie = True
            path = ml_path
            return (is_found, container, path, is_ol, is_movie)

    if container != TAG_CON_EXT:
        if not items.vid_is_folder:
            local_path = items.vid_path
        else:
            local_path = items.vid_path if container == TAG_CON_VID else items.vid_f_path
    else:
        local_path = Empty

    lt_path = Empty
    path = Empty  # safety net: the lt_path-missing branch with recurse=True
                  # falls through without assigning path (read at compath_start)
    is_found = False  # must be set on every path: that branch falls
                     # through without it
    link_local = link_table.find(local_path)
    link_ext = link_table.find(container_path)

    if link_local:
        lt_path = link_local
    elif link_ext:
        lt_path = link_ext

    if lt_path:
        if DOS.exists(DOS.join(lt_path, fname)):
            path = lt_path
            is_found = True
        else:
            if rebuild_link_table() == TAG_ERR_LIBACT:
                return (False, container, Empty, is_ol, is_movie)
            link_table.load()
            if not recurse: return checkfile(items, link_table, recurse=True)

    else:
        cmp_folder_name = CMP.Comps()

        if items.vid_is_folder:
            cmp_folder_name(items.vid_curr)
            CMP.create_name(cmp_folder_name, TAG_TYP_FOLDER)

            name_by_target_folder = cmp_folder_name() or Empty
        else:
            name_by_target_folder = Empty

        no_tamplate = False
        cmp_folder_name(items.vid_folder_name_def)
        CMP.create_name(cmp_folder_name, TAG_TYP_FOLDER, TAG_TYP_TVS)

        if cmp_folder_name.isempty():
            no_tamplate = True
            cmp_folder_name(items.vid_folder_name_def)
            CMP.create_name(cmp_folder_name, TAG_TYP_FOLDER)

        name_by_first = cmp_folder_name() or Empty

        cmp_folder_name(DOS.getdir(items.vid_link))
        CMP.create_name(cmp_folder_name, TAG_TYP_FOLDER)

        name_by_link = cmp_folder_name() or Empty

        # An empty name is not a show: joining it gives the root of the TV
        # Shows folder, and the VFS is then asked for "<root>/tvs.pack".  On
        # box 3 (Android) that is what produced "CreateLoader - unsupported
        # protocol(addons) in addons://install/tvs.pack": the path built from
        # an empty name is absolute on POSIX, so the relative-path probe cannot
        # name it.  A name that is not there names no show, so no path is
        # built and the VFS is not asked.
        external_path_1 = LIB.tvs(name_by_target_folder) if name_by_target_folder else Empty
        external_path_2 = LIB.tvs(name_by_first) if name_by_first else Empty
        external_path_3 = LIB.tvs(name_by_link) if name_by_link else Empty

        is_found = True
        path = Empty
        if local_path and DOS.exists(DOS.join(local_path, fname)):
            path = local_path
        elif external_path_1 and DOS.exists(DOS.join(external_path_1, fname)):
            path = external_path_1
        elif external_path_2 and DOS.exists(DOS.join(external_path_2, fname)):
            path = external_path_2
        elif external_path_3 and DOS.exists(DOS.join(external_path_3, fname)):
            path = external_path_3
        else:
            is_found = False
            path = external_path_2 if not no_tamplate else Empty

        del cmp_folder_name

    if not DOS.compath_start(path, LIB.lib) and is_found:
        is_found = False
        if container == TAG_CON_VID: is_ol = True

    items.vid_path = path

    return (is_found, container, path, is_ol, is_movie)


def global_update_check(shadbg: bool = False, empty_out: list | None = None) -> tuple:
    fname = TAG_PAR_TVSPACK_FILE

    try:
        tmplist = DOS.listdir(LIB.tvsf)[0]
    except Exception:
        return [], []  # unreachable lib degrades to no updates

    bgmode = addon.BGUPD if not shadbg else True
    progress = CProgress(len(tmplist) * 100, bg=bgmode)

    if not addon.HIDEAUPD or not addon.SILENTUPD or not addon.ALLOWSHADOW: progress.show(tla(TAG_TTL_CHKUPDGL))

    s_list = []
    f_list = []
    for itm in tmplist:
        path = LIB.tvs(itm)

        tvs = CTVS.TVS(fname, path, True)
        u_s_names, u_s_links, u_f_names, u_f_links = tvs.check_new_eps(globp=progress, globmsg=norm_name(tvs.lib_name))

        # the sources that answered nothing - the provider may have
        # dropped the series or be unreachable right now.  The caller
        # tells the user; nothing is marked and nothing is skipped.
        if empty_out is not None:
            for src_name, src_link, reason in getattr(tvs, 'empty_sources', None) or ():
                empty_out.append((tvs.lib_name, src_name, src_link, reason))

        if u_s_names:
            ustvs = dict()
            ustvs['name'] = itm
            ustvs['path'] = path
            ustvs['pack'] = DOS.join(path, fname)
            ustvs['ups'] = [u_s_names, u_s_links]
            s_list.append(ustvs)
            del ustvs

        if u_f_names:
            uftvs = dict()
            uftvs['name'] = itm
            uftvs['path'] = path
            uftvs['pack'] = DOS.join(path, fname)
            uftvs['ups'] = [u_f_names, u_f_links]
            f_list.append(uftvs)
            del uftvs

        del tvs

    del progress

    return s_list, f_list


class CSRC:
    def __init__(self, tsrc_names: list, tsrc_links: list, tfrc_names: list, tfrc_links: list) -> None:
        self.frclen = len(tfrc_names)
        self.links = tfrc_links + tsrc_links
        self.names = tfrc_names + tsrc_names
        self.remnames = [tl(TAG_MNU_SRE) + itm for itm in tfrc_names] + tsrc_names
        self.idxs = range(len(self.names))
        self._idx = -1
        self.fsidxs: list = []

    def exclude(self, link: str) -> None:
        if link in self.links:
            name = self.getlinkname(link)
            idx = self.getlinkidx(link)
            remname = tl(TAG_MNU_SRE) + name

            if not idx > self.frclen - 1:
                self.frclen -= 1
                self.remnames.remove(remname)
            else:
                self.remnames.remove(name)

            self.links.remove(link)
            self.names.remove(name)
            self.idxs = range(len(self.names))

    def __call__(self, zidx: int | list) -> None:
        if isinstance(zidx, int):
            self._idx = zidx
            self.name = self.names[zidx] if zidx != -1 else Empty
            self.link = self.links[zidx] if zidx != -1 else Empty
            self.isf = False if zidx > self.frclen - 1 else True
            self.isidx = True if zidx != -1 else False
        else:
            self.fnames = [self.names[idx] for idx in zidx if idx <= self.frclen - 1]
            self.snames = [self.names[idx] for idx in zidx if idx > self.frclen - 1]
            self.fsidxs = [idx for idx in zidx]

    def filtering(self) -> None:
        removed_links = []
        for idx in self.idxs:
            if idx == -1: continue
            if idx not in self.fsidxs: removed_links.append(self.links[idx])

        for link in removed_links:
            self.exclude(link)

    def getidxs(self, g_names: list) -> list:
        return [idx for idx in self.idxs if self.names[idx] in g_names]

    def getlinkname(self, link: str) -> str:
        for idx, itm in enumerate(self.names):
            if link == self.links[idx]: return itm
        return Empty

    def getlinkidx(self, link: str) -> int:
        for idx, itm in enumerate(self.links):
            if link == itm: return idx
        return -1

    def isnewsrc(self, link: str) -> bool:
        return False if link in self.links and self.getlinkidx(link) > self.frclen - 1 else True

    def isnewfrc(self, link: str) -> bool:
        return False if link in self.links and self.getlinkidx(link) <= self.frclen - 1 else True

    def getfrc(self) -> tuple:
        return self.names[:self.frclen], self.links[:self.frclen]

    def getsrc(self) -> tuple:
        return self.names[self.frclen:], self.links[self.frclen:]

    def srccount(self) -> int:
        return len(self.names) - self.frclen

    def nextsidx(self) -> bool:
        if self.srccount():
            self.__call__(self.frclen)
            return True
        else:
            return False

    def clone(self, nofrc: bool = False) -> CSRC:
        tsrc_names, tsrc_links = self.getsrc()

        if nofrc:
            tfrc_names = []
            tfrc_links = []
        else:
            tfrc_names, tfrc_links = self.getfrc()

        return CSRC(tsrc_names, tsrc_links, tfrc_names, tfrc_links)


### Emegrancy exit control ...
class EmgrControl:
    def __init__(self) -> None:
        self._sep_lst = TAG_PAR_TVSPACK_LSEP
        self._sep_prt = TAG_PAR_TVSPACK_PSEP + NewLine

    def _laactt_wr(self, actions: dict) -> None:
        try:
            laactt_data = persistence.encode_document(
                'LAACTT', 1,
                {'actions': [[int(key), str(value)] for key, value in actions.items()]},
            )
        except (TypeError, ValueError, persistence.PersistenceFormatError) as error:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}] laactt encode failed: [{error}]',
                xbmc.LOGWARNING,
            )
            return
        if DOS.file(TAG_PAR_LAACTT, addon.profile, laactt_data,
                    f_type=FWrite, f_rew=True) == -1:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}] laactt write failed',
                xbmc.LOGWARNING,
            )

    def _laactt_rd(self) -> dict:
        laactt_data = DOS.file(TAG_PAR_LAACTT, addon.profile, f_type=FRead)
        if isinstance(laactt_data, int): return {}
        if not laactt_data or not laactt_data.strip(): return {}
        if persistence.has_document_header(laactt_data):
            try:
                decoded = persistence.decode_document(laactt_data, 'LAACTT', frozenset((1,)))
                payload = decoded[1] if decoded is not None else None
                if not isinstance(payload, dict) or not isinstance(payload.get('actions'), list):
                    return {}
                actions = {}
                for row in payload['actions']:
                    if (not isinstance(row, list) or len(row) != 2
                            or not isinstance(row[0], int) or isinstance(row[0], bool)
                            or not isinstance(row[1], str)):
                        continue
                    actions[row[0]] = row[1]
                return actions
            except persistence.PersistenceFormatError as error:
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}] malformed current laactt: [{error}]',
                    xbmc.LOGWARNING,
                )
                return {}
        actions: dict = {}
        for rec in laactt_data.split(self._sep_prt):
            try:
                _actid, _acttime = rec.split(self._sep_lst)
                actions[int(_actid)] = _acttime
            except (ValueError, IndexError):
                continue  # skip a corrupt record, keep the rest
        if actions:
            convert_state('LAACTT', 1,
                          _parse_legacy_laactt(laactt_data),
                          TAG_PAR_LAACTT, addon.profile)
        return actions

    def set_laactt(self, act_id: int) -> None:
        actions = self._laactt_rd()
        a_rec = {act_id: time.time()}
        if not actions:
            actions = a_rec
        else:
            actions.update(a_rec)
        self._laactt_wr(actions)

    def ran_after(self, act_id: int, moment: float,
                  session_start: float = 0.0, strict: bool = False) -> bool:
        """True when `act_id` stamped at or after `moment`.

        `session_start` is the wall-clock of the current service run.  A
        LAACTT stamp older than that belongs to a previous Kodi session and
        must not be read as this session's work: the profile outlives the
        process, so without this a quick restart made the addon look
        idle until the interval expired.

        `strict` excludes the moment itself.  A caller that wrote the stamp and
        the moment in the same breath needs it: an inclusive comparison reads
        that action's own stamp as somebody else's work.
        """
        actions = self._laactt_rd()
        if not actions: return False
        laactt_time = actions.get(act_id, Empty)
        if not laactt_time: return False
        try:
            ran_at = float(laactt_time)
        except (ValueError, TypeError):
            return False  # corrupt time value degrades to "no recent run"
        if session_start and ran_at < session_start:
            return False  # previous session: not a run of this one
        return ran_at > moment if strict else ran_at >= moment

    def is_emgr_exit(self, act_id: int, period: float,
                     session_start: float = 0.0) -> bool:
        """True when `act_id` already ran within `period` seconds."""
        return self.ran_after(act_id, time.time() - period, session_start)


### Video Library CMD's ...
class VideoLib:

    def _j_remove_movie(self, mid: int) -> str:
        return self._jsex(
            '{"jsonrpc": "2.0",'
            ' "method": "VideoLibrary.RemoveMovie",'
            ' "params": {"movieid": %s}, "id": 1}' % str(mid)
        )

    def _j_get_movies(self) -> list:
        return self._js(
            '{"jsonrpc": "2.0",'
            ' "method": "VideoLibrary.GetMovies",'
            ' "params": {"properties": ["file"]}, "id": 1}',
            'movies',
        )

    def _j_remove_tvs(self, tvsid: int) -> str:
        return self._jsex(
            '{"jsonrpc": "2.0",'
            ' "method": "VideoLibrary.RemoveTVShow",'
            ' "params": {"tvshowid": %s}, "id": 1}' % str(tvsid)
        )

    def _j_get_tvss(self) -> list:
        return self._js(
            '{"jsonrpc": "2.0",'
            ' "method": "VideoLibrary.GetTVShows",'
            ' "params": {"properties": ["file"]}, "id": 1}',
            'tvshows',
        )

    def _j_remove_episode(self, epsid: int) -> str:
        return self._jsex(
            '{"jsonrpc": "2.0",'
            ' "method": "VideoLibrary.RemoveEpisode",'
            ' "params": {"episodeid": %s}, "id": 1}' % str(epsid)
        )

    def _j_get_episodes(self, tvsid: int) -> list:
        return self._js(
            '{"jsonrpc": "2.0",'
            ' "method": "VideoLibrary.GetEpisodes",'
            ' "params": {"properties": ["file"],'
            ' "tvshowid": %s}, "id": 1}' % str(tvsid),
            'episodes',
        )

    def _js(self, cmd: str, key: str) -> list:
        try:
            return json.loads(self._jsex(cmd))['result'][key]
        except (ValueError, KeyError, TypeError) as err:
            # silent [] skips library cleanup downstream - leave a trace
            xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][VideoLib] _js failed for key [{key}]: [{err}]', xbmc.LOGWARNING)
            return []

    def _jsex(self, cmd: str) -> str:
        return xbmc.executeJSONRPC(cmd)

    def _remove_movie(self, movfile: str, mov_list: list) -> bool:
        mid = -1
        for mov in mov_list:
            if DOS.compath(mov['file'], movfile): mid = mov['movieid']; break
        if mid != -1:
            self._j_remove_movie(mid)
            return True
        return False

    def remove_movie(self, movfile: str) -> bool:
        mov_list = self._j_get_movies()
        result = self._remove_movie(movfile, mov_list)
        if result: GUI.refresh()
        return result

    def remove_tvs(self, tvsfile: str) -> bool:
        tvsid = -1
        tvs_list = self._j_get_tvss()
        for tvs in tvs_list:
            if DOS.compath(tvs['file'], tvsfile): tvsid = tvs['tvshowid']; break
        if tvsid != -1:
            self._j_remove_tvs(tvsid)
            GUI.refresh()
            return True
        return False

    def remove_episode(self, tvsfile: str, epsfile: str) -> bool:
        tvs_list = self._j_get_tvss()
        result = self._remove_episode(tvsfile, epsfile, tvs_list)
        if result: GUI.refresh()
        return result

    def eviscerate_tvs(self, tvsfile: str, on_step=None) -> bool:
        tvsid = -1
        tvs_list = self._j_get_tvss()
        for tvs in tvs_list:
            if DOS.compath(tvs['file'], tvsfile): tvsid = tvs['tvshowid']; break
        if tvsid == -1: return False
        eps_list = self._j_get_episodes(tvsid)
        for eps in eps_list:
            epsid = eps['episodeid']
            self._j_remove_episode(epsid)
            if on_step is not None:
                on_step()
        GUI.refresh()
        return True

    def _remove_episode(self, tvsfile: str, epsfile: str, tvs_list: list) -> bool:
        tvsid = -1
        epsid = -1
        for tvs in tvs_list:
            if DOS.compath(tvs['file'], tvsfile): tvsid = tvs['tvshowid']; break
        if tvsid != -1:
            eps_list = self._j_get_episodes(tvsid)
            for eps in eps_list:
                if DOS.compath(eps['file'], epsfile): epsid = eps['episodeid']; break
            if epsid != -1:
                self._j_remove_episode(epsid)
                return True
        return False

    def clean_list(self, f_list: list, bg: bool = False) -> None:
        progress = CProgress(len(f_list), bg=addon.BGUPD if bg else True)
        progress.show(tl(TAG_DLG_SCLNDB))

        def is_mov(file): return DOS.compath_start(file, LIB.mov)
        def is_tvs(file): return DOS.compath_start(file, LIB.tvsf) and set_lower(file).endswith(STRM)

        mov_list = self._j_get_movies()
        tvs_list = self._j_get_tvss()
        lb = LIB.lib
        for file in f_list:
            progress.step(file.replace(lb, Empty))
            if is_mov(file): self._remove_movie(file, mov_list); continue
            if is_tvs(file): self._remove_episode(DOS.gettail(file), file, tvs_list)
        del progress

    def os_clean_tvs(self, bg: bool = False) -> None:
        dirs, f = DOS.listdir(LIB.tvsf)
        progress = CProgress(len(dirs), bg=addon.BGUPD if bg else True)
        progress.show(tl(TAG_DLG_SREMEF))
        for tvsname in dirs:
            progress.step(tvsname)
            tvsfile = DOS.join(LIB.tvsf, tvsname)
            d, files = DOS.listdir(tvsfile)
            if not files and not d:
                self.remove_tvs(tvsfile)
                DOS.remove(tvsfile)
        del progress
        GUI.refresh()

