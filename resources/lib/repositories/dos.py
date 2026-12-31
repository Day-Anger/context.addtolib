# resources/lib/repositories/dos.py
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
########## OS:

### Import modules ...
from resources.lib.constants import (
    BACKSLASH, Colon, Empty, FAppend, FRead, FORWARDSLASH, FWrite, STRM,
    TAG_PAR_SCRIPT_ID,
)
from resources.lib.utils.deecode import de, esys
from resources.lib.utils.tools import mark_library_write, set_lower
import json
import os
import time
import xbmc
import xbmcvfs
from typing import Callable, Iterator
from ..types import FileMode


### OS functions ... 
def copyf(fp_src, fp_dest):
    if _probe_relative_path(fp_src, 'copyf') or _probe_relative_path(fp_dest, 'copyf'):
        return False
    return xbmcvfs.copy(fp_src, fp_dest)


def delf(path):
    if _probe_relative_path(path, 'delf'):
        return False
    ok = xbmcvfs.delete(path)
    # A library file that is gone is a change the scan has to see: the record
    # of a removed episode stays in the database until a scan or a clean.
    if ok and path.endswith(STRM):
        mark_library_write(gettail(path))
    return ok


def rmdir(path): 
    if _probe_relative_path(path, 'rmdir'):
        return False
    if not exists_vfs(path): return True
    return xbmcvfs.rmdir(path)


def listdir(path):
    if _probe_relative_path(path, 'listdir'):
        return [], []
    return xbmcvfs.listdir(path)


def split(path): return os.path.split(path)


def getdir(path): return os.path.split(unsl(path))[1]


def gettail(path): return os.path.split(unsl(path))[0]


def rename(path, new_path):
    if _probe_relative_path(path, 'rename') or _probe_relative_path(new_path, 'rename'):
        return False
    ok = xbmcvfs.rename(path, new_path)
    # A renamed library file is a change the scan has to see on both sides: the
    # record of the old name is gone from the disk, and the new name has no
    # record until something scans it.
    if ok:
        if path.endswith(STRM):
            mark_library_write(gettail(path))
        if new_path.endswith(STRM):
            mark_library_write(gettail(new_path))
    return ok


def stat(path):
    _probe_relative_path(path, 'stat')
    return xbmcvfs.Stat(path)


def isvfs(path: str) -> int:
    if not exists_vfs(path): return -1
    if os.path.exists(path): return 0
    return 1


def unsl(path: str) -> str:
    if not path: return Empty
    return path[0:-1] if path[-1] in [FORWARDSLASH, BACKSLASH] else path


def pathsep(path: str) -> str:
    return FORWARDSLASH if path.find(FORWARDSLASH) != -1 else os.sep


def convpath(path: str, sep: str) -> str:
    repsep = os.sep if sep != os.sep else FORWARDSLASH
    return path.replace(repsep, sep)


def del_files_list(flist: list, maskfn: Callable[[str], bool] | None = None) -> bool:
    ok = True
    for file in flist:
        if maskfn is not None and not maskfn(file): continue
        if not delf(file):
            ok = False
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}] DOS del_files_list failed: [{file}]',
                xbmc.LOGWARNING,
            )
    return ok


def join(*args: str) -> str:
    # jede() was a py2-era identity map - on py3 it is a no-op
    # and the map was exhausted by the any() below anyway; join the raw
    # args directly
    sep = FORWARDSLASH if any(FORWARDSLASH in j for j in args) else os.sep
    jr = sep.join(args)
    if sep == FORWARDSLASH:
        jr = jr.replace(BACKSLASH, FORWARDSLASH)
    bdlsep = sep + sep
    protx = Colon + FORWARDSLASH + FORWARDSLASH
    protx_ = Colon + Colon
    jr = jr.replace(protx, protx_)
    jr = jr.replace(bdlsep, sep)
    jr = jr.replace(protx_, protx)
    # Only an empty BASE is the fault.  An empty trailing name is not: joining
    # a directory with '' is the directory itself (LIB.tvs(Empty) is how the
    # code names the TV Shows root, and box 3 logged that as an empty base).
    if args and not args[0] and not _is_relative(jr):
        _name_empty_base(args, jr)
    return jr


def mkdirs(path: str) -> bool:
    """Ensure `path` exists as a directory.

    xbmcvfs.mkdirs() reports False when the directory is ALREADY there, so
    treating its result as authoritative made every caller fail the second
    time it used a staging directory.  Live effect: the first file dropped
    into a sync staging dir, the second one raised
    'cannot create local directory'.  Every call site means "make sure it
    exists", so the existence check belongs here rather than in 15 places.
    """
    if _probe_relative_path(path, 'mkdirs'):
        return False
    if path and exists_vfs(path):
        return True
    try:
        if bool(xbmcvfs.mkdirs(esys(de(path)))):
            return True
    except Exception as e:
        xbmc.log(f'[{TAG_PAR_SCRIPT_ID}] DOS mkdirs failed: [{path}] [{e}]', xbmc.LOGWARNING)
        return False
    # a concurrent creator may have won the race; only a real failure is False
    return bool(path) and exists_vfs(path)


def is_templ(file, template) -> bool:
    """Whether a name belongs to the template of a transfer.

    One rule for every caller: the backup, the library sync and the unpacking
    all ask the same question, and a file outside the template is not carried.
    """
    for tmpl in template:
        if file.find(tmpl) != -1:
            return True
    return False


def copyfls(path_src: str, path_dst: str, move: bool = False, template: list | None = None) -> bool:
    ok = True
    src_dir_list, src_fls_list = listdir(path_src)
    for drs in src_dir_list:
        src_sub_dir = join(path_src, drs)
        dst_sub_dir = join(path_dst, drs)
        mkdirs(dst_sub_dir)
        if not copyfls(src_sub_dir, dst_sub_dir, move, template=template): ok = False

    for fls in src_fls_list:
        if template and not is_templ(fls, template): continue
        src_fl = join(path_src, fls)
        dst_fl = join(path_dst, fls)
        succ = copyf(src_fl, dst_fl)
        if not succ:
            ok = False
            xbmc.log(f'[{TAG_PAR_SCRIPT_ID}] DOS copyfls failed: [{src_fl}] -> [{dst_fl}]', xbmc.LOGWARNING)
        elif move and not delf(src_fl):
            ok = False
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}] DOS copyfls move delete failed: [{src_fl}]',
                xbmc.LOGWARNING,
            )

    if move and not rmdir(path_src): ok = False
    return ok


def remove(path: str, del_dir: bool = True, maskfn: Callable[[str, str], bool] | None = None,
           on_file: Callable[[str], None] | None = None) -> bool:
    if not exists_vfs(path): return True
    try:
        dir_list, fls_list = listdir(path)
    except Exception:
        return False  # unreadable dir instead of propagating
    ok = True
    for fls in fls_list:
        if maskfn is not None and not maskfn(path, fls): continue
        if not delf(join(path, fls)):
            ok = False
        elif on_file is not None:
            on_file(fls)
    for drs in dir_list:
        if not remove(join(path, drs), maskfn=maskfn, on_file=on_file): ok = False
    if del_dir and not rmdir(path): ok = False
    return ok


def walk(path: str) -> Iterator[tuple[str, list, list]]:
    dirs, files = listdir(path)
    if dirs:
        for dir in dirs:
            for sub in walk(join(path, dir)):
                yield sub
    yield path, dirs, files


def scan_walk(path: str) -> Iterator[str]:
    dirs, files = listdir(path)
    if dirs:
        for dir in dirs:
            for sub in scan_walk(join(path, dir)):
                yield sub

    for file in files:
        yield join(path, file)


def file2(full_path: str, f_content: str = Empty, f_type: FileMode = FWrite, f_rew: bool = True) -> str | int:
    return file(Empty, Empty, f_content=f_content, f_type=f_type, f_rew=f_rew, full_path=full_path)


def file(
    f_name: str, f_path: str, f_content: str = Empty,
    f_type: FileMode = FWrite, f_rew: bool = True,
    full_path: str = Empty,
) -> str | int:
    if full_path:
        path = full_path
    else:
        if not f_name: return -1
        if not f_path:
            # A file name with no directory is not a path: Kodi resolves it
            # against the running script.  Returning -1 silently here is why
            # the "unsupported protocol(script)" warning had no line naming
            # who passed the name alone.
            _probe_relative_path(f_name, 'file')
            return -1
        path = join(f_path, f_name)

    # A relative path would be resolved by Kodi against the running
    # script - the file would be missing and the error would be Kodi's
    # "unsupported protocol(script)" instead of ours.
    if _probe_relative_path(path, 'file'):
        return -1

    if exists(path):
        if f_type in (FWrite, FAppend) and not f_rew:
            return -1
    else:
        if f_type == FRead: return -1
        # A write killed between "original moved aside" and "staged file
        # published" leaves `.bak` as the only copy and no destination.  A
        # fresh file written over it strands that copy, and a leftover `.bak`
        # blocks every later rewrite of the path.  Put the last good copy back
        # first and let the atomic rewrite take it from there.
        if f_type in (FWrite, FAppend):
            interrupted = path + '.bak'
            if exists(interrupted) and rename(interrupted, path):
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}] DOS restored an interrupted write: [{path}]',
                    xbmc.LOGWARNING,
                )

    data = Empty

    # Atomic rewrite: stage the new file, move the old file aside, then
    # publish the staged file.  The rollback path matters on VFS backends
    # where rename() does not replace an existing destination.
    if f_type in (FWrite, FAppend) and exists(path):
        tmp_path = path + '.tmp'
        backup_path = path + '.bak'
        ofile = None
        keep_tmp = False
        try:
            ofile = xbmcvfs.File(esys(de(tmp_path)), FWrite)
            write_result = ofile.write(f_content)
            if write_result is False or write_result is None:
                return -1
            ofile.close()
            ofile = None
            # A stale .bak would make the next rename fail on backends that
            # do not replace an existing destination.  Refuse before moving
            # the only known copy aside.
            if not delf(backup_path) and exists_vfs(backup_path):
                # The backend refused the delete.  Moving the leftover out of
                # the way keeps the swap possible; refusing here is what left
                # `laactt` unwritable for good on a box whose run was killed
                # between the two renames.
                stale_path = '%s.stale-%d' % (backup_path, int(time.time()))
                if rename(backup_path, stale_path):
                    xbmc.log(
                        f'[{TAG_PAR_SCRIPT_ID}] DOS moved a stale backup aside: '
                        f'[{stale_path}]', xbmc.LOGWARNING,
                    )
                else:
                    xbmc.log(
                        f'[{TAG_PAR_SCRIPT_ID}] DOS stale backup blocks rewrite: [{backup_path}]',
                        xbmc.LOGWARNING,
                    )
                    return -1
            if not rename(path, backup_path):
                return -1
            if not rename(tmp_path, path):
                if not rename(backup_path, path):
                    keep_tmp = True
                    xbmc.log(
                        f'[{TAG_PAR_SCRIPT_ID}] DOS rollback failed: original [{backup_path}], '
                        f'new content [{tmp_path}]',
                        xbmc.LOGWARNING,
                    )
                return -1
            if not delf(backup_path) and exists_vfs(backup_path):
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}] DOS stale backup left after publish: [{backup_path}]',
                    xbmc.LOGWARNING,
                )
        except Exception:
            return -1
        finally:
            if ofile is not None:
                try:
                    ofile.close()
                except Exception:
                    pass
            if exists(tmp_path) and not keep_tmp:
                delf(tmp_path)
        if f_type in (FWrite, FAppend) and path.endswith(STRM):
            mark_library_write(gettail(path))
        return data

    ofile = None
    try:
        _probe_relative_path(path, 'file')
        ofile = xbmcvfs.File(esys(de(path)), f_type)
        if f_type in (FWrite, FAppend):
            write_result = ofile.write(f_content)
            if write_result is False or write_result is None:
                return -1
        elif f_type == FRead:
            data = ofile.read()
        ofile.close()
        ofile = None
    except Exception:
        return -1
    finally:
        if ofile is not None:
            try:
                ofile.close()
            except Exception:
                pass
    if f_type in (FWrite, FAppend) and path.endswith(STRM):
        mark_library_write(gettail(path))
    return data


def compath(path1: str, path2: str) -> bool:
    return set_lower(unsl(path1)) == set_lower(unsl(path2))


def compath_start(path1: str, path2: str) -> bool:
    def boundary(path: str) -> str:
        value = set_lower(path or Empty).replace(BACKSLASH, FORWARDSLASH)
        drive_root = len(value) == 3 and value[1] == ':' and value.endswith(FORWARDSLASH)
        while len(value) > 1 and value.endswith(FORWARDSLASH) and not drive_root:
            value = value[:-1]
        return value

    child = boundary(path1)
    parent = boundary(path2)
    if not parent:
        return False
    prefix = parent if parent.endswith(FORWARDSLASH) else parent + FORWARDSLASH
    return child == parent or child.startswith(prefix)


def _is_relative(path: str) -> bool:
    """True when Kodi would resolve the path against the running script.

    A path without a drive and without a protocol is relative: Kodi
    resolves it against the base of the running script and the result is
    "script://<addon id>/<file>" - every read of it fails with
    "unsupported protocol(script)".

    A path that has nothing before its first separator is the same fault with
    the base dropped: in this code it is what joining an empty directory gives
    (DOS.join(Empty, name)), and Kodi still resolves it against the current
    add-on - the live logs show the same bare name resolved as
    "script://context.addtolib/tvs.pack" on one run and
    "addons://install/tvs.pack" on another.  Counting it as a missing base is
    what makes the caller nameable.  A UNC path (\\\\server\\share) is a real
    absolute path and stays as it is.
    """
    if not path or '://' in path:
        return False
    if len(path) > 1 and path[1] == Colon:
        return False  # C:\... - absolute
    if path[0] in (BACKSLASH, FORWARDSLASH):
        if len(path) > 1 and path[1] in (BACKSLASH, FORWARDSLASH):
            return False  # UNC: \\server\share
        # On POSIX a single leading separator is a real absolute path: the
        # profile of box 3 (Android) is /storage/emulated/0/... and every
        # path of it was read as a missing base, so exists answered False
        # and file answered -1 - the lock could not be created and every
        # action of the service was skipped. Only on Windows a leading
        # separator means the drive was dropped.
        return os.sep == BACKSLASH
    return not os.path.isabs(path)


def is_relative(path: str) -> bool:
    """True when Kodi would resolve the path against the running script."""
    return _is_relative(path)


def probe_relative(path: str, api: str) -> bool:
    """Public entry to the relative-path probe for callers outside DOS.

    A module that touches the VFS on its own (translatePath, os.utime) has to
    refuse a relative path the same way DOS does, otherwise Kodi resolves it
    against the running script and the failure is reported as
    "unsupported protocol(script)" without naming anyone.
    """
    return _probe_relative_path(path, api)


def _probe_relative_path(path: str, api: str) -> bool:
    """Log the caller of a relative path - and refuse the path.

    The path itself never says who asked for it, so the stack is logged.
    The call is refused: Kodi would answer with the script protocol and
    the file would be missing anyway.
    """
    if not _is_relative(path):
        return False
    import traceback
    xbmc.log(
        f'[{TAG_PAR_SCRIPT_ID}][dos] RELATIVE path in {api}: [{path}]',
        xbmc.LOGWARNING,
    )
    xbmc.log(
        ''.join(traceback.format_stack()[-9:]), xbmc.LOGWARNING,
    )
    return True


def _name_empty_base(args, joined: str) -> None:
    """Name the caller that joined an empty base on a POSIX box.

    The base is the first argument.  An empty name after a real base is not a
    missing base: `join(dir, '')` is the directory itself, and `LIB.tvs(Empty)`
    is how this code names the TV Shows root.

    On POSIX the result of a join with an empty base is an absolute path at the
    root of the filesystem, so the path carries no evidence of the missing base
    and the relative-path probe cannot name anyone. It is named where the path is
    built. On Windows the joined path is still relative and the probe at the use
    site names the caller, so this stays quiet there.
    """
    import traceback
    xbmc.log(
        f'[{TAG_PAR_SCRIPT_ID}][dos] EMPTY base in join: [{joined}] '
        f'from {list(args)}', xbmc.LOGWARNING,
    )
    xbmc.log(
        ''.join(traceback.format_stack()[-9:]), xbmc.LOGWARNING,
    )


def exists_vfs(path: str) -> bool:
    def _exists(path):
        try:
            if _probe_relative_path(path, 'exists_vfs'):
                return False
            result = xbmcvfs.exists(esys(de(path)))
        except Exception:
            result = False
        return bool(result)

    if _exists(path) or _exists(path + BACKSLASH) or _exists(path + FORWARDSLASH):
        return True
    return False


def exists(path: str) -> bool:
    # cheap fast path first - the full parent-listing fallback
    # below (up to 4 listdir rounds) made bulk operations O(n^2)
    try:
        if _probe_relative_path(path, 'exists'):
            return False
        if xbmcvfs.exists(esys(de(path))): return True
    except Exception:
        pass

    def _get_elements(tg_path):
        tg_path = xbmcvfs.translatePath(tg_path)
        if os.path.exists(tg_path):
            if os.path.isdir(tg_path):
                list_of_dir = listdir(tg_path)
                elements = list_of_dir[0] + list_of_dir[1]
            else:
                elements = []
        else:
            return None
        return elements

    path_low = set_lower(path)
    base_path = gettail(path)
    base_path_low = gettail(path_low)
    element = getdir(path_low)

    if _get_elements(path): return True
    if _get_elements(path_low): return True

    elements = _get_elements(base_path)
    if not elements:
        elements = _get_elements(base_path_low)
        if not elements: return False

    low_elements = [set_lower(itm) for itm in elements]
    return element in low_elements


### JSP functions ...
def _jsp_path(dir_path: str) -> str:
    # escape the path for embedding into a JSON string literal: a path with
    # '"' or '\' makes the command invalid, and the source scans as empty.
    # json.dumps adds the surrounding quotes - the template already has them,
    # so strip them.
    return json.dumps(dir_path)[1:-1]

# jexists removed - dead code (zero callers since the port; the early
# return bug was fixed but the function stayed unused)

