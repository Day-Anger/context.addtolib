# tests/mock_kodi/xbmcvfs.py
"""Mock of the Kodi ``xbmcvfs`` module for standalone unit tests.

Backed by the REAL filesystem (tests use temp dirs), with two additions
that make it faithful to Kodi:

1. **The directory quirk** — ``xbmcvfs.exists()`` in Kodi returns False
   for a directory path WITHOUT a trailing slash (``/`` or ``\\``).
   The addon's ``existsVFS()`` works around this by trying 3 variants;
   the mock reproduces the quirk so tests actually exercise that logic.

2. **Virtual VFS paths** — network paths (``smb://``, ``nfs://``, ...)
   cannot exist on the local FS. Tests register them via
   ``xbmcvfs._register_vfs_path(path)``; ``exists()`` then treats them
   as existing (with the same trailing-slash quirk for directories).

Failure injection: ``xbmcvfs._fail_mkdirs(prefix)`` makes ``mkdirs``
raise for matching paths — used to test the addon's error guards.
"""

from __future__ import annotations
from typing import List, Set, Tuple

import os
import shutil

# --- special:// mapping ---------------------------------------------------
# prefix -> real base dir (tests set this via _set_special_mapping)
_special_mapping: dict = {}
# virtual (non-local) paths that "exist" — e.g. smb://server/share/
_vfs_paths: Set[str] = set()
# prefixes for which mkdirs must fail (raises OSError)
_fail_mkdirs_prefixes: List[str] = []
# roots the mock is allowed to mutate; anything else is the real filesystem
_harness_roots: List[str] = []
# mutation attempts refused by the boundary, as (api, path)
refused_writes: List[tuple] = []


def _set_special_mapping(mapping: dict) -> None:
    _special_mapping.clear()
    _special_mapping.update(mapping)
    _harness_roots.clear()
    for base in mapping.values():
        _harness_roots.append(os.path.abspath(base))


def _resolves_against_cwd(real: str) -> bool:
    """True when the path has no root of its own.

    A relative path is resolved against the process CWD. On Windows a path that
    starts with a separator but carries no drive is resolved against the CURRENT
    DRIVE ROOT - that is how a test created D:\\LIB\\Show\\tvs.pack on the
    machine: DOS.join(Empty, 'LIB', Empty, 'Show') gave '\\LIB\\Show', and the
    mock created it for real.
    """
    if not os.path.isabs(real):
        return True
    return os.name == 'nt' and not os.path.splitdrive(real)[0]


def _outside_harness(real: str) -> bool:
    """True when a mutation would land outside the test profile.

    An absolute path the test created itself (its own temp dir) is test data.
    What is not test data is a path that resolves against the CWD or the drive
    root: the mock writes through translatePath, so such a path is the machine's
    filesystem, not the test's.
    """
    if not _harness_roots:
        return False
    if not _resolves_against_cwd(real):
        return False
    resolved = os.path.abspath(real)
    return not any(resolved == root or resolved.startswith(root + os.sep)
                   for root in _harness_roots)


def _register_vfs_path(path: str) -> None:
    _vfs_paths.add(path)


def _unregister_vfs_path(path: str) -> None:
    _vfs_paths.discard(path)


def _fail_mkdirs(prefix: str) -> None:
    _fail_mkdirs_prefixes.append(prefix)


def _reset_all() -> None:
    _special_mapping.clear()
    _vfs_paths.clear()
    _fail_mkdirs_prefixes.clear()
    _harness_roots.clear()
    refused_writes.clear()


def translatePath(path: str) -> str:
    """Map special:// prefixes to real dirs; pass absolute paths through.

    The result is normalized to ``os.sep`` (Kodi returns native separators),
    so ``DOS.join()``'s separator detection sees a consistent path.
    """
    if not isinstance(path, str):
        return path
    for prefix, base in _special_mapping.items():
        if path.startswith(prefix):
            joined = os.path.join(base, path[len(prefix):].lstrip("/\\"))
            return joined.replace("/", os.sep).replace("\\", os.sep)
    return path


def _is_dir_quirk(path: str) -> bool:
    """True if the path is a directory WITHOUT a trailing slash (Kodi quirk)."""
    return os.path.isdir(path) and not path.endswith(("/", "\\"))


def exists(path: str) -> bool:
    """Kodi-faithful exists(): dirs need a trailing slash, files don't."""
    real = translatePath(path)
    if os.path.exists(real):
        return not _is_dir_quirk(real)
    # virtual VFS path (smb://, nfs://, ...) registered by the test
    if path in _vfs_paths:
        return True
    return False


def listdir(path: str) -> Tuple[List[str], List[str]]:
    """Return (dirs, files) like Kodi's xbmcvfs.listdir."""
    real = translatePath(path)
    if not os.path.isdir(real):
        return [], []
    dirs, files = [], []
    for name in os.listdir(real):
        full = os.path.join(real, name)
        if os.path.isdir(full):
            dirs.append(name)
        else:
            files.append(name)
    return dirs, files


def mkdirs(path: str) -> bool:
    """Create directories recursively; failure injection for error paths.

    real Kodi RETURNS False on failure (it does not raise); the old
    raise hid the False-return code paths of the callers.

    It also returns False when the directory ALREADY EXISTS.  Mirroring that
    matters: DOS.mkdirs treats False as fatal, and with a permissive mock
    every "second file into the same staging dir" path looked fine while the
    real box raised 'cannot create local directory'.
    """
    real = translatePath(path)
    if _outside_harness(real):
        refused_writes.append(('mkdirs', path))
        return False
    for prefix in _fail_mkdirs_prefixes:
        if real.startswith(prefix):
            return False
    if os.path.isdir(real):
        return False
    try:
        os.makedirs(real, exist_ok=False)
        return True
    except OSError:
        return False


def delete(path: str) -> bool:
    """Delete a FILE (Kodi semantics); returns False if missing."""
    real = translatePath(path)
    if _outside_harness(real):
        refused_writes.append(('delete', path))
        return False
    try:
        if os.path.isfile(real):
            os.remove(real)
            return True
        return False
    except OSError:
        return False


def rmdir(path: str) -> bool:
    """Remove an EMPTY directory; returns False if missing/non-empty."""
    real = translatePath(path)
    if _outside_harness(real):
        refused_writes.append(('rmdir', path))
        return False
    try:
        os.rmdir(real)
        return True
    except OSError:
        return False


def copy(src: str, dst: str) -> bool:
    """Copy a file; returns False on failure."""
    real_src = translatePath(src)
    real_dst = translatePath(dst)
    if _outside_harness(real_dst):
        refused_writes.append(('copy', dst))
        return False
    try:
        shutil.copy2(real_src, real_dst)
        return True
    except OSError:
        return False


def rename(src: str, dst: str) -> bool:
    real_src = translatePath(src)
    real_dst = translatePath(dst)
    if _outside_harness(real_dst) or _outside_harness(real_src):
        refused_writes.append(('rename', dst))
        return False
    try:
        os.rename(real_src, real_dst)
        return True
    except OSError:
        return False


class File:
    """File-like wrapper over a real file object (text/binary aware)."""

    def __init__(self, path: str, mode: str = "r") -> None:
        real = translatePath(path)
        self._mode = mode
        if ("w" in mode or "a" in mode or "x" in mode) and _outside_harness(real):
            # A write outside the test profile is not test data - it is the
            # machine's filesystem. Refusing here is what keeps a relative path
            # from creating files in the working tree of the box.
            refused_writes.append(('File', path))
            raise OSError(f"mock xbmcvfs.File: write outside the test profile: {path}")
        if "b" in mode:
            self._f = open(real, mode)
        else:
            self._f = open(real, mode, encoding="utf-8")

    def read(self) -> str:
        return self._f.read()

    def write(self, data) -> int:
        # Kodi's File.write() is lenient: text mode accepts bytes too
        # (CZIP.unzip() writes raw zip bytes through File.write()).
        if isinstance(data, bytes) and "b" not in self._mode:
            data = data.decode("utf-8")
        return self._f.write(data)

    def close(self) -> None:
        self._f.close()

    def __enter__(self) -> "File":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


class Stat:
    def __init__(self, path: str) -> None:
        self._st = os.stat(translatePath(path))

    def st_size(self) -> int:
        return self._st.st_size

    def st_mtime(self) -> float:
        return self._st.st_mtime
