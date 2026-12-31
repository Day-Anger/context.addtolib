# resources/lib/repositories/zip.py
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
########## ZIP:

### Import modules ...
from resources.lib.constants import Empty, FWrite, TAG_PAR_SCRIPT_ID
from zipfile import ZipFile
from zipfile import ZipInfo
from zipfile import ZIP_DEFLATED
from resources.lib.kodi.progress import CProgress
import resources.lib.repositories.dos as DOS
import time
import xbmc
import xbmcvfs


def _transform_wants_name(transform) -> bool:
    """Whether the transform accepts the member name as a second argument.

    The restore transform needs it: a delimiter member carries no kind header,
    so the name is the only thing that says which parser to use. The path
    transform takes the data alone and is called as it always was.
    """
    return getattr(transform, '__code__', None) is not None and \
        transform.__code__.co_argcount > 1
import os
from pathlib import Path
from typing import Literal

# Fixed member timestamp for a content-addressed pack.  The ZIP member grid
# is 2 seconds and ZipInfo.date_time is a local time, so a member stamp
# must never be the carrier of a file's mtime - the manifest carries it.
PACK_STAMP = (1980, 1, 1, 0, 0, 0)


class CZIP:

    def __init__(self, zipfilepath: str, fmode: Literal['r', 'w', 'x', 'a'] = FWrite) -> None:
        self._zipfile = ZipFile(zipfilepath, fmode)

    def __del__(self) -> None:
        # guard - if the ZipFile constructor raised (e.g. BadZipFile), there
        # is no self._zipfile, and __del__ must not raise a second time
        if not hasattr(self, '_zipfile'): return
        try:
            self.close()
        except Exception:
            pass

    def zipdir(self, path: str, progress: CProgress, ttl: str = Empty, template: list | None = None, transform=None,
               deterministic: bool = False, content_map: dict | None = None) -> int:
        flcount = 0
        def _raise_walk_error(error: OSError) -> None:
            raise error
        # Preserve the historical empty-backup result for a missing root;
        # once a root exists, traversal errors in any child must be fatal.
        if not os.path.exists(path):
            return 0
        arch = [itm for itm in os.walk(path, onerror=_raise_walk_error)]
        if not arch:
            # an empty/unreadable walk must not ZeroDivisionError
            return 0
        if deterministic:
            # a content-addressed pack must not depend on the order the
            # filesystem happens to hand the names out
            arch = [(root, sorted(dirs), sorted(files)) for root, dirs, files in arch]
            arch.sort(key=lambda itm: itm[0])
        substep = 100.0 / len(arch)
        for root, dirs, files in arch:
            lenf = len(files)
            if lenf: stepv = substep / lenf
            else: progress.step(ttl, substep)
            for file in files:
                progress.step(ttl if ttl else file, stepv)
                if template and not self.is_templ(file, template): continue
                fullpath = os.path.join(root, file)
                # prefix-strip, not replace-all: the same substring can occur
                # later in a name, and replacing it corrupts the name
                base = (fullpath[len(path):].lstrip('/\\')
                        .encode('utf-8', 'surrogateescape')
                        .decode('utf-8', 'surrogateescape'))
                if self.add_file(base, fullpath, transform=transform,
                                 stamp=PACK_STAMP if deterministic else None,
                                 content=(content_map or {}).get(fullpath)) == -1:
                    return -1
                flcount += 1

        # no `del progress` - the caller keeps stepping it afterwards;
        # deleting the local name only misled readers about ownership
        return flcount

    def add_file(self, name: str, fullpath: str, transform=None, stamp=None,
                 content: bytes | None = None) -> int:
        """Write one member.

        `stamp` overrides the member timestamp.  A content-addressed pack
        uses a fixed one: the ZIP member grid is 2 seconds and date_time is
        a local time, so neither may influence the archive bytes.

        `content` is the member body when the caller already knows it: the
        library keeps every episode in the pack of its show as well, and the
        backup generates the `.strm` member from that record instead of
        opening 1800 small files (see `common._derived_strm_contents`).  The
        mtime still comes from the file: the member timestamp is the age of
        the file on disk.
        """
        zinfo = ZipInfo(
            name,
            stamp if stamp is not None else time.localtime(os.path.getmtime(fullpath))[0:6],
        )
        # Here you should set zinfo.external_attr to store
        # Unix permission bits and set the compression_type
        # Both are optional and not a subject of your problem. But just as notice.
        # compress_type is NOT optional in practice: a ZipInfo defaults
        # to ZIP_STORED, so writestr stored every member uncompressed
        # and the archive came out 48% LARGER than the files it held
        # (1288 entries x ~197 bytes of per-entry overhead on a 527 KB
        # payload).  Deflate brings the same tree to 480 KB.
        zinfo.compress_type = ZIP_DEFLATED
        zinfo.flag_bits |= 0x800  # Set 11th bit to 1, announce the UTF-8 filenames.
        if content is not None:
            data = content
        else:
            with open(fullpath, "rb") as f:
                data = f.read()
        if transform:
            data = transform(data)
        self._zipfile.writestr(zinfo, data)
        return 0


    def is_templ(self, file: str, template: list) -> bool:
        for tmpl in template:
            if file.find(tmpl) != -1: return True
        return False

    def _member_name(self, file_info) -> str:
        """The member name, restored from a legacy cp437 entry if needed."""
        if not (file_info.flag_bits & 0x800):
            # filename is not encoded with utf-8
            name_as_bytes: bytes = file_info.orig_filename.encode("cp437")
            name_as_str: str = name_as_bytes.decode('utf-8', errors='replace')
            if '\ufffd' in name_as_str:
                # raw bytes were neither UTF-8 nor ASCII (e.g. legacy cp1251
                # archives from the py2 era) - names are restored lossy
                xbmc.log(f'[{TAG_PAR_SCRIPT_ID}] CZIP unzip: filename restored with replacements: [{name_as_str}]',
                         xbmc.LOGWARNING)
            return name_as_str
        return file_info.filename

    def _safe_members(self, wanted: set | None = None) -> tuple[list, bool]:
        """The members that may be written, and whether an unsafe one was
        skipped.  The full and the subset extraction run exactly these
        checks - the subset must not be a way around them."""
        safe: list = []
        unsafe_seen = False
        seen_paths = set()
        for file_info in self._zipfile.infolist():
            name_as_str = self._member_name(file_info)
            # zip-slip sanitization - reject entries whose name
            # escapes the target root (no os.path.normpath: it mangles VFS
            # paths like smb:// on Windows)
            _parts = name_as_str.replace('\\', '/').split('/')
            if name_as_str.startswith('/') or ':' in _parts[0] or '..' in _parts:
                xbmc.log(f'[{TAG_PAR_SCRIPT_ID}] CZIP unzip: skipped unsafe entry [{name_as_str}]', xbmc.LOGWARNING)
                unsafe_seen = True
                continue
            if name_as_str.endswith('/'):
                continue  # directory entries are created implicitly by mkdirs

            normalized_name = os.path.normcase(name_as_str.replace('\\', '/'))
            if normalized_name in seen_paths:
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}] CZIP unzip: duplicate entry [{name_as_str}]',
                    xbmc.LOGWARNING,
                )
                unsafe_seen = True
                continue
            seen_paths.add(normalized_name)
            if wanted is not None and normalized_name not in wanted:
                continue
            safe.append((file_info, name_as_str))
        return safe, unsafe_seen

    def _extract_member(self, path: str, file_info, name_as_str: str, transform=None) -> int:
        fullpath = DOS.join(path, name_as_str)  # path + name_as_str
        # An empty path here leaves the bare name: Kodi resolves it against the
        # running add-on and the write fails with "unsupported protocol(addons)"
        # without naming anyone, so the path is refused the same way DOS refuses
        # it everywhere else.
        if DOS.probe_relative(fullpath, 'unzip'):
            return -1
        fo = Path(fullpath.encode('utf-8', 'surrogateescape').decode('utf-8', 'surrogateescape'))
        if not os.path.exists(os.fsdecode(fo.parent)):
            if not xbmcvfs.mkdirs(str(fo.parent)):
                xbmc.log(f'[{TAG_PAR_SCRIPT_ID}] CZIP unzip mkdirs error: [{fo.parent}]', xbmc.LOGWARNING)
                return -1

        try:
            with xbmcvfs.File(fullpath, 'w') as output_file:
                # open() by ZipInfo, not by name: for legacy entries without
                # the UTF-8 flag the internal name map is keyed by the raw
                # cp437-decoded name, which never equals the reconstructed
                # name_as_str -> KeyError.
                with self._zipfile.open(file_info) as member:
                    data = member.read()
                if transform:
                    # A transform that takes the member name can tell which
                    # state file it is looking at; the path transform does not
                    # need it and is called with the data alone.
                    data = (transform(data, name_as_str)
                            if _transform_wants_name(transform) else transform(data))
                if output_file.write(data) is False:
                    return -1
        except Exception as error:
            xbmc.log(f'[{TAG_PAR_SCRIPT_ID}] CZIP unzip write error: [{error}]', xbmc.LOGWARNING)
            return -1
        return 0

    def unzip(self, path: str, transform=None) -> int:
        members, unsafe_seen = self._safe_members()
        extracted = 0
        for file_info, name_as_str in members:
            if self._extract_member(path, file_info, name_as_str, transform) == -1:
                return -1
            extracted += 1
        return -1 if unsafe_seen else extracted

    def unzip_subset(self, path: str, names, transform=None) -> int:
        """Extract only the named members.

        The same guards as the full extraction apply - a subset must not be
        a way around the zip-slip, duplicate or cp437 checks.
        """
        wanted = {os.path.normcase(str(name).replace('\\', '/')) for name in names}
        members, unsafe_seen = self._safe_members(wanted)
        extracted = 0
        for file_info, name_as_str in members:
            if self._extract_member(path, file_info, name_as_str, transform) == -1:
                return -1
            extracted += 1
        return -1 if unsafe_seen else extracted



    def crc(self) -> bool:
        try: rc = self._zipfile.testzip() is None
        except Exception as e:
            xbmc.log(f'[{TAG_PAR_SCRIPT_ID}] CZIP crc failed: [{e}]', xbmc.LOGWARNING)
            rc = False
        return rc

    def close(self) -> None:
        self._zipfile.close()

