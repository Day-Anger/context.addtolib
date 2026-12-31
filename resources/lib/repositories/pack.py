# resources/lib/repositories/pack.py
"""Format 4: the index (manifest) and the packs that carry the library.

Two objects, two jobs:

* **the manifest** is the index and the commit point.  It names the pack
  that holds each directory and carries the per-file fingerprints
  (mtime, size, md5).  The mtimes live here, not in the pack.
* **a pack** is a content container for one directory.  Its member
  timestamps are fixed, so the archive bytes depend on the content alone,
  and the file times are applied from the manifest when it is unpacked.

The pack is named after the *logical* content, not after its bytes: the
deflate output depends on the zlib build, so two boxes can pack the same
content into different archives.  The manifest names the pack, so the name
has to come out the same on both sides.
"""

from __future__ import annotations

import hashlib
import os
from typing import Any

import xbmcvfs
import xbmc

from resources.lib import persistence
from resources.lib.constants import Empty, TAG_PAR_SCRIPT_ID
from resources.lib.repositories import dos as DOS
from resources.lib.repositories.zip import CZIP, PACK_STAMP

# Set once, when the filesystem refuses a file time: every later refusal is
# the same fact and would only flood the log with one line per file.
_mtime_refused = False

PACK_KIND = 'ATL-PACK'
PACK_VERSION = 1


def content_digest(files: dict) -> str:
    """Identity of one directory's content.

    Derived from the per-file fingerprints, not from the archive bytes.
    """
    digest = hashlib.sha1()
    for name in sorted(files):
        _mtime, size, md5 = files[name]
        digest.update(f'{name}\0{size}\0{md5}\n'.encode('utf-8'))
    return 'sha1:' + digest.hexdigest()


def portable_digest(data: bytes) -> str:
    """The content hash of a file in its PORTABLE form.

    The portable form is what the packs store: the library root replaced
    by a placeholder and the separators normalised.  Two boxes hold the
    same library at different paths and spell the separators differently,
    so the hash of the raw local bytes differs and every sync wants to
    re-upload everything.  Hashing the portable form makes both sides
    agree - it is the same discipline the backups already use.
    """
    from resources.lib.common import _portable
    return hashlib.md5(_portable(data)).hexdigest()


def pack_path(pack_dir: str, pack_name: str) -> str:
    """Cloud path of a pack: <pack_dir>/<name>.zip"""
    return DOS.join(pack_dir, pack_name + '.zip')


class PackManifest:
    """The format-4 index."""

    def __init__(self, generation: int = 0, legacy_frozen_at: str = Empty):
        self.generation = int(generation)
        self.legacy_frozen_at = legacy_frozen_at
        # rel dir -> {'pack': name, 'files': {name: (mtime, size, md5)}}
        self.dirs: dict[str, dict] = {}

    # -- model -------------------------------------------------
    def set_dir(self, rel_dir: str, pack_name: str, files: dict) -> None:
        self.dirs[rel_dir] = {'pack': pack_name, 'files': dict(files)}

    def get_dir(self, rel_dir: str):
        return self.dirs.get(rel_dir)

    def files_of(self, rel_dir: str) -> dict:
        entry = self.dirs.get(rel_dir)
        return dict(entry['files']) if entry else {}

    def pack_of(self, rel_dir: str) -> str:
        entry = self.dirs.get(rel_dir)
        return entry['pack'] if entry else Empty

    def dir_names(self) -> list:
        return sorted(self.dirs)

    def all_files(self) -> dict:
        """Every file of the library, keyed by its library-relative path."""
        out = {}
        for rel_dir, entry in self.dirs.items():
            for name, fp in entry['files'].items():
                key = ('%s/%s' % (rel_dir, name)) if rel_dir else name
                out[key] = fp
        return out

    # -- document ---------------------------------------------
    def to_document(self) -> str:
        payload = {
            'generation': self.generation,
            'legacy_frozen_at': self.legacy_frozen_at,
            'dirs': {
                rel: {
                    'pack': entry['pack'],
                    'files': {
                        name: [float(fp[0]), int(fp[1]), str(fp[2])]
                        for name, fp in sorted(entry['files'].items())
                    },
                }
                for rel, entry in sorted(self.dirs.items())
            },
        }
        return persistence.encode_document(PACK_KIND, PACK_VERSION, payload)

    @classmethod
    def from_document(cls, text: str) -> 'PackManifest':
        decoded = persistence.decode_document(text, PACK_KIND, (PACK_VERSION,))
        if decoded is None:
            raise persistence.PersistenceFormatError('not a pack manifest')
        _version, payload = decoded
        if not isinstance(payload, dict):
            raise persistence.PersistenceFormatError('pack manifest payload is not an object')
        dirs = payload.get('dirs')
        if not isinstance(dirs, dict):
            raise persistence.PersistenceFormatError('pack manifest has no dirs')
        manifest = cls(int(payload.get('generation', 0) or 0),
                       str(payload.get('legacy_frozen_at', Empty) or Empty))
        for rel, entry in dirs.items():
            if not isinstance(entry, dict):
                raise persistence.PersistenceFormatError('pack manifest dir is not an object')
            files = {}
            for name, fp in (entry.get('files') or {}).items():
                if not isinstance(fp, (list, tuple)) or len(fp) < 3:
                    raise persistence.PersistenceFormatError('pack manifest file entry is malformed')
                files[name] = (float(fp[0]), int(fp[1]), str(fp[2]))
            manifest.set_dir(str(rel), str(entry.get('pack', Empty)), files)
        return manifest


def build_pack(src_dir: str, out_path: str, names: list) -> int:
    """Pack the named files of one directory into a deterministic archive.

    The member timestamps are fixed and the members are written in sorted
    order, so the archive depends on the content alone.  The CONTENT is
    stored in its portable form (the library root replaced by a
    placeholder, the separators normalised) - the same discipline the
    backups use, so two boxes produce the same bytes for the same library.
    """
    from resources.lib.common import _portable
    count = 0
    archive = CZIP(out_path)
    try:
        for name in sorted(names):
            full = DOS.join(src_dir, name)
            if not DOS.exists(full):
                continue
            if archive.add_file(name, full, transform=_portable,
                                stamp=PACK_STAMP) == -1:
                return -1
            count += 1
    finally:
        archive.close()
    return count


def apply_mtime(full_path: str, mtime: float) -> bool:
    """Set a file's mtime from the manifest value.

    The ZIP member time is never used: its grid is 2 seconds and its
    date_time is a local time, so it would drift between boxes.

    The path comes from the manifest joined with a directory, so a directory
    the index lost leaves a bare file name - a relative path.  Kodi resolves
    that against the running script, and the failure shows up as
    "unsupported protocol(script)" without naming who asked.  Refuse it here,
    so the logged stack names the caller instead.

    A refusal is NOT a failure of the transfer.  Android's sdcardfs answers
    EPERM for `utimes` on the shared volume, and throwing the unpacked
    directory away over one file's time loses the whole transfer.  The merge
    compares CONTENT - size and md5 - so the time is a nicety; it is reported
    once and the caller goes on.
    """
    if DOS.probe_relative(full_path, 'apply_mtime'):
        return False
    try:
        real = xbmcvfs.translatePath(full_path)
    except Exception:
        return False
    try:
        os.utime(real, (mtime, mtime))
    except OSError as error:
        global _mtime_refused
        if not _mtime_refused:
            _mtime_refused = True
            # not a fault: the merge compares content, and this is what the
            # shared volume of Android answers to `utimes`
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}] the filesystem refuses file times '
                f'([{real}]: {error}) - the content is what is compared, the '
                f'time is left as the write gave it', xbmc.LOGINFO,
            )
        return False
    return True


def extract_pack(pack_file: str, dest_dir: str, files: dict) -> int:
    """Extract the named members and apply the manifest mtimes.

    The pack holds the PORTABLE form; the local form is restored here
    (the library root put back, the separators as this platform spells
    them).  The mtimes come from the manifest, never from the ZIP member.
    """
    from resources.lib.common import _restore
    names = list(files)
    archive = CZIP(pack_file, 'r')
    try:
        if archive.unzip_subset(dest_dir, names, transform=_restore) == -1:
            return -1
    finally:
        archive.close()
    for name, fp in files.items():
        # best effort: the extraction already holds the content, and the
        # merge compares content - a filesystem that refuses the time must
        # not throw the directory away (Android sdcardfs refuses it)
        apply_mtime(DOS.join(dest_dir, name), float(fp[0]))
    return len(files)
