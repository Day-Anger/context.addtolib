# resources/lib/services/sync_format4.py
"""Format 4: the index-driven decision phase.

`sync.py` stays the orchestrator: it detects the format, holds the locks,
owns the conflict dialog and the common measurement gates.  This module
only knows about the index and the packs, and it makes **no GUI calls** -
everything here is testable without Kodi running.

The decision is the same shape as the merge it replaced - changed here,
changed there, changed on both - but the index is the source of truth, so a
`list_folder` walk of the cloud is not needed: the manifest already names
the pack that holds every file and carries its fingerprint.
"""

from __future__ import annotations

from resources.lib.constants import (
    Empty, FRead, FWrite, STYPE_MERGED, STYPE_NO_SYNC, STYPE_UPLOAD,
    SYNC_FORMAT_VERSION_4, TAG_PAR_FORMAT4_FILE, TAG_PAR_INDEX4_CACHE,
    TAG_PAR_INDEX4_FILE, TAG_PAR_INDEX4_REV,
    TAG_PAR_PACKS_DIR, TAG_PAR_SCRIPT_ID, TAG_PAR_STL_FILE,
)
from resources.lib.repositories import dos as DOS
from resources.lib.repositories.pack import (
    PackManifest, apply_mtime, build_pack, content_digest, extract_pack,
)
from typing import Callable
import xbmc
import os

# The staging file the cloud index is read into.
INDEX_TMP_NAME = 'index4.tmp'


class CloudIndexUnreadable(Exception):
    """The cloud is in format 4 and this run cannot read its index.

    This is NOT the same as a cloud with no index.  Bootstrapping on a failed
    read would replace the index both boxes share with the scan of one box,
    and the other box would then read its directories as deleted.
    """


def provider_client(service):
    """The provider client of a sync service.

    The service keeps the client in its `dbx` slot; the test doubles put
    the client itself there.  The format-4 branch needs the client, not
    the service - the binary pack methods live on the client.
    """
    inner = getattr(service, 'dbx', None)
    return inner if inner is not None else service


def is_machine_local(key: str) -> bool:
    """Whether a library key names a file that stays on this machine.

    The link table maps the sources of the library to the paths of THIS box,
    so it is not library state: the merge ignores it and the index never
    names it.
    """
    return key.replace('\\', '/').rsplit('/', 1)[-1] == TAG_PAR_STL_FILE


def _basename(path: str) -> str:
    """The last component of a path, with either separator."""
    for sep in ('/', '\\'):
        if sep in path:
            path = path.rsplit(sep, 1)[-1]
    return path


def _changed(current, baseline) -> bool:
    """Whether a file differs from the baseline it was compared against.

    The decision is made on the CONTENT, not on the mtime.  The index is
    shared by both boxes, so the mtime in it is a baseline both sides
    have to agree on - but the files on a box carry whatever mtime their
    own history gave them.  Judging by the mtime alone therefore marked
    hundreds of unchanged files as changed and made every sync re-upload
    them.  The size decides, and the content hash breaks the tie.
    """
    if baseline is None:
        return True
    cur_size, cur_hash = current[1], current[2]
    base_size, base_hash = baseline[1], baseline[2]
    if int(cur_size) != int(base_size):
        return True
    if cur_hash and base_hash and str(cur_hash) != str(base_hash):
        return True
    return False


def _same_content(current, other) -> bool:
    """Whether two fingerprints describe the same content."""
    if current is None or other is None:
        return False
    if current[2] and other[2]:
        return str(current[2]) == str(other[2])
    return float(current[0]) == float(other[0]) and int(current[1]) == int(other[1])


class Format4Decision:
    """What the index says has to move."""

    def __init__(self):
        # library-relative directory -> the pack that holds it
        self.upload_dirs: set[str] = set()
        self.download_dirs: set[str] = set()
        # library-relative path -> 'both'
        self.conflicts: dict[str, str] = {}
        # only in the cloud -> create it here
        self.to_download: list[str] = []
        # only here and never in the baseline -> a local addition
        self.added: list[str] = []
        # in the baseline, gone from the cloud -> the cloud dropped it,
        # the local copy has to go as well
        self.to_delete_local: list[str] = []
        # on this box, but not in the cloud - and the box has no baseline,
        # so the two cannot be told apart.  Nothing moves: the deletion of
        # the other box must not be undone and the data must not be lost.
        self.kept_local: list[str] = []
        self.unchanged = 0

    def dir_of(self, rel_path: str) -> str:
        """The directory a library-relative path belongs to."""
        return rel_path.rsplit('/', 1)[0] if '/' in rel_path else ''

    def __repr__(self) -> str:
        return ('<Format4Decision upload=%d download=%d conflicts=%d unchanged=%d>'
                % (len(self.upload_dirs), len(self.download_dirs),
                   len(self.conflicts), self.unchanged))


class Format4Sync:
    """The format-4 branch of the sync.

    The interface with the orchestrator is deliberately narrow: the
    orchestrator hands over the transport, the local paths and the local
    scan, and gets back a decision it can act on.

    The index is shared by the boxes, so it must not carry the names the
    folders have on one of them: the movies and the series folders are
    a setting and differ from box to box ('TV Shows' here, 'Сериалы'
    there).  The index therefore names them by a fixed portable name
    ('movies', 'tvshows') and the local path is built from the setting
    of this box.
    """

    # the portable names of the two folders of the library
    PORTABLE_MOV = 'movies'
    PORTABLE_TVS = 'tvshows'
    # the names the folders have on THIS box - a setting, they differ
    # from box to box.  The instance overwrites them with the setting.
    mov_folder = 'Movies'
    tvs_folder = 'TV Shows'
    # how many differing records a description names - the dialog is a line,
    # the rest is the count
    DIFF_RECORD_LIMIT = 3

    def __init__(self, dbx, lib_dir: str, profile_dir: str,
                 template=None, lib_prefix: str = 'LIB',
                 mov_folder: str = 'Movies', tvs_folder: str = 'TV Shows',
                 stage: Callable[[str, int], None] | None = None,
                 step: Callable[[], None] | None = None):
        self.dbx = dbx
        self.lib_dir = lib_dir
        self.profile_dir = profile_dir
        self.template = template
        self.lib_prefix = lib_prefix.lower().strip('/')
        # the names the folders have on THIS box
        self.mov_folder = mov_folder
        self.tvs_folder = tvs_folder
        self._current_index: PackManifest | None = None
        # The run wrote or removed files of the local library: the caller
        # has to rescan it, or Kodi keeps showing the library it had before
        # the transfer (an empty one on a fresh box, forever).
        self.local_changed = False
        # the caller tells which stage is running - the progress bar of
        # the sync shows it.  Without it the bar keeps the message of the
        # last step before the merge and looks stuck.
        self.stage = stage
        # one item of the running stage is done - the bar walks through
        # the items of the stage
        self.step = step

    def _stage(self, name: str, count: int = 0) -> None:
        """Tell the caller which stage of the merge is running.

        `count` is the number of items of that stage - the caller turns it
        into the size of the bar's part for the stage.
        """
        callback = getattr(self, 'stage', None)
        if callback is not None:
            callback(name, count)

    def _step(self) -> None:
        """One item of the running stage is done."""
        callback = getattr(self, 'step', None)
        if callback is not None:
            callback()

    # -- the names of the library folders ------------------------
    def _portable_dir(self, rel_dir: str) -> str:
        """The portable name of a local directory of the library.

        The local path is relative to the library root and starts with
        the name of the movies or of the series folder - both come from
        the settings and are replaced by the portable names, so that the
        index means the same thing on every box.
        """
        rel = rel_dir.replace('\\', '/').strip('/')
        if not rel:
            return rel
        head, _sep, tail = rel.partition('/')
        folded = head.casefold()
        if folded == self.mov_folder.strip('/').casefold():
            head = self.PORTABLE_MOV
        elif folded == self.tvs_folder.strip('/').casefold():
            head = self.PORTABLE_TVS
        return head + _sep + tail

    def _local_dir(self, rel_dir: str) -> str:
        """The local name of a portable directory of the library."""
        rel = rel_dir.replace('\\', '/').strip('/')
        if not rel:
            return rel
        head, _sep, tail = rel.partition('/')
        folded = head.casefold()
        if folded == self.PORTABLE_MOV:
            head = self.mov_folder.strip('/')
        elif folded == self.PORTABLE_TVS:
            head = self.tvs_folder.strip('/')
        return head + _sep + tail

    def _require_binary(self) -> None:
        """The pack methods live on the provider client, not on the sync
        service.  Say so clearly instead of failing with a bare
        AttributeError in the middle of a transfer."""
        for name in ('put_binary', 'get_binary'):
            if not hasattr(self.dbx, name):
                raise AttributeError(
                    'the format-4 branch needs the provider client, not the '
                    'sync service (missing %s)' % name)

    # -- keys ----------------------------------------------------
    def local_key(self, key: str) -> str:
        """The portable path of a local scan key, relative to the library.

        The local scan keys are built from the cloud directory name
        ('LIB/tv shows/...'); the index is relative to the library root
        and carries the portable names of the folders - the names on the
        disk are a setting and differ from box to box.
        """
        key = key.replace('\\', '/')
        prefix = self.lib_prefix + '/'
        if key.lower().startswith(prefix.lower()):
            key = key[len(prefix):]
        return self._portable_dir(key)

    def _carried(self, name: str) -> bool:
        """Whether a name in the index belongs to the library at all.

        Only the files of the transfer template travel: the `.strm` links,
        the pack of a show and its raw twin, the cover.  Anything else in an
        entry came from another box and is not ours to fetch.  The reason is
        not tidiness: a name the index holds and this box never creates is
        read as "the cloud has it, we do not" on every run, so the directory
        would be downloaded again and again and the extra file would land in
        the library (a stray `tvshow.nfo` suppresses the scraper on every box
        that receives it).
        """
        return not self.template or DOS.is_templ(name, self.template)

    def _index_files(self, index: PackManifest | None) -> dict:
        """The index as {library-relative path: fingerprint}, case folded.

        Names outside the transfer template are left out: an entry nobody
        carries is neither a change nor a download (see `_carried`).
        """
        if index is None:
            return {}
        return {rel.casefold(): fp for rel, fp in index.all_files().items()
                if self._carried(rel.rsplit('/', 1)[-1])}

    def _dir_names(self, local_meta: dict, index: PackManifest | None) -> dict:
        """case folded directory -> the directory as it really is.

        The comparison happens in a case folded key space, but a pack and
        a local path need the original spelling: 'TV Shows/the.rookie' and
        'tv shows/the.rookie' are the same library, yet only one of them
        exists on disk.
        """
        names: dict = {}
        if index is not None:
            for rel_dir in index.dirs:
                names[rel_dir.casefold()] = rel_dir
        lib = self.lib_dir
        for entry in local_meta.values():
            full = entry[2] if len(entry) > 2 else Empty
            if not full or not lib:
                continue
            if not full.startswith(lib):
                continue
            rel = full[len(lib):].replace('\\', '/').strip('/')
            if '/' not in rel:
                continue
            rel_dir = self._portable_dir(rel.rsplit('/', 1)[0])
            names.setdefault(rel_dir.casefold(), rel_dir)
        return names

    def _local_dir_of(self, full_path: str) -> str:
        """The portable directory of a local file."""
        lib = self.lib_dir
        if not lib or not full_path.startswith(lib):
            return Empty
        rel = full_path[len(lib):].replace('\\', '/').strip('/')
        if '/' not in rel:
            return Empty
        return self._portable_dir(rel.rsplit('/', 1)[0])

    # -- index access --------------------------------------------
    def local_index(self) -> PackManifest | None:
        """The index this box committed last."""
        data = DOS.file(TAG_PAR_INDEX4_FILE, self.profile_dir, f_type=FRead)
        if not isinstance(data, str) or not data:
            return None
        try:
            return PackManifest.from_document(data)
        except Exception:
            return None

    def cloud_index(self) -> PackManifest | None:
        """The index the cloud holds, or None when the cloud provably has none.

        Only a probe that says the file is not there is proof of an empty
        cloud.  A read that failed or a document that cannot be decoded is
        raised: from the outside both look exactly like an empty cloud, and a
        bootstrap on either replaces the index both boxes share.

        The document is 165 KB in a live library, and downloading it on every
        run costs the run: the remote revision is asked first, and when it is
        the revision of the copy this box already holds, that copy is read from
        the profile instead.  A revision that cannot be asked (a transport
        without the call) or a copy that cannot be read only costs the
        download - the run is never decided on a guess.
        """
        if not self.cloud_has_format4():
            return None
        revision = self._cloud_revision()
        if revision:
            cached = self._cached_cloud_index(revision)
            if cached is not None:
                return cached
        tmp = self._index_tmp()
        DOS.delf(tmp)
        try:
            result = self.dbx.get_file(TAG_PAR_INDEX4_FILE, tmp)
        except Exception as error:
            raise CloudIndexUnreadable(f'fetch failed: {error}') from error
        if not result:
            DOS.delf(tmp)
            raise CloudIndexUnreadable('the read answered nothing')
        data = DOS.file(INDEX_TMP_NAME, self.profile_dir, f_type=FRead)
        DOS.delf(tmp)
        if not isinstance(data, str) or not data:
            raise CloudIndexUnreadable('the document is empty')
        try:
            index = PackManifest.from_document(data)
        except Exception as error:
            # a corrupt index is exactly what has to be visible
            raise CloudIndexUnreadable(f'unusable document: {error}') from error
        self._store_cloud_index(revision, data)
        return index

    def _cloud_revision(self) -> str:
        """The remote revision of the index, empty when it cannot be asked."""
        getter = getattr(self.dbx, 'file_revision', None)
        if getter is None:
            return Empty
        try:
            return str(getter(TAG_PAR_INDEX4_FILE) or Empty)
        except Exception:
            return Empty  # an unknown revision costs the download, nothing else

    def _cached_cloud_index(self, revision: str) -> PackManifest | None:
        """The cloud index read from the local copy, when it is the same one."""
        stored = DOS.file(TAG_PAR_INDEX4_REV, self.profile_dir, f_type=FRead)
        if not isinstance(stored, str) or stored.strip() != revision:
            return None
        data = DOS.file(TAG_PAR_INDEX4_CACHE, self.profile_dir, f_type=FRead)
        if not isinstance(data, str) or not data:
            return None
        try:
            return PackManifest.from_document(data)
        except Exception:
            return None  # a broken copy only costs the download

    def _store_cloud_index(self, revision: str, document: str) -> None:
        """Remember the cloud index just read or just written.

        The copy is written before the revision: an interrupted store leaves
        the old revision, and the next run downloads instead of trusting a
        half-written copy.
        """
        if not revision:
            return
        if DOS.file(TAG_PAR_INDEX4_CACHE, self.profile_dir, document,
                    f_type=FWrite, f_rew=True) == -1:
            return
        DOS.file(TAG_PAR_INDEX4_REV, self.profile_dir, revision,
                 f_type=FWrite, f_rew=True)

    def _index_tmp(self) -> str:
        return DOS.join(self.profile_dir, INDEX_TMP_NAME)

    def cloud_has_format4(self) -> bool:
        """Has this cloud ever been in format 4?

        The marker is the cheap probe and the index file is the real one.  A
        probe that fails is not an answer: it is raised, because "unknown"
        must not be read as "the cloud is empty" and bootstrapped.

        The marker is written only by the bootstrap, so a box that joins an
        existing cloud never has it - for that box the index probe is the
        only answer.
        """
        try:
            if self.dbx.exists(TAG_PAR_FORMAT4_FILE):
                return True
        except Exception as error:
            raise CloudIndexUnreadable(f'the marker probe failed: {error}') from error
        try:
            return bool(self.dbx.exists(TAG_PAR_INDEX4_FILE))
        except Exception as error:
            raise CloudIndexUnreadable(f'the index probe failed: {error}') from error

    # -- the whole merge ------------------------------------------
    def merge(self, local_meta: dict, digests: dict, conflict_resolver=None,
             index_cloud: PackManifest | None = None) -> int:
        """Run the format-4 merge.

        `conflict_resolver` is the orchestrator's dialog: it gets the
        conflicts and returns {path: 'mine'|'theirs'}, or None when the
        user aborts.  Everything else - the decision, the packs, the
        commit - happens here.

        `index_cloud` is the index the caller has already read; without it
        the branch reads it itself.

        A cloud with no index is bootstrapped from the local tree: this box
        publishes the first index, because there is nothing to compare with.

        Returns the sync mode, or -3 when the user aborted.
        """
        index_local = self.local_index()
        try:
            if index_cloud is None:
                index_cloud = self.cloud_index()
        except CloudIndexUnreadable as error:
            # The cloud is in format 4 and its index cannot be read.  A
            # bootstrap here would replace the index both boxes share with
            # the scan of this one box, so nothing is applied.
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync4] the cloud index cannot be read '
                f'({error}) - the merge is refused', xbmc.LOGERROR,
            )
            return -3
        if index_cloud is None:
            # Nothing in the cloud: this box writes the first index, and the
            # library it holds is the master.
            groups = self._group_by_dir(local_meta, digests)
            if not groups:
                return STYPE_NO_SYNC
            self._stage('upload', len(groups))
            index = self.prepare_migration(
                local_meta, digests, on_dir=lambda _rel: self._step())
            return STYPE_UPLOAD if index.dirs else STYPE_NO_SYNC
        self._current_index = index_cloud
        decision = self.decide(local_meta, digests, index_local, index_cloud)

        resolutions: dict = {}
        if decision.conflicts:
            # a pack that differs only by the cached series link of a source
            # is not a disagreement about the library - it is answered here,
            # so the dialog is left with the conflicts that need a person
            auto: dict = {}
            for rel in list(decision.conflicts):
                side = self._series_link_side(rel, index_cloud)
                if side:
                    auto[rel] = side
            if auto:
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}][sync4] {len(auto)} packs differ '
                    f'only by the cached series link of a source - the pack '
                    f'that carries it is taken: {sorted(auto)[:5]}',
                    xbmc.LOGINFO,
                )
            rest = {rel: mark for rel, mark in decision.conflicts.items()
                    if rel not in auto}
            if rest:
                if conflict_resolver is None:
                    return -3
                resolutions = conflict_resolver(rest)
                if resolutions is None:
                    return -3
            resolutions.update(auto)

        # a resolution decides the direction per directory
        mine: dict = {}
        theirs: dict = {}
        for rel, side in resolutions.items():
            target = mine if side == 'mine' else theirs
            target.setdefault(decision.dir_of(rel), []).append(rel)

        # a directory with both kinds of answer needs a merged pack
        mixed = set(mine) & set(theirs)
        for rel_dir in mixed:
            mine.pop(rel_dir, None)
            theirs.pop(rel_dir, None)

        upload_dirs = set(decision.upload_dirs)
        for rel_dir in mine:
            upload_dirs.add(rel_dir)
        download_dirs = set(decision.download_dirs)
        for rel_dir in theirs:
            download_dirs.add(rel_dir)

        # The index names the pack of every directory, but the pack
        # itself may be missing in the cloud - the index was rebuilt
        # after a failure, or a cleanup took the packs with it.  The
        # other box would then look for a pack that is not there, so the
        # missing ones are uploaded again.
        missing = self._dirs_with_missing_pack(index_cloud)
        if missing:
            upload_dirs |= missing
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync4] {len(missing)} directories have '
                f'no pack in the cloud - they are uploaded again: '
                f'{sorted(missing)[:5]}', xbmc.LOGWARNING,
            )

        # the index the cloud and this box will agree on afterwards
        self._require_binary()
        new_index = PackManifest(index_cloud.generation + 1,
                                 index_cloud.legacy_frozen_at)

        # The decision was made on the scan of the beginning of the run.
        # The user may have worked on the library in the meantime - then
        # the cloud's version of that directory would throw the work
        # away.  Such a directory is left alone: the next sync sees both
        # changes and asks.
        if download_dirs or decision.to_delete_local:
            skip = self.locally_changed_dirs(
                set(download_dirs)
                | {decision.dir_of(rel) for rel in decision.to_delete_local},
                local_meta, digests)
            if skip:
                download_dirs = {rel for rel in download_dirs
                                 if rel.casefold() not in skip}
                decision.to_delete_local = [
                    rel for rel in decision.to_delete_local
                    if decision.dir_of(rel).casefold() not in skip]
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}][sync4] the local library changed '
                    f'while the sync was running - the cloud version of '
                    f'{len(skip)} directories was not applied: '
                    f'{sorted(skip)}', xbmc.LOGWARNING,
                )

        # The refusal has to be atomic.  The decision can say that the cloud
        # dropped a show and the local copy goes with it - and then the merge
        # deletes the local files and refuses to write the index: half of the
        # run is applied, so every next run reads the same difference and
        # deletes the show again while the base keeps the directory.  The
        # safety net is judged before anything is applied, so a run that will
        # not write the index does not touch the library either.
        would_lose = self._would_lose_directories(index_local, index_cloud,
                                                  download_dirs, upload_dirs,
                                                  mixed, local_meta)
        if would_lose:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync4] the index would lose '
                f'{len(would_lose)} directories of the library - nothing is '
                f'applied and the index is not written: '
                f'{sorted(would_lose)[:5]}', xbmc.LOGERROR,
            )
            return -3

        # downloads first: the cloud's version has to land before the
        # merged pack is built from the live directory
        if download_dirs:
            self._stage('download', len(download_dirs))
            applied = set(self.content_download(download_dirs, index_cloud,
                                                decision.to_delete_local))
            failed = set(download_dirs) - applied
            if failed:
                # A directory the cloud names and this box could not
                # materialise is NOT a directory this box holds.  Writing the
                # index anyway commits names for directories that do not
                # exist; the next run reads their absence as a local deletion,
                # writes an empty index and drops the packs of the account.
                # The commit is the point of no return, so the run stops
                # before it.
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}][sync4] {len(failed)} directories '
                    f'could not be downloaded (no pack in the cloud, or the '
                    f'pack could not be written) - nothing is committed and '
                    f'the index is not written: {sorted(failed)[:5]}',
                    xbmc.LOGERROR,
                )
                return -3
            if applied or decision.to_delete_local:
                self.local_changed = True
        if upload_dirs:
            self._stage('upload', len(upload_dirs))
            built = self.content_upload(upload_dirs, local_meta, digests,
                                        index_cloud)
            new_index = built
        if mixed:
            self._stage('upload', len(mixed))
        for rel_dir in sorted(mixed):
            self._step()
            merged = self.content_merge_dir(rel_dir, mine.get(rel_dir, []),
                                           local_meta, digests, index_cloud)
            if merged:
                new_index.set_dir(rel_dir, merged,
                                  new_index.files_of(rel_dir))
        # the directories that were neither uploaded nor downloaded keep
        # the cloud's entry - but not the ones the user deleted here.
        # A deletion is a directory the scan does not see at all - not
        # one whose files could not be found: that would turn a bug into
        # the loss of the whole library.
        deleted = {rel_dir for rel_dir in upload_dirs
                   if not self._scan_sees_dir(rel_dir, local_meta)}
        # A directory the base held and that has no files here is gone -
        # the user deleted the show.  Such a directory is not in the
        # upload (the cloud may know it and the box has no baseline, so
        # the two cannot be told apart), but it IS a deletion and not a
        # loss of the library: without it the index would lose it and the
        # merge would refuse to commit.
        if index_local is not None:
            for rel_dir in index_local.dirs:
                if rel_dir in new_index.dirs or rel_dir in deleted:
                    continue
                if not self._scan_sees_dir(rel_dir, local_meta):
                    deleted.add(rel_dir)
        for rel_dir, entry in index_cloud.dirs.items():
            if rel_dir not in new_index.dirs and rel_dir not in deleted:
                new_index.set_dir(rel_dir, entry['pack'], entry['files'])

        # The safety net: an index that lost the directories of a full
        # library is not a merge, it is a loss.  A bug that made the
        # local files unfindable emptied the index once - and an empty
        # index keeps itself empty, because every directory then looks
        # like a local addition.  Such an index is never committed.
        lost = self._lost_directories(index_local, new_index, deleted)
        if lost:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync4] the index would lose '
                f'{len(lost)} directories of the library - the index is '
                f'not written: {sorted(lost)[:5]}', xbmc.LOGERROR,
            )
            return -3

        if decision.kept_local:
            # the box has no baseline, so the files it holds and the cloud
            # does not know may be a show the other box deleted.  They
            # stay where they are and the next sync (with a baseline) tells
            # the two apart.
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync4] {len(decision.kept_local)} '
                f'files are on this box but not in the cloud - without a '
                f'baseline they may be a show the other box deleted, so '
                f'they were not uploaded: {sorted(decision.kept_local)[:5]}',
                xbmc.LOGWARNING,
            )

        # A run that moved nothing keeps the index the cloud already holds.
        # Writing a new generation and uploading it every ten minutes is a
        # cloud write, a ~170 KB transfer and a lock hold for no change at all
        # (box 3, ten days: 1241 index writes, 10 real uploads).  Anything
        # that moved keeps the commit: it is the point of no return.  The
        # baseline this box holds is part of the check - a run that drops a
        # directory the baseline still names has to write the new baseline,
        # or the next run reads the same deletion again.
        if (not upload_dirs and not download_dirs and not mixed
                and self._index_unchanged(new_index, index_cloud)
                and self._index_unchanged(new_index, index_local)):
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync4] nothing changed - the index is '
                f'not written', xbmc.LOGDEBUG,
            )
            return STYPE_NO_SYNC

        self._stage('commit', 1)
        if not self._commit(new_index):
            return -3
        # the bar reaches 100% here, not at the last transferred file: the
        # index is the commit point, and a run that did not write it did not
        # finish
        self._step()
        # the temporaries of the transfer are not part of the library
        self.cleanup_temporaries(self.profile_dir)
        return STYPE_MERGED

    def _index_unchanged(self, new_index: PackManifest,
                         index_cloud: PackManifest | None) -> bool:
        """Whether the merged index is the index the cloud already holds.

        Compared by content, not by generation: an index that names the same
        packs with the same file fingerprints is the same index, and a run
        that writes it again only moves the generation.
        """
        if index_cloud is None:
            return False
        if new_index.legacy_frozen_at != index_cloud.legacy_frozen_at:
            return False
        return new_index.dirs == index_cloud.dirs

    def _lost_directories(self, old: PackManifest | None, new: PackManifest,
                          deleted: set) -> set:
        """The directories of the old index that the new one does not hold.

        The old index is the one this box committed last: what it held
        and the new one lost is a loss of the library.  A directory the
        user deleted here is not a loss - it goes to the cloud as a
        deletion.
        """
        if old is None:
            return set()
        lost = set()
        for rel_dir in old.dirs:
            if rel_dir in new.dirs:
                continue
            if rel_dir in deleted:
                continue
            lost.add(rel_dir)
        return lost

    def _would_lose_directories(self, old: PackManifest | None,
                                cloud: PackManifest, download_dirs, upload_dirs,
                                mixed, local_meta: dict) -> set:
        """The directories the index would lose, judged before anything is applied.

        The same loss as `_lost_directories`, read from the decision instead of
        from the built index: a directory is kept when this run writes an entry
        for it (uploaded, downloaded or merged) or when the cloud already names
        it, and it is not a loss when the scan proves that the user deleted the
        show here.  Judging it here is what lets the refusal happen before the
        local files are deleted, so the run either applies everything or nothing.
        """
        if old is None:
            return set()
        kept = set(download_dirs) | set(upload_dirs) | set(mixed)
        lost = set()
        for rel_dir in old.dirs:
            if rel_dir in kept or rel_dir in cloud.dirs:
                continue
            if not self._scan_sees_dir(rel_dir, local_meta):
                continue
            lost.add(rel_dir)
        return lost

    def _dirs_with_missing_pack(self, index: PackManifest) -> set:
        """The directories whose pack is not in the cloud.

        The index names the pack of every directory.  When the pack is
        not there, the other box has nothing to fetch - the directory
        has to be uploaded again.
        """
        try:
            _dirs, files = self.dbx.listdir('/' + TAG_PAR_PACKS_DIR)
        except Exception as error:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync4] the packs of the cloud could '
                f'not be listed: [{error}]', xbmc.LOGWARNING,
            )
            return set()
        have = {name.rsplit('/', 1)[-1].casefold() for name in files}
        missing = set()
        for rel_dir, entry in index.dirs.items():
            name = (entry['pack'].replace(':', '_') + '.zip').casefold()
            if name not in have:
                missing.add(rel_dir)
        return missing

    def _commit(self, index: PackManifest) -> bool:
        """Write the index locally and to the cloud.

        The index is the commit point: until it is written, an interrupted
        run is simply replayed on the next sync.
        """
        document = index.to_document()
        local_file = DOS.join(self.profile_dir, TAG_PAR_INDEX4_FILE)
        if DOS.file(TAG_PAR_INDEX4_FILE, self.profile_dir, document,
                    FWrite, True) == -1:
            return False
        try:
            self.dbx.send_file(local_file, '/' + TAG_PAR_INDEX4_FILE)
        except Exception as error:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync4] index upload failed: [{error}]',
                xbmc.LOGWARNING,
            )
            return False
        # The cloud now holds exactly this document: remember it with its new
        # revision, so the next run reads it from the profile instead of
        # downloading it right back.
        self._store_cloud_index(self._cloud_revision(), document)
        # The index is written.  The packs it does not name are not
        # needed by the boxes that share this index - but as long as one
        # of them still runs the old format it uploads its own packs and
        # drops ours, and the two of them would chase each other.  The
        # cleanup waits until every box speaks the portable names.
        if self._index_is_portable(index):
            self._discard_unused_packs(index)
        else:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync4] the index still holds a local '
                f'folder name - the old packs in the cloud are left alone '
                f'until every box speaks the portable names', xbmc.LOGINFO,
            )
        return True

    def _index_is_portable(self, index: PackManifest) -> bool:
        """Whether the index names the folders of the library portably.

        An index with a local folder name in it comes from a box that
        still runs the old format.  That box uploads its own packs and
        drops the ones of this box, so the cloud must not be cleaned
        while it is around.
        """
        for rel_dir in index.dirs:
            head = rel_dir.split('/')[0].casefold()
            if head in (self.PORTABLE_MOV, self.PORTABLE_TVS):
                continue
            return False
        return True

    def _discard_unused_packs(self, index: PackManifest) -> None:
        """Remove the packs of the cloud that the index does not name.

        Every change of a directory writes a new pack - the old one stays
        in the cloud and is only mentioned by an older index.  The index
        is shared by the boxes, so a pack it does not name is not needed
        by any of them.  The removal happens after the index is written:
        before that the pack is still the one the index names.

        An EMPTY index never cleans anything.  It names no pack at all, so
        the sweep would delete every pack of the account.  An index that lost
        the library is a bug, not a reason to empty the cloud.
        """
        if not index.dirs:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync4] the index names no directory - '
                f'the packs of the cloud are left alone', xbmc.LOGERROR,
            )
            return
        try:
            _dirs, files = self.dbx.listdir('/' + TAG_PAR_PACKS_DIR)
        except Exception as error:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync4] the packs of the cloud could '
                f'not be listed: [{error}]', xbmc.LOGWARNING,
            )
            return
        wanted = set()
        for entry in index.dirs.values():
            wanted.add(entry['pack'].replace(':', '_') + '.zip')
        removed = 0
        for name in files:
            # listdir gives the paths of the account - the name of the
            # pack is the last part of them
            base = name.rsplit('/', 1)[-1]
            if not base.endswith('.zip') or base in wanted:
                continue
            try:
                self.dbx.delete('/%s/%s' % (TAG_PAR_PACKS_DIR, base))
            except Exception as error:
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}][sync4] the old pack was not '
                    f'removed: [{name}] [{error}]', xbmc.LOGWARNING,
                )
                continue
            removed += 1
        if removed:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync4] {removed} old packs were '
                f'removed from the cloud', xbmc.LOGINFO,
            )

    def content_merge_dir(self, rel_dir, keep_local, local_meta, digests,
                          index: PackManifest) -> str:
        """Merge a directory where the resolution differs per file.

        A pack holds one version per file, so a mixed resolution needs a
        merged pack: the cloud's version is applied and the files the
        user kept are restored on top of it.  Returns the new pack name,
        or an empty string on failure.
        """
        entry = index.get_dir(rel_dir)
        if not entry:
            return Empty
        # the merged pack carries only the library's own files, the same
        # rule the extraction follows (see _carried)
        files = {name: fp for name, fp in entry['files'].items()
                 if self._carried(name)}
        keep = {}
        for rel in keep_local:
            name = rel.rsplit('/', 1)[-1] if '/' in rel else rel
            if name in files:
                keep[name] = files[name]
        saved = self._staging_dir(rel_dir + '_keep')
        DOS.remove(saved)
        if not DOS.mkdirs(saved):
            return Empty
        live = self._lib_dir(rel_dir)
        for name in keep:
            content = DOS.file2(DOS.join(live, name), f_type=FRead)
            if not isinstance(content, str):
                DOS.remove(saved)
                return Empty
            if DOS.file(name, saved, content, FWrite, True) == -1:
                DOS.remove(saved)
                return Empty
        if not self._apply_cloud(rel_dir, files):
            DOS.remove(saved)
            return Empty
        for name, fp in keep.items():
            content = DOS.file2(DOS.join(saved, name), f_type=FRead)
            if not isinstance(content, str):
                DOS.remove(saved)
                return Empty
            if DOS.file(name, live, content, FWrite, True) == -1:
                DOS.remove(saved)
                return Empty
            # the time is best effort: the content is written, and a
            # filesystem that refuses utimes must not fail the merge
            apply_mtime(DOS.join(live, name), float(fp[0]))
        DOS.remove(saved)
        merged_files = self._local_files_of(rel_dir, local_meta, digests)
        if not merged_files:
            return Empty
        pack_name = content_digest(merged_files)
        pack_file = self._pack_local_path(pack_name)
        if build_pack(live, pack_file, list(merged_files)) < 0:
            return Empty
        with open(pack_file, 'rb') as fh:
            data = fh.read()
        try:
            self.dbx.put_binary(self._cloud_pack_path(pack_name), data)
        except Exception:
            return Empty
        finally:
            self._discard_pack(pack_file)
        return pack_name

    def locally_changed_dirs(self, rel_dirs, local_meta: dict,
                             digests: dict) -> set:
        """The directories that changed while the sync was running.

        The decision is made on the scan of the beginning of the run.
        When the user adds a source or removes one in the meantime, the
        cloud's version of that directory would throw that work away - the
        pack of the directory is replaced as a whole, so the change
        is lost without a trace.

        The **content** decides, not the time.  The background scan
        rewrites the files of a show (the same meaning, a new mtime) and
        that is not a change of the library: judging by the mtime alone
        made the guard throw away the cloud's version of sixty
        directories and left the two boxes apart.

        The names are returned case folded: the decision works in that
        key space, and the folders of two boxes may be spelled
        differently.
        """
        wanted = {rel.casefold() for rel in rel_dirs}
        changed = set()
        for key, entry in local_meta.items():
            rel = self.local_key(key)
            rel_dir = rel.rsplit('/', 1)[0] if '/' in rel else ''
            if rel_dir.casefold() not in wanted:
                continue
            full = entry[2] if len(entry) > 2 else Empty
            if not full:
                continue
            try:
                stat = os.stat(full)
            except OSError:
                # the file is gone - the decision has to know that
                changed.add(rel_dir.casefold())
                continue
            if int(stat.st_size) != int(entry[1]):
                # the size moved - that is a change without a doubt
                changed.add(rel_dir.casefold())
                continue
            if float(stat.st_mtime) == float(entry[0]):
                continue
            # the time moved, the size did not: the content decides
            base_hash = digests.get(key) if digests else None
            if not base_hash:
                # no hash to compare with - do not guess
                changed.add(rel_dir.casefold())
                continue
            current = self._hash_of(full)
            if current is None or current != base_hash:
                changed.add(rel_dir.casefold())
        return changed

    @staticmethod
    def _hash_of(full_path: str) -> str | None:
        """The portable hash of a file - the same way the scan computes it.

        The digests of the merge are PORTABLE (the separators are
        normalised), so a raw hash would never match one of them and the
        guard would fire on every file.
        """
        from resources.lib.repositories.pack import portable_digest
        content = DOS.file2(full_path, f_type=FRead)
        if not isinstance(content, str):
            return None
        return portable_digest(content.encode('utf-8', 'replace'))

    def _apply_cloud(self, rel_dir: str, files: dict) -> bool:
        """Apply the cloud's version of a directory (pack, validate, write)."""
        entry_pack = self._pack_name_of(rel_dir)
        if not entry_pack:
            return False
        staging = self._staging_dir(rel_dir)
        DOS.remove(staging)
        if not DOS.mkdirs(staging):
            return False
        pack_file = self._pack_local_path(entry_pack)
        try:
            self.dbx.get_binary(self._cloud_pack_path(entry_pack), pack_file)
            if extract_pack(pack_file, staging, files) < 0:
                return False
            if not self._validate(staging, files):
                return False
            if not self._apply(staging, rel_dir, files):
                return False
            return True
        except Exception:
            return False
        finally:
            # the downloaded pack is a temporary - it must not stay in the
            # profile, or every sync leaves another copy of the library
            # behind
            self._discard_pack(pack_file)
            DOS.remove(staging)

    def _pack_name_of(self, rel_dir: str) -> str:
        return self._current_index.pack_of(rel_dir) if self._current_index else Empty

    def portable_digests(self, local_meta: dict) -> dict:
        """The content hash of every local file in its portable form.

        The index is shared by both boxes, and the same library sits at
        different paths with different separators on the two machines.
        Hashing the raw local bytes would therefore mark everything as
        changed on every sync.  The portable form is the same discipline
        the backups use.

        The sync itself does not call this any more: `DbxSync` computes the
        portable hash during its scan (with the digest cache), so the tree is
        read once instead of twice.  This stays for a caller that has a scan
        without hashes.
        """
        from resources.lib.repositories.pack import portable_digest
        out = {}
        for key, entry in local_meta.items():
            full = entry[2] if len(entry) > 2 else Empty
            if not full:
                continue
            data = DOS.file2(full, f_type=FRead)
            if not isinstance(data, str):
                continue
            out[key] = portable_digest(data.encode('utf-8', 'replace'))
        return out

    # -- bootstrap ------------------------------------------------
    def prepare_migration(self, local_meta: dict, digests: dict,
                          on_dir=None) -> PackManifest:
        """Build the packs from the local tree and publish the index.

        This is what a box does when the cloud has no index: the library it
        holds is the master, the packs go up, and the index is written from
        the scan of this box.  The packs are built from the local side, so
        the cloud is never read back file by file - that is exactly the cost
        this design exists to avoid.

        An empty scan is not a master: nothing is committed, or the other
        box would read an empty index as "the library is gone" and delete
        its shows.
        """
        self._require_binary()
        groups = self._group_by_dir(local_meta, digests)
        if not groups:
            return PackManifest(generation=0)
        index = PackManifest(generation=1)
        for rel_dir in sorted(groups):
            files = groups[rel_dir]
            pack_name = content_digest(files)
            pack_file = self._pack_local_path(pack_name)
            if build_pack(self._lib_dir(rel_dir), pack_file, list(files)) < 0:
                return index
            try:
                with open(pack_file, 'rb') as fh:
                    data = fh.read()
                self.dbx.put_binary(self._cloud_pack_path(pack_name), data)
            except Exception as error:
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}][sync4] pack upload failed: [{error}]',
                    xbmc.LOGWARNING,
                )
                return index
            finally:
                self._discard_pack(pack_file)
            index.set_dir(rel_dir, pack_name, files)
            if on_dir is not None:
                on_dir(rel_dir or '/')
        # The marker is what tells the other boxes the cloud is format4, so it may
        # be published only after the index that proves it is committed.  Written
        # before the commit, a failed commit left the cloud claiming format4 with
        # an index that is not the one this box built.
        self._stage('commit', 1)
        if not self._commit(index):
            return index
        self._step()
        self._write_format_marker()
        return index

    def _write_format_marker(self) -> bool:
        """Publish the cloud format marker."""
        local_file = DOS.join(self.profile_dir, TAG_PAR_FORMAT4_FILE)
        if DOS.file(TAG_PAR_FORMAT4_FILE, self.profile_dir,
                    SYNC_FORMAT_VERSION_4, FWrite, True) == -1:
            return False
        try:
            self.dbx.send_file(local_file, '/' + TAG_PAR_FORMAT4_FILE)
        except Exception as error:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync4] format marker upload failed: [{error}]',
                xbmc.LOGWARNING,
            )
            return False
        return True

    def group_count(self, local_meta: dict) -> int:
        """How many directories a bootstrap would pack."""
        return len(self._group_by_dir(local_meta, {}))

    def _group_by_dir(self, local_meta: dict, digests: dict) -> dict:
        """The local files grouped by their directory.

        The names keep their original spelling: the pack and the path on
        disk need the name as it is, not the case folded one.
        """
        groups: dict = {}
        for key, entry in local_meta.items():
            mtime, size, full = entry
            rel = self.local_key(key)
            name = _basename(full) if full else rel.rsplit('/', 1)[-1]
            rel_dir = self._local_dir_of(full) if full else (
                rel.rsplit('/', 1)[0] if '/' in rel else '')
            groups.setdefault(rel_dir, {})[name] = (
                float(mtime), int(size), digests.get(key, ''))
        return groups

    # -- content phase -------------------------------------------
    def content_upload(self, dirs, local_meta: dict, digests: dict,
                       index: PackManifest) -> PackManifest:
        """Pack the changed directories, upload them, and return the new
        index.

        The pack of a directory holds the WHOLE directory, so a changed
        file means the directory's pack is rewritten - that is the price of
        the per-directory granularity.  The returned index is not committed
        by this method: the caller commits it after the whole content phase
        validated.
        """
        new_index = PackManifest(index.generation + 1, index.legacy_frozen_at)
        # the directories that are gone here: the user deleted them, the
        # deletion goes to the cloud - they must not come back into the
        # index, or the next sync restores the deleted show
        dropped = set()
        for rel_dir in sorted(dirs):
            self._step()
            files = self._local_files_of(rel_dir, local_meta, digests)
            if not files:
                dropped.add(rel_dir)
                continue
            pack_name = content_digest(files)
            pack_file = self._pack_local_path(pack_name)
            if build_pack(self._lib_dir(rel_dir), pack_file, list(files)) < 0:
                return new_index
            with open(pack_file, 'rb') as fh:
                data = fh.read()
            try:
                self.dbx.put_binary(self._cloud_pack_path(pack_name), data)
            except Exception:
                return new_index
            new_index.set_dir(rel_dir, pack_name, files)
        for rel_dir, entry in index.dirs.items():
            if rel_dir not in new_index.dirs and rel_dir not in dropped:
                new_index.set_dir(rel_dir, entry['pack'], entry['files'])
        return new_index

    def content_download(self, dirs, index: PackManifest,
                         to_delete_local=()) -> list:
        """Fetch the changed directories and apply them locally.

        The pack is unpacked into a staging directory first and validated
        against the manifest; only then are the files written into the
        live directory.  The mtimes come from the manifest, never from the
        ZIP member.

        `to_delete_local` are the files the cloud dropped; they are removed
        here.  Nothing else is removed: a file that the pack does not carry
        may be a local addition, and deleting it would throw away the very
        episode the user just added.
        """
        applied: list = []
        for rel_dir in sorted(dirs):
            self._step()
            entry = index.get_dir(rel_dir)
            if not entry:
                self._download_failed(rel_dir, 'the index names no entry')
                continue
            # the pack may carry members this box does not carry: the
            # extraction takes only the files of the transfer template, so
            # the staging, the check and the write all see the same set
            files = {name: fp for name, fp in entry['files'].items()
                     if self._carried(name)}
            pack_name = entry['pack']
            staging = self._staging_dir(rel_dir)
            DOS.remove(staging)
            if not DOS.mkdirs(staging):
                self._download_failed(rel_dir, f'staging mkdirs failed [{staging}]')
                continue
            pack_file = self._pack_local_path(pack_name)
            try:
                self.dbx.get_binary(self._cloud_pack_path(pack_name), pack_file)
            except Exception as error:
                DOS.remove(staging)
                self._download_failed(
                    rel_dir, f'pack fetch failed [{error}]')
                continue
            try:
                if extract_pack(pack_file, staging, files) < 0:
                    self._download_failed(rel_dir, 'the pack could not be unpacked')
                    continue
                if not self._validate(staging, files):
                    self._download_failed(
                        rel_dir, 'the unpacked files do not match the index')
                    continue
                if not self._apply(staging, rel_dir, files):
                    self._download_failed(rel_dir, 'the files could not be written')
                    continue
                applied.append(rel_dir)
            finally:
                self._discard_pack(pack_file)
                DOS.remove(staging)
        self._delete_local(to_delete_local)
        return applied

    def _download_failed(self, rel_dir: str, reason: str) -> None:
        """Name the directory that did not land and why.

        Every one of these branches must not `continue` in silence: a box that
        cannot write a single file reports a finished sync, and the merge
        commits an index naming the whole library - 81 directories and not one
        file on disk.  A failure has to be visible in the log of the box that
        has it.
        """
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}][sync4] [{rel_dir}] not downloaded: {reason}',
            xbmc.LOGERROR,
        )

    def _delete_local(self, rel_paths) -> None:
        """Remove the files the cloud dropped."""
        for rel in rel_paths:
            rel_dir = rel.rsplit('/', 1)[0] if '/' in rel else ''
            name = rel.rsplit('/', 1)[-1] if '/' in rel else rel
            path = DOS.join(self._lib_dir(rel_dir), name)
            if DOS.exists(path):
                DOS.delf(path)

    # -- helpers -------------------------------------------------
    def _lib_dir(self, rel_dir: str) -> str:
        """The local path of a portable directory of the library.

        The names of the folders are a setting of this box - the index
        carries the portable ones.
        """
        local = self._local_dir(rel_dir) if rel_dir else rel_dir
        return DOS.join(self.lib_dir, local) if local else self.lib_dir

    def _staging_dir(self, rel_dir: str) -> str:
        """The staging directory of one directory.

        It lives under its own folder in the profile, not next to LIB and
        SYNC_TMP: the staging is temporary and must not be mistaken for
        library state.
        """
        name = rel_dir.replace('/', '_').replace('\\', '_') if rel_dir else '_root'
        return DOS.join(self.profile_dir, 'packstage', name)

    def _pack_local_path(self, pack_name: str) -> str:
        return DOS.join(self.profile_dir, pack_name.replace(':', '_') + '.zip')

    @staticmethod
    def cleanup_temporaries(profile_dir: str) -> None:
        """Remove the temporaries of the format-4 transfer.

        The pack copies (sha1_*.zip) and the staging directory are
        temporaries: left behind, every sync leaves another copy of the
        library in the profile.  The copy of the pack that was just
        downloaded is removed by _discard_pack - this is the sweep for
        the ones an interrupted run left behind.
        """
        try:
            _dirs, files = DOS.listdir(profile_dir)
        except Exception:
            return
        for name in files:
            if not (name.startswith('sha1_') and name.endswith('.zip')):
                continue
            if not DOS.delf(DOS.join(profile_dir, name)):
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}][sync4] the pack copy was not '
                    f'removed: [{name}]', xbmc.LOGWARNING,
                )
        staging = DOS.join(profile_dir, 'packstage')
        if DOS.exists(staging) and not DOS.remove(staging):
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][sync4] the staging directory was not '
                f'removed: [{staging}]', xbmc.LOGWARNING,
            )

    @staticmethod
    def _discard_pack(pack_file: str) -> None:
        """Remove a local pack copy.

        A pack is a temporary of the transfer: it is built for the upload
        and it is downloaded for the unpacking.  Left in the profile, every
        sync leaves another copy of the library behind.

        The pack is a FILE - removing it as a directory (DOS.remove walks
        the tree) left every copy behind and Kodi logged an "Error
        removing" for it.
        """
        if not pack_file:
            return
        try:
            if not DOS.delf(pack_file):
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}][sync4] the pack copy was not '
                    f'removed: [{pack_file}]', xbmc.LOGWARNING,
                )
        except Exception:
            pass


    def _cloud_pack_path(self, pack_name: str) -> str:
        return '/%s/%s.zip' % (TAG_PAR_PACKS_DIR, pack_name.replace(':', '_'))

    def _scan_sees_dir(self, rel_dir: str, local_meta: dict) -> bool:
        """Whether the scan of the library sees the directory at all.

        A directory the scan does not see is gone from this box - the
        user deleted it.  The files of a directory that is there are
        found by their path inside the library; the names of the folders
        come from the settings and differ from box to box.
        """
        want = rel_dir.strip('/').casefold()
        prefix = want + '/' if want else ''
        for key in local_meta:
            rel = self.local_key(key).strip('/').casefold()
            if rel.startswith(prefix):
                return True
        return False

    def _local_files_of(self, rel_dir: str, local_meta: dict, digests: dict) -> dict:
        """The local files of one directory, as index fingerprints.

        The location of the library and the names of its folders come
        from the settings - nothing here may be hard coded.  The files
        are therefore found by their path RELATIVE to the library: the
        directory of the index keeps its own spelling ('TV Shows') and
        the keys of the scan are case folded ('tv shows') - the
        comparison happens in the folded space, without any prefix of
        the library.
        """
        out = {}
        want = rel_dir.strip('/').casefold()
        prefix = want + '/' if want else ''
        for key, entry in local_meta.items():
            rel = self.local_key(key).strip('/').casefold()
            if not rel.startswith(prefix):
                continue
            name = rel[len(prefix):]
            if '/' in name:
                continue
            mtime, size, _full = entry
            out[name] = (float(mtime), int(size), digests.get(key, ''))
        return out

    def _validate(self, staging: str, files: dict) -> bool:
        """The staging directory must hold exactly the manifest's files."""
        for name, fp in files.items():
            path = DOS.join(staging, name)
            if not DOS.exists(path):
                return False
        return True

    def _apply(self, staging: str, rel_dir: str, files: dict) -> bool:
        """Write the staged files into the live directory.

        The file write is the atomic one (stage, move the old aside,
        publish); the mtime is applied afterwards, from the manifest.
        Files that the pack does not carry are NOT removed here - a local
        addition lives in the same directory and must survive.
        """
        live = self._lib_dir(rel_dir)
        if not DOS.mkdirs(live):
            self._download_failed(rel_dir, f'the live directory is not writable [{live}]')
            return False
        for name, fp in files.items():
            source = DOS.join(staging, name)
            content = DOS.file2(source, f_type=FRead)
            if not isinstance(content, str):
                self._download_failed(rel_dir, f'the staged file is unreadable [{name}]')
                return False
            if DOS.file(name, live, content, FWrite, True) == -1:
                self._download_failed(rel_dir, f'the file is not writable [{name}]')
                return False
        for name, fp in files.items():
            # best effort - the content is already written and the merge
            # compares content, not the time (apply_mtime says why)
            apply_mtime(DOS.join(live, name), float(fp[0]))
        return True

    # -- decision ------------------------------------------------
    def _pack_summary(self, directory: str) -> str:
        """The sources and the episode count of a pack, by its path."""
        from resources.lib.models.ctvsobj import TVS
        from resources.lib.constants import TAG_PAR_TVSPACK_FILE
        try:
            tvs = TVS(TAG_PAR_TVSPACK_FILE, directory, Import=True)
            eps, _folders, srcs = tvs.get_direct()
            names = [src['src_name'] for src in srcs]
            return f'sources={names} episodes={len(eps)}'
        except Exception as error:
            return f'unreadable: {error}'

    def _pack_records(self, directory: str) -> list:
        """The episode records of a pack, by its path (empty when unreadable)."""
        from resources.lib.models.ctvsobj import TVS
        from resources.lib.constants import TAG_PAR_TVSPACK_FILE
        try:
            tvs = TVS(TAG_PAR_TVSPACK_FILE, directory, Import=True)
            return list(tvs.get_direct()[0])
        except Exception:
            return []

    @staticmethod
    def _pack_state(directory: str):
        """What a pack holds, with the cached series link left out.

        The series link of a source is a hint this box fills the first time
        the source is opened, so two boxes that added the same show hold the
        same records while one pack carries the hint and the other does not.
        Returns ``(records, hints)``, where `hints` counts the sources that
        carry a series link, or None when the pack cannot be read.
        """
        from resources.lib.models.ctvsobj import TVS
        from resources.lib.constants import TAG_PAR_TVSPACK_FILE
        try:
            tvs = TVS(TAG_PAR_TVSPACK_FILE, directory, Import=True)
            episodes, folders, sources = tvs.get_direct()
        except Exception:
            return None
        bare = sorted(
            repr(sorted((name, value) for name, value in src.items()
                        if name != 'src_slink'))
            for src in sources
        )
        hints = sum(1 for src in sources if src.get('src_slink'))
        records = (sorted(repr(rec) for rec in episodes),
                   sorted(repr(rec) for rec in folders),
                   bare, tvs.seq)
        return records, hints

    def _series_link_side(self, rel: str, index: PackManifest) -> str:
        """Which side to keep when a pack disagrees only by a series link.

        A conflict over the pack of one and the same show is not always a
        disagreement: the show was added on both boxes, and the box whose
        user opened the source first filled the cached series link.  The
        dialog would then ask to choose between two identical shows, and
        whichever answer is given the next sync sees the same difference
        again.  The pack that carries the hint is taken and nothing else
        moves.  Empty when the two packs disagree in anything else.
        """
        if '/' not in rel:
            return Empty
        directory, name = rel.rsplit('/', 1)
        from resources.lib.constants import TAG_PAR_TVSPACK_FILE
        if name.casefold() != TAG_PAR_TVSPACK_FILE.casefold():
            return Empty
        directory = self._portable_dir(directory)
        entry = index.get_dir(directory)
        if not entry or not entry.get('pack'):
            return Empty
        local = self._pack_state(self._lib_dir(directory))
        if local is None:
            return Empty
        staging = self._staging_dir(directory)
        pack_file = self._pack_local_path(entry['pack'])
        try:
            self.dbx.get_binary(self._cloud_pack_path(entry['pack']), pack_file)
            if extract_pack(pack_file, staging, entry.get('files') or {}) < 0:
                return Empty
            cloud = self._pack_state(staging)
        except Exception:
            return Empty
        finally:
            self._discard_pack(pack_file)
            DOS.remove(staging)
        if cloud is None or local[0] != cloud[0] or local[1] == cloud[1]:
            return Empty
        return 'mine' if local[1] > cloud[1] else 'theirs'

    def _records_differ(self, local_recs: list, cloud_recs: list) -> str:
        """What the two sides disagree about, record by record.

        The summary of a pack (the source and the episode count) says nothing
        when both sides hold the same source and the same number of episodes:
        the disagreement is then inside the records - the title the provider
        gave an episode, its link, its season.  Both lines of the dialog can be
        identical while the whole difference is the title of two episodes
        ([SD/FullHD] against [SD]), so the user chooses without knowing what
        the choice changes.
        """
        left = {rec.get('new_name'): rec for rec in local_recs}
        right = {rec.get('new_name'): rec for rec in cloud_recs}
        lines = []
        for name in sorted(set(left) | set(right)):
            here, there = left.get(name), right.get(name)
            if here is None or there is None:
                lines.append(f"{name}: only on the {'cloud' if here is None else 'local'}")
                continue
            for field in ('original_name', 'link', 'season'):
                if here.get(field) != there.get(field):
                    lines.append(
                        f"{name}: {field} [{here.get(field)}] vs [{there.get(field)}]"
                    )
        if not lines and local_recs and cloud_recs:
            # the records are the same and only their order differs, which is
            # enough for the pack bytes to differ.  When the order is the same
            # too, the two sides agree and there is nothing to report.
            if [rec.get('new_name') for rec in local_recs] != \
                   [rec.get('new_name') for rec in cloud_recs]:
                return 'the records agree, the order differs'
            return Empty
        shown = lines[:self.DIFF_RECORD_LIMIT]
        if len(lines) > len(shown):
            shown.append(f'and {len(lines) - len(shown)} more')
        return '; '.join(shown)

    def describe_conflict(self, rel: str) -> str:
        """What the two sides of a conflicting pack hold.

        A conflict on a pack means the two boxes changed the same show
        differently.  The names of the sources and the episode names tell
        what changed - the pack bytes themselves say nothing (the order of
        the records may differ while the content is the same).
        """
        # the key of a conflict is the portable path of the pack in the index,
        # so the show is the directory part of it.  There is no _dir_of on this
        # class (it is a method of Format4Decision), and the conflict dialog of
        # the second box got 'not described: Format4Sync object has no attribute
        # _dir_of' - a conflict that cannot be described cannot be resolved.
        directory = self._portable_dir(rel.rsplit('/', 1)[0]) if '/' in rel else rel
        local_dir = self._lib_dir(directory)
        local = self._pack_summary(local_dir)
        local_recs = self._pack_records(local_dir)
        cloud = 'not fetched'
        cloud_recs = []
        entry = self._current_index.get_dir(directory) if self._current_index else None
        if entry and entry.get('pack'):
            pack_name = entry['pack']
            staging = self._staging_dir(directory)
            pack_file = self._pack_local_path(pack_name)
            try:
                self.dbx.get_binary(self._cloud_pack_path(pack_name), pack_file)
                files = entry.get('files') or {}
                if extract_pack(pack_file, staging, files) >= 0:
                    cloud = self._pack_summary(staging)
                    # the staging is removed in the finally, so the records
                    # have to be read while it still holds them
                    cloud_recs = self._pack_records(staging)
            except Exception as error:
                cloud = f'not fetched: {error}'
            finally:
                self._discard_pack(pack_file)
                DOS.remove(staging)
        text = f'local: {local} | cloud: {cloud}'
        if local_recs and cloud_recs:
            # the two summaries above can be identical - the description is
            # only useful when it names what actually disagrees
            diff = self._records_differ(local_recs, cloud_recs)
            if diff:
                text += f' | differs: {diff}'
        return text

    def decide(self, local_meta: dict, digests: dict,
               index_local: PackManifest | None,
               index_cloud: PackManifest | None) -> Format4Decision:
        """Compare the local tree with the cloud index.

        `local_meta` is the local scan: {key: (mtime, size, full path)};
        `digests` is {key: md5}.  The baseline is the index this box
        committed last, the current state is the cloud index.
        """
        decision = Format4Decision()
        self.local_changed = False
        local = {}
        for key, entry in local_meta.items():
            mtime, size, _full = entry
            rel = self.local_key(key)
            local[rel.casefold()] = (float(mtime), int(size),
                                     digests.get(key, ''))
        cloud = self._index_files(index_cloud)
        base = self._index_files(index_local)
        # the directories keep their original spelling - a pack and a local
        # path need the name as it is, not the case folded one
        dirs = self._dir_names(local_meta, index_cloud)
        dirs.update(self._dir_names(local_meta, index_local))

        def dir_of(rel: str) -> str:
            return dirs.get(rel.rsplit('/', 1)[0].casefold()
                            if '/' in rel else '', '')

        for rel in sorted(set(local) | set(cloud) | set(base)):
            loc = local.get(rel)
            cld = cloud.get(rel)
            bse = base.get(rel)
            if loc is None and cld is None:
                # in the baseline, gone from both sides: the deletion was
                # already propagated
                continue
            if loc is None and cld is not None:
                if bse is None:
                    # only in the cloud: it has to be created here
                    decision.download_dirs.add(dir_of(rel))
                    decision.to_download.append(rel)
                else:
                    # the baseline had it and the local copy is gone: the
                    # user deleted it here.  The deletion goes to the
                    # cloud - the file is NOT restored, or every deleted
                    # show would come back with the next sync.
                    decision.upload_dirs.add(dir_of(rel))
                continue
            if loc is not None and cld is None:
                if bse is None:
                    if index_local is None:
                        # This box has NO baseline at all: the cloud is the
                        # master and the box may hold a show that the other
                        # box deleted.  Without a baseline the two cannot be
                        # told apart - a new show and a deleted one look
                        # the same.  So nothing is uploaded (the deletion
                        # must not be undone) and nothing is deleted (the
                        # data of this box must not be lost).  The next
                        # sync, with a baseline, tells the two apart.
                        decision.kept_local.append(rel)
                        continue
                    # only here and never in the baseline: a local addition
                    decision.upload_dirs.add(dir_of(rel))
                    decision.added.append(rel)
                else:
                    # the baseline had it and the cloud dropped it: the cloud's deletion wins
                    # and the local copy goes too.
                    # The pack of that directory is not touched - the file
                    # is simply not in it any more.
                    decision.to_delete_local.append(rel)
                continue
            loc_changed = _changed(loc, bse)
            cld_changed = _changed(cld, bse)
            if bse is None:
                # No baseline on this box: this is its first format-4
                # sync, so there is nothing to arbitrate with.  The cloud
                # decides - the box adopts the state the migration
                # prepared.  A dialog per file would be a wall of
                # conflicts over a difference that is not a change at all
                # (the platform spelling of the path inside the .strm is
                # enough to make every file differ).
                if loc_changed and cld_changed and not _same_content(loc, cld):
                    xbmc.log(
                        f'[{TAG_PAR_SCRIPT_ID}][sync4] no baseline on this box '
                        f'- the cloud decides for [{rel}]',
                        xbmc.LOGWARNING,
                    )
                decision.download_dirs.add(dir_of(rel))
                continue
            if loc_changed and cld_changed:
                if _same_content(loc, cld):
                    # the same content behind different metadata - the
                    # hash settles it without a download
                    decision.unchanged += 1
                    continue
                decision.conflicts[rel] = 'both'
                continue
            if loc_changed:
                decision.upload_dirs.add(dir_of(rel))
            elif cld_changed:
                decision.download_dirs.add(dir_of(rel))
            else:
                decision.unchanged += 1
        return decision
