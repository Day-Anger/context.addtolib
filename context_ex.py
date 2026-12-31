# context_ex.py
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
########## CONTEXT MENUE ACTIONS:

##### Import local modules ...
from resources.lib.common import (
    CSRC, add_fol_src, add_mov, add_tvs, backup, check_lib_folders, checkfile, clean_orphan_strm_tree,
    clear_tvs_upd, confirm, create_name, delete_tvs, errord, exclude_upd_plug, get_all_tvs, get_tvs_plugs,
    get_all_sort_backups, global_update_check, is_gl_up_process, is_no_gl_up, is_upd_now, join_tvs,
    load_tvs_upd, norm_target_name, parse_backupname, rebuild_link_table, remove_eps, remove_src,
    remove_all_backups, ren_eps, rename_src, rename_tvs, rescan_src, restore_all_tvs, restore_tvs,
    restore_lib, backup_member, restore_settings, save_tvs_upd, set_upd_src, src_renamer, tit_name,
    upd_fol_src, updnow,
)
from resources.lib import persistence
from resources.lib.constants import (
    CR, Colon, Empty, FRead, FWrite, NewLine, Space, TAG_ACT_AUTOBACKUP, TAG_ACT_BACKUP,
    TAG_ACT_CHCOLOR, TAG_ACT_DBXCONNECT, TAG_ACT_DBXDISCONNECT, TAG_ACT_DONOTHING,
    TAG_ACT_LPRESET, TAG_ACT_REMBACK, TAG_ACT_RENAMER, TAG_ACT_RESETTBU, TAG_ACT_RESKIN,
    TAG_ACT_RESTBACK, TAG_ACT_SHADOWUPD, TAG_ACT_STARTSRV, TAG_ACT_STOPSRV, TAG_ACT_SYNC,
    TAG_ACT_WATCHSYNC, TAG_ACT_WMARK, TAG_ACT_PENDING,
    TAG_CFR_RESTCFG, TAG_CFR_WMARK,
    TAG_ERR_BADZIP, TAG_ERR_NORESTCFG, TAG_ERR_NOWMARK, TAG_ERR_OK_RESTCFG, TAG_ERR_OK_WMARK,
    TAG_ERR_OK_QUEUED, TAG_ERR_OK_PENDING, TAG_ERR_PENDING, TAG_TTL_SERVICE_PENDING,
    TAG_TTL_WMARK, TAG_PAR_ATL_DIR, TAG_PAR_WS_FILE, TAG_PAR_WS_RESTORE_FILE,
    TAG_CFR_CLEANVL, TAG_CFR_EXCLPLUG, TAG_CFR_UNLOCK, TAG_CND_DBXNOAUTH,
    TAG_CND_FOUND, TAG_CND_ISMOV, TAG_CND_LISTEMPTY, TAG_CND_NEWFRC, TAG_CND_NEWSRC,
    TAG_CND_NOGL, TAG_CND_NOTFOUND, TAG_CND_NOTISMOV, TAG_CND_NOUPD,
    TAG_CND_NOUPDPRC, TAG_CND_OLDFRC, TAG_CND_OLDSRC, TAG_CND_UPDPRC,
    GO_TARGET_GRACE, TAG_CON_EXT, TAG_CON_LOCAL, TAG_CON_VID, TAG_DLG_CORR1, TAG_DLG_CORR2, TAG_DLG_CORR3,
    TAG_DLG_CORR_FORCE, TAG_DLG_CORR_UNL, TAG_DLG_CURRTVS, TAG_DLG_EXCLADDON, TAG_DLG_INNM,
    TAG_DLG_INSE, TAG_DLG_LOCKSYQ, TAG_DLG_MOVIEDEL, TAG_DLG_NUMSKIP, TAG_DLG_PBT2,
    TAG_DLG_PBTREM, TAG_DLG_RENM, TAG_DLG_SRCSTALE, TAG_DLG_TVSDEL, TAG_ERR_DBXISLOCK, TAG_ERR_DEDLINK,
    TAG_ERR_MERGEABORT,
    TAG_ERR_LIB, TAG_ERR_LIBACT, TAG_ERR_LOCK, TAG_ERR_NOBCKPATH, TAG_ERR_NODBXCONNECT,
    TAG_ERR_INCINPUT, TAG_ERR_LISTEMPTY,
    TAG_ERR_SRCMISSING, TAG_ERR_SRCMISSING2,
    TAG_ERR_NONAME, TAG_ERR_NOTFILE, TAG_ERR_NOTOJOIN, TAG_ERR_OK, TAG_ERR_OK_ADDFOL, TAG_ERR_OK_BACKUP,
    TAG_ERR_OK_BRWSREN, TAG_ERR_OK_CHKNEW, TAG_ERR_OK_DBXSMAC, TAG_ERR_OK_DBXSMDL,
    TAG_ERR_OK_DBXSMMG, TAG_ERR_OK_DBXSMUP, TAG_ERR_OK_DBXWSMAC, TAG_ERR_OK_DBXWSMDL, TAG_ERR_OK_DBXWSMUP,
    TAG_ERR_OK_DELETE, TAG_ERR_OK_EPSREM, TAG_ERR_OK_EXCLUPLUG, TAG_ERR_OK_JOIN,
    TAG_ERR_OK_MOVADD, TAG_ERR_OK_MTVSDEL, TAG_ERR_OK_NEWFRC, TAG_ERR_OK_NOBACK,
    TAG_ERR_OK_REBSTL, TAG_ERR_OK_REMBACK, TAG_ERR_OK_REMSRC, TAG_ERR_OK_RENAMER,
    TAG_ERR_OK_RESCAN, TAG_ERR_OK_RESCANALLS, TAG_ERR_OK_RESCANFULL, TAG_ERR_OK_RESTBACK,
    TAG_ERR_OK_RESTOR, TAG_ERR_OK_RESTOREALL, TAG_ERR_OK_SETUPD, TAG_ERR_OK_SRCREN,
    TAG_ERR_OK_SYNCLOCK, TAG_ERR_OK_SYNCUNLOCK, TAG_ERR_OK_TVSADD, TAG_ERR_OK_TVSREN,
    TAG_ERR_OK_TVSUPD, TAG_ERR_OK_UPDFOL, TAG_ERR_OL, TAG_MNU_ADDEXIST, TAG_MNU_ADDFOL,
    TAG_MNU_ADDNEW, TAG_MNU_ADVADD, TAG_MNU_ADVLSORT, TAG_MNU_ADVLSORTDOWN,
    TAG_MNU_ADVLSORTUP, TAG_MNU_ATVS, TAG_MNU_ATVSNM, TAG_MNU_ATVSNUMT, TAG_MNU_ATVSSERT,
    TAG_MNU_BACK, TAG_MNU_BACKMAIN, TAG_MNU_BRWSREN, TAG_MNU_CANCEL, TAG_MNU_CHKNEW,
    TAG_MNU_CHKNEWGL, TAG_MNU_CONTUPD, TAG_MNU_DBSYNC, TAG_MNU_DEFNM, TAG_MNU_DEFNMMOV,
    TAG_MNU_DELETE, TAG_MNU_DELMOV, TAG_MNU_DELTVS, TAG_MNU_EPSLISTCORR, TAG_MNU_FOLDMODE,
    TAG_MNU_HELP, TAG_MNU_JOIN, TAG_MNU_MORE, TAG_MNU_MOV, TAG_MNU_NEW, TAG_MNU_NEWNMMOV,
    TAG_MNU_NO, TAG_MNU_NUMBCORR, TAG_MNU_OK, TAG_MNU_OPEN, TAG_MNU_PBTYPES, TAG_MNU_RAWADD,
    TAG_MNU_REBSTL, TAG_MNU_REMARKALL, TAG_MNU_REMSRC, TAG_MNU_RESCAN, TAG_MNU_RESCANALLS,
    TAG_MNU_RESCANFULL, TAG_MNU_RESTORE, TAG_MNU_RESTOREALL, TAG_MNU_SEANUM, TAG_MNU_SEASON,
    TAG_MNU_SEQNUM, TAG_MNU_SERDEF, TAG_MNU_SERTPL, TAG_MNU_SET,
    TAG_MNU_SHOWALL, TAG_MNU_SM, TAG_MNU_SMM, TAG_MNU_SRCMAN, TAG_MNU_SRCREN, TAG_MNU_SRE,
    TAG_MNU_STARTADD, TAG_MNU_TVS, TAG_MNU_TVSMAN, TAG_MNU_TVSREN, TAG_MNU_TVSSTALN,
    TAG_MNU_TVSU, TAG_MNU_UPDFOL, TAG_MNU_UPDMAN, TAG_MNU_VIDLIBCLN, TAG_MNU_VIDLIBU,
    TAG_MNU_YES, TAG_PAR_BSFOLDER,
    TAG_PAR_CALLURLTMPL, TAG_PAR_COLORS_FILE, TAG_PAR_LNKRETRY, TAG_PAR_LNSEP, TAG_PAR_MNUCOLORFORMAT,
    TAG_PAR_EMPTY_TOLD, TAG_PAR_LIB_FOLDER, TAG_PAR_REPFN, TAG_PAR_RESFOLDER, TAG_PAR_SCRIPT_ID, TAG_PAR_SETDEF,
    TAG_PAR_SKINSFOLDER, TAG_PAR_SRCMISSING_MAX, TAG_PAR_STL_FILE,
    TAG_PAR_STRARTF, TAG_PAR_STRARTF_OWNER, TAG_PAR_SYNCREQ_FILE, TAG_PAR_TTLQ,
    TAG_PAR_TVSDEFSEASON, TAG_PAR_TVSPACK_FILE, TAG_PAR_TVSRAWFILE, TAG_TTL_ADDTVS,
    TAG_TTL_ADVADD, TAG_TTL_BCKNM, TAG_TTL_BRWSREN, TAG_TTL_BRWSRENEP, TAG_TTL_CHKUPD,
    TAG_TTL_CHSNAME, TAG_TTL_COLORIZE, TAG_TTL_ENTNAME, TAG_TTL_ENTNAMEM, TAG_TTL_EXITVS,
    TAG_TTL_LOCKSY, TAG_TTL_MAINMNU, TAG_TTL_NEWEPS, TAG_TTL_NM, TAG_TTL_RAWADDEPS,
    TAG_TTL_RESKIN, TAG_TTL_RESTBACK, TAG_TTL_SVIDDB, TAG_TTL_SWS, TAG_TTL_SYNCAUTO,
    TAG_TTL_SYNCSENDCH, TAG_TTL_SYNCPREP, TAG_TTL_SYNCUNLOCK, TAG_TYP_FILE,
    TAG_TYP_FOLDER, TAG_TYP_MOV, TAG_TYP_TVS,
)
from resources.lib.utils.deecode import de
from resources.lib.utils.tools import (
    clear_library_writes, inte, is_wait, library_writes, norm_name,
    take_library_writes, wait,
)
from resources.lib.kodi import help
from resources.lib.kodi.menues import sub_menue, TagMenue
from resources.lib.common import EmgrControl, VideoLib
from resources.lib.kodi.un import LIB, addon, tl, tla
from resources.lib.kodi.progress import CProgress
from resources.lib.models.call import get_pbtypes_list, get_url_prefix, PlayersTable, prefix_to_name
# NOTE: services.sync is imported LAZILY (see dbx_sync_init) - it pulls GUI +
# progress + the Dropbox chain, dead weight on every startup for users
# without sync (perf doc rule #1: lazy heavy imports).
import resources.lib.kodi.gui as GUI
import resources.lib.models.ctvsobj as CTVS
import resources.lib.models.li2_ as LI2M
import resources.lib.repositories.dos as DOS
import resources.lib.repositories.li2 as LI
import resources.lib.services.sync_format4 as sync_format4
import os
import pickle
import threading
import time
import uuid
# Kodi runtime module.  Required by the lock-contention and remote-lock
# diagnostics below: without it those paths raised NameError instead of
# logging, which is how a "make it visible" change turned into a crash.
import xbmc


_background_state = threading.local()


def set_background(value: bool) -> None:
    _background_state.value = bool(value)


def is_background() -> bool:
    return bool(getattr(_background_state, 'value', False))


# A manual action waits this long for the startup guard instead of being
# refused outright: 5 x 0.4s ~= 2s - long enough for a short background
# action to finish, short enough not to stall the UI on a genuinely stuck one.
GUARD_WAIT_TRIES = 5
GUARD_WAIT_STEP = 0.4

### What a read-only run (the library is busy) may do: browse, open the
### sub menus that are gated item by item, and start work that is queued for
### the service.  Everything not listed here writes the library and needs the
### guard this run does not hold.
_READONLY_TAGS = frozenset((
    TAG_MNU_OPEN, TAG_MNU_HELP, TAG_MNU_SET,
    TAG_MNU_TVSMAN, TAG_MNU_SRCMAN, TAG_MNU_UPDMAN,
    TAG_MNU_MOV, TAG_MNU_TVS, TAG_MNU_ADVADD, TAG_MNU_RAWADD,
    TAG_MNU_RESCAN, TAG_MNU_VIDLIBU, TAG_MNU_VIDLIBCLN,
))


##### Main ...
class _QueuedItems:
    """The fields `add_mov` reads from a list item.

    A queued movie add has no list item behind it: the queue carries the
    values the user saw when he asked for it.
    """

    def __init__(self, current: str, link: str) -> None:
        self.vid_curr = current
        self.vid_link = link
        self.vid_is_folder = False


class PlgMain(GUI.CAltDTmpl):

    # A manual run that meets a busy guard opens read-only instead of
    # refusing: the user may browse and add, and an add is queued for the
    # service.  Nothing that writes the library runs in this mode.
    read_only: bool = False

    # read from other modules: `last_run` is False on the early returns
    # (lock taken / lib missing) and srv.CAction keeps its timer when the
    # work did not happen; `last_lock_owned` tells ctx.py whether a failed
    # run may release the lock it holds
    last_run: bool = False
    last_lock_owned: bool = False
    last_lock_token: str = ''

    # _cleanObject removed - `del obj` deleted the local parameter only

    def lockal_changes_now(self) -> bool:
        changes = self.dbx.get_local_changes()
        if changes:
            self.dbx.create_sync_file()
        return changes

    def changer(self, action, tag) -> None:
        if tag not in [TAG_MNU_CANCEL]: return
        if action and action not in [TAG_ACT_SHADOWUPD]:
            return
        if self.sync_alred:
            self.sync_alred = False
            return

        if self.use_changer:
            self.use_changer = False
            if self.lockal_changes_now() and addon.USESYNC and self.dbx.is_authorize():
                # A change asks for a sync; the run itself is coalesced, so a
                # series added season by season is one run and not one per
                # season (see _request_sync).
                self._request_sync()

    def _request_sync(self) -> None:
        """Ask for a sync instead of starting one per change.

        A series is added season by season, and one run per completed action
        means ten syncs for ten seasons: each takes the cloud lock and writes
        the index, and the next add keeps meeting the lock of the previous run.
        The request is a marker in the profile; the service's sync action picks
        it up once the library has been quiet for `srv.SYNC_REQUEST_QUIET_SEC`
        and runs once for all the changes.

        The request is only for the timer: with the automatic synchronization
        off (`autosync`) the service never runs that action, and without the
        service there is nobody to ask at all - in both cases the run stays in
        this process, which is the behaviour the addon had before.
        """
        if not addon.USESRV or not addon.AUTOSYNC:
            self._sync_in_background()
            return
        if DOS.file(TAG_PAR_SYNCREQ_FILE, addon.profile, str(time.time()),
                    f_type=FWrite, f_rew=True) == -1:
            # a marker that cannot be written must not swallow the sync:
            # fall back to the run of this process
            self._sync_in_background()

    def _sync_in_background(self) -> None:
        """Start the sync in a thread, so the addon gives the lock back.

        The sync has its own lock (the local guard of the sync), so it
        does not need the lock of the addon - and the addon must not
        hold it while the sync runs.
        """
        plg = self

        def _run() -> None:
            try:
                plg.act_sync(hide=True)
                # The service's sync action asks LAACTT before its cadence run: a
                # background sync that stamped nothing was run again on the timer,
                # and the second run found nothing to transfer.
                EmgrControl().set_laactt(TAG_ACT_SYNC)
                # act_sync is called here directly, not through do_action, so
                # the scans it deferred have no other flush point.
                plg.flush_scans()
            except Exception as error:
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}] the background sync failed: '
                    f'[{error}]', xbmc.LOGWARNING,
                )

        thread = threading.Thread(target=_run, name='atl-sync', daemon=True)
        thread.start()


    @staticmethod
    def _open_startup_guard(create: bool = False):
        path = os.path.join(addon.profile, TAG_PAR_STRARTF + '.guard')
        if not create and not os.path.exists(path):
            return None
        flags = os.O_CREAT | os.O_RDWR | getattr(os, 'O_BINARY', 0)
        try:
            fd = os.open(path, flags, 0o600)
        except OSError:
            return None
        try:
            if os.name == 'nt':
                import msvcrt
                if os.fstat(fd).st_size == 0:
                    os.write(fd, b'0')
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (ImportError, OSError):
            try:
                os.close(fd)
            except OSError:
                pass
            return None
        return fd

    @staticmethod
    def _close_startup_guard(fd) -> None:
        try:
            if os.name == 'nt':
                import msvcrt
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_UN)
        except (ImportError, OSError):
            pass
        finally:
            try:
                os.close(fd)
            except OSError:
                pass

    def _acquire_startup_guard(self) -> bool:
        if getattr(self, '_startup_guard_fd', None) is not None:
            return True
        fd = self._open_startup_guard(create=True)
        if fd is None:
            return False
        self._startup_guard_fd = fd
        return True

    def _release_startup_guard(self) -> None:
        fd = getattr(self, '_startup_guard_fd', None)
        if fd is None:
            return
        self._close_startup_guard(fd)
        self._startup_guard_fd = None

    @staticmethod
    def _clear_owner_lock_under_guard(lock_path: str, owner_path: str) -> bool:
        if not (DOS.exists(lock_path) and DOS.exists(owner_path)):
            return False
        if DOS.delf(lock_path) is False and DOS.exists(lock_path):
            return False
        if DOS.delf(owner_path) is False and DOS.exists(owner_path):
            return False
        return True

    @classmethod
    def clear_stale_startup_lock(cls) -> bool:
        """Remove an owner-fenced lock when its OS guard is no longer held."""
        lock_path = DOS.join(addon.profile, TAG_PAR_STRARTF)
        owner_path = DOS.join(addon.profile, TAG_PAR_STRARTF_OWNER)
        guard_path = os.path.join(addon.profile, TAG_PAR_STRARTF + '.guard')
        if (not os.path.exists(guard_path)
                or not DOS.exists(lock_path)
                or not DOS.exists(owner_path)):
            return False
        fd = cls._open_startup_guard()
        if fd is None:
            return False
        try:
            return cls._clear_owner_lock_under_guard(lock_path, owner_path)
        finally:
            cls._close_startup_guard(fd)

    @staticmethod
    def release_lock_if_owned(lock_path: str, owner_path: str, token: str) -> bool:
        """Delete a lock only when its owner sidecar still has our token."""
        if not token:
            return False
        current = DOS.file2(owner_path, f_type=FRead)
        if current != token:
            return False
        if DOS.delf(lock_path) is False and DOS.exists(lock_path):
            return False
        if DOS.delf(owner_path) is False and DOS.exists(owner_path):
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}] owner sidecar cleanup failed: [{owner_path}]',
                xbmc.LOGWARNING,
            )
            return False
        return True

    def _report_lock_contention(self) -> None:
        if not getattr(self, 'background', False):
            errord(TAG_ERR_LOCK, Empty)

    def started(self, action=Empty, lock=True) -> bool:
        file = TAG_PAR_STRARTF
        owner_file = TAG_PAR_STRARTF_OWNER
        filepath = DOS.join(addon.profile, file)
        owner_path = DOS.join(addon.profile, owner_file)

        if not lock:
            if getattr(self, 'read_only', False):
                # this run never held the guard: the lock of the busy run
                # belongs to another process and must survive
                return True
            token = getattr(self, 'lock_owner_token', '')
            if token:
                self.release_lock_if_owned(filepath, owner_path, token)
            elif not DOS.exists(owner_path):
                # Legacy lock files have no owner sidecar.  Preserve the old
                # direct-call cleanup contract; new locks are always fenced.
                DOS.delf(filepath)
            self.lock_owner_token = ''
            PlgMain.last_lock_owned = False
            PlgMain.last_lock_token = ''
            self._release_startup_guard()
            return True

        if not self._acquire_startup_guard():
            # A manual action must not lose to a short background action that
            # happens to hold the guard right now - that surfaced as
            # "sync process is locked" while a 10s service action was running.
            # Background actions keep the immediate-refusal contract: they
            # retry on their own timer, and waiting there would only deepen
            # the pile-up.
            if not getattr(self, 'background', False):
                for _ in range(GUARD_WAIT_TRIES):
                    wait(GUARD_WAIT_STEP)
                    if self._acquire_startup_guard():
                        break
        if not self._acquire_startup_guard():
            if not getattr(self, 'background', False) and not action:
                # The library is busy with a scan, a sync or an update - the
                # norm, not a fault.  A manual run opens read-only: the user
                # browses, and an add is queued for the service instead of
                # being refused.
                self.read_only = True
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}] the library is busy - this run '
                    f'is read-only, adds are queued', xbmc.LOGINFO,
                )
                return True
            if DOS.exists(filepath) or DOS.exists(owner_path):
                self._report_lock_contention()
            return False
        keep_guard = False
        try:
            self.lock_owner_token = ''
            PlgMain.last_lock_owned = False
            PlgMain.last_lock_token = ''
            if DOS.exists(filepath):
                if not self._clear_owner_lock_under_guard(filepath, owner_path):
                    if not action:
                        calln = inte(DOS.file2(filepath, f_type=FRead))
                        if calln < 2:
                            DOS.file2(filepath, str(calln + 1), f_rew=True)
                            errord(TAG_ERR_LOCK, Empty)
                            return False
                        if not confirm(TAG_CFR_UNLOCK):
                            return False
                        wait(2)
                        token = uuid.uuid4().hex
                        if DOS.file2(owner_path, token, f_rew=True) == -1:
                            return False
                        self.lock_owner_token = token
                        PlgMain.last_lock_token = token
                        PlgMain.last_lock_owned = True
                    else:
                        self._report_lock_contention()
                        return False
            if not DOS.exists(filepath):
                # The guard is held across the legacy existence check and
                # write, closing the old check-then-create race.
                if DOS.file2(filepath, str(0), f_rew=False) == -1:
                    return False
                token = uuid.uuid4().hex
                if DOS.file2(owner_path, token, f_rew=True) == -1:
                    DOS.delf(filepath)
                    return False
                self.lock_owner_token = token
                PlgMain.last_lock_token = token
                PlgMain.last_lock_owned = True
            keep_guard = True
            return True
        finally:
            if not keep_guard:
                self._release_startup_guard()

    def __del__(self):
        try:
            self._release_startup_guard()
        except Exception:
            pass

    def check_exilib(self, action) -> bool:
        made = DOS.mkdirs(LIB.lib)
        there = DOS.exists(LIB.lib)
        if not there:
            # the library path is the whole point of the check - log what it
            # resolved to, so a failure is a fact and not a guess
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}] library unavailable: path=[{LIB.lib}] '
                f'mkdirs={made} exists={there} libpath=[{addon.libpath}]',
                xbmc.LOGWARNING,
            )
            if not action:
                errord(TAG_ERR_LIB, Empty)
                self.mnu_set()
                return False

            elif action != TAG_ACT_LPRESET:
                errord(TAG_ERR_LIBACT, Empty)
                return False

        return True

    def set_tvs(self, path, is_found) -> None:
        self.path = path
        self.is_found = is_found
        if self.is_movie and is_found:
            self.is_movie = False
            self.forcetvstitle = True
        self.TVS = CTVS.TVS(TAG_PAR_TVSPACK_FILE, path, is_found)
        self.set_src()

    def set_li(self, dir_path=Empty, src_name=Empty) -> None:
        self.items = LI.VidItems(dir_path, src_name)

    def import_li(self, filename) -> None:
        filepath = DOS.join(addon.profile, filename)
        try:
            with open(filepath, 'rb') as file:
                _object = pickle.load(file)
        except Exception:
            # dump vanished or went bad mid-read (LFM race) - fall back
            # to a live scan; starter() must not mistake this for a fatal
            # error (its blanket handler deletes lock_started + spams)
            self.set_li()
            return
        DOS.delf(filepath)
        self.items = _object

    def load_li(self, items) -> None:
        self.items = items

    def set_link_table(self) -> None:
        self.link_table = CTVS.CLinkTable(TAG_PAR_STL_FILE, LIB.lib)

    def set_src(self) -> None:
        self.src = CSRC(*self.TVS.get_names_and_links())

    def set_file(self, rep=False) -> None:
        self.is_found, self.container, self.path, is_ol, self.is_movie = checkfile(self.items, self.link_table)
        if rep and is_ol: errord(TAG_ERR_OL, Empty)

    def lib_clean(self, path=None, ask: bool = True) -> bool:
        # dead always/report params removed (never read)
        # default path=None → LIB.lib: CleanLibrary(video, LIB.lib) — only
        # the ATL library, never the whole Kodi video library (other add-ons'
        # records and their watched state must not be touched)
        # ask=False is used when the confirmation was already answered before
        # a modal progress was opened: a prompt behind that bar would hang.
        if ask and not GUI.dlg_yn(tl(TAG_CFR_CLEANVL)):
            return False
        GUI.lib_clean(path if path is not None else LIB.lib)
        return True

    def _scan_target(self, dir: str) -> str:
        """The path to hand to UpdateLibrary for a folder this run wrote.

        A show folder is scanned through the source root. Kodi takes the show
        title from the folder name only when the folder is a child of a path
        that has content set on it; a show folder that has content on itself is
        listed file by file instead, and every .strm is then searched as a show
        title - "ronin s01e01" finds nothing. Content on a folder is set only by
        the content dialog, and it survives removing the show from the library,
        so a show folder can be in that state for a whole run. The root always
        has content, so its direct children are always taken as show folders,
        whatever the folder's own row says.
        """
        if DOS.compath_start(dir, LIB.tvsf):
            return LIB.tvsf
        return dir

    def lib_update(self, path=None) -> None:
        # Scan only what this run wrote. A scan of a folder nothing changed
        # walks every file and finds what the database already knows, and the
        # same folder was scanned twice for one source: mnu_rawadd scanned it
        # after writing, _mnu_chknew scanned it again with nothing written in
        # between. The mark is what tells the two apart.
        written = take_library_writes(path)
        if not written:
            if path is None:
                # An explicit "Update library" asks for the library itself, not
                # for a folder this run wrote - it has to scan even when the
                # run wrote nothing.
                written = [LIB.lib]
            else:
                return
        # One scan covers every show folder written in this run: the scan of the
        # root walks its children and skips the folders whose fast hash did not
        # change, so the written ones are the only ones it reads.
        targets: list[str] = []
        for dir in written:
            target = self._scan_target(dir)
            if target not in targets:
                targets.append(target)
        # getattr, not self.background: the run state is set by __init__, and a
        # run that returned before __init__ reached it (lock taken, lib missing)
        # must not crash here.
        if getattr(self, 'background', False):
            pending = getattr(self, '_scan_pending', None)
            if pending is None:
                pending = self._scan_pending = []
            for target in targets:
                if target not in pending:
                    pending.append(target)
            return
        for target in targets:
            GUI.lib_update(target)
        if self.container in [TAG_CON_VID, TAG_CON_LOCAL]:
            GUI.refresh()

    def flush_scans(self) -> int:
        """Scan what a background run wrote - once per path.

        A background run has no window to refresh and nobody watching the
        container, so the folders it wrote are scanned once at the end of the
        action instead of once per source. The pending entries are the scan
        targets, so several show folders written in one run flush as one scan
        of the source root.
        """
        pending = getattr(self, '_scan_pending', None) or []
        self._scan_pending = []
        for dir in pending:
            GUI.lib_update(dir)
        return len(pending)

    def back(self) -> None:
        GUI.back()

    def do_action(self, action=Empty) -> None:
        ## Redefine values ... 
        self.set_src()
        self.is_new_source = self.src.isnewsrc(self.items.vid_c_path)
        self.is_new_fol_source = self.src.isnewfrc(self.items.vid_c_path)

        ## Delete existing menues ...
        for _attr in ('main_menue', 'tvsm_menue', 'srcm_menue'):
            if hasattr(self, _attr):
                delattr(self, _attr)

        ## Title correction ...
        item_title = self.items.vid_curr

        if (self.container in [TAG_CON_VID]
                and not item_title.endswith('.strm')
                and not self.forcetvstitle) or self.is_movie:
            correct_title = de(item_title)
        else:
            correct_title = de(norm_name(self.TVS.lib_name))
        ## Define Visible conditions ...
        cur_vis_cond = {
            self.container,
            TAG_CND_NOTFOUND if not self.is_found else TAG_CND_FOUND,
            TAG_CND_NEWSRC if self.is_new_source else TAG_CND_OLDSRC,
            TAG_CND_NEWFRC if self.is_new_fol_source else TAG_CND_OLDFRC,
            TAG_TYP_FOLDER if self.items.vid_is_folder else TAG_TYP_FILE,
            TAG_CND_LISTEMPTY if self.items.vid_is_empty else Empty,
            TAG_CND_NOUPD if not addon.ADDUPD else Empty,
            TAG_CND_UPDPRC if is_gl_up_process() else TAG_CND_NOUPDPRC,
            TAG_CND_NOGL if is_no_gl_up() else Empty,
            TAG_CND_NOTISMOV if not self.is_movie else TAG_CND_ISMOV,
            TAG_CND_DBXNOAUTH if not self.dbx.is_authorize() else Empty,
        }

        self.main_menue = TagMenue(
            *self._main_menu_items(),
            page_limit=addon.MNUITMNUM, cancel_tag=TAG_MNU_CANCEL,
            back_tag=TAG_MNU_BACK, next_tag=TAG_MNU_MORE,
            vis_cond=cur_vis_cond,
            title=correct_title,
            addict=tla(TAG_TTL_MAINMNU),
        )

        ## Define Sub Menues ... 
        self.tvsm_menue = TagMenue(
            {'pos': 0, 'tag': TAG_MNU_SHOWALL, 'hideCond': {}},
            {'pos': 1, 'tag': TAG_MNU_JOIN, 'hideCond': {}},
            {'pos': 2, 'tag': TAG_MNU_DELETE, 'hideCond': {}},
            {'pos': 3, 'tag': TAG_MNU_TVSREN, 'hideCond': {}},
            {'pos': 4, 'tag': TAG_MNU_RESTORE, 'hideCond': {}},
            {'pos': 5, 'tag': TAG_MNU_RESTOREALL, 'hideCond': {}},
            {'pos': 6, 'tag': TAG_MNU_REBSTL, 'hideCond': {}},
            {'pos': 7, 'tag': TAG_MNU_RESCANFULL, 'hideCond': {}},
            page_limit=addon.MNUITMNUM, cancel_tag=TAG_MNU_BACKMAIN,
            back_tag=TAG_MNU_BACK, next_tag=TAG_MNU_MORE,
            vis_cond=cur_vis_cond,
            title=tit_name(TAG_MNU_TVSMAN, self.TVS.lib_name),
            addict=tla(TAG_TTL_MAINMNU) + TAG_PAR_LNSEP + tla(TAG_MNU_TVSMAN),
        )

        self.srcm_menue = TagMenue(
            {'pos': 0, 'tag': TAG_MNU_RESCAN, 'hideCond': {
                TAG_CON_LOCAL, TAG_CON_VID,
                TAG_CND_NOTFOUND, TAG_CND_NEWSRC}},
            {'pos': 1, 'tag': TAG_MNU_BRWSREN,
             'hideCond': {TAG_CND_NOTFOUND}},
            {'pos': 2, 'tag': TAG_MNU_REMSRC,
             'hideCond': {TAG_CND_NOTFOUND}},
            {'pos': 3, 'tag': TAG_MNU_SRCREN,
             'hideCond': {TAG_CND_NOTFOUND}},
            {'pos': 4, 'tag': TAG_MNU_RESCANALLS,
             'hideCond': {TAG_CND_NOTFOUND}},
            page_limit=addon.MNUITMNUM, cancel_tag=TAG_MNU_BACKMAIN,
            back_tag=TAG_MNU_BACK, next_tag=TAG_MNU_MORE,
            vis_cond=cur_vis_cond,
            title=tit_name(TAG_MNU_SRCMAN, self.TVS.lib_name),
            addict=tla(TAG_TTL_MAINMNU) + TAG_PAR_LNSEP + tla(TAG_MNU_SRCMAN),
        )

        # updtMenue removed - it was built on every do_action but never
        # shown (dead allocation); TAG_MNU_SHDIR ("Show source") was
        # unreachable with it

        _mnu_tags = (
            TAG_MNU_TVS, TAG_MNU_TVSU, TAG_MNU_TVSMAN,
            TAG_MNU_SRCMAN, TAG_MNU_DELETE, TAG_MNU_RESTORE,
            TAG_MNU_TVSREN, TAG_MNU_REMSRC, TAG_MNU_SRCREN,
            TAG_MNU_CHKNEW, TAG_MNU_BRWSREN, TAG_MNU_PBTYPES,
            TAG_MNU_VIDLIBU, TAG_MNU_VIDLIBCLN, TAG_MNU_DBSYNC,
        )
        if self.result not in _mnu_tags and not action:
            self.page_num, self.result = self.main_menue.show(self.page_num)

        elif action:
            self.result = action

        if self.read_only and self.result not in _READONLY_TAGS:
            # Everything else writes the library (pack, strm, link table,
            # scans) and needs the guard this run does not hold.
            errord(TAG_ERR_LOCK, Empty)
            self.result = TAG_MNU_CANCEL
            return

        ## Show Sub menues ...   
        if self.result == TAG_MNU_SRCMAN:
            self.srcm_page, self.result = self.srcm_menue.show(self.srcm_page)
        elif self.result == TAG_MNU_TVSMAN:
            self.tvsm_page, self.result = self.tvsm_menue.show(self.tvsm_page)


        ## Parse results ...
        if self.result == TAG_MNU_ADDFOL:
            self.result = self.mnu_addfol()
        elif self.result == TAG_MNU_UPDFOL:
            self.result = self.mnu_updfol()
        elif self.result == TAG_MNU_BRWSREN:
            self.result = self.mnu_brwsren()
        elif self.result == TAG_MNU_JOIN:
            self.result = self.mnu_join()
        elif self.result == TAG_MNU_TVSREN:
            self.result = self.mnu_tvsren()
        elif self.result == TAG_MNU_SRCREN:
            self.result = self.mnu_scrren()
        elif self.result == TAG_MNU_REMSRC:
            self.result = self.mnu_remsrc()
        elif self.result == TAG_MNU_UPDMAN:
            self.result = self.mnu_updman()
        elif self.result == TAG_MNU_SHOWALL:
            self.result = self.mnu_showall()
        elif self.result == TAG_MNU_CHKNEW:
            self.result = self.mnu_chknew()
        elif self.result == TAG_MNU_CHKNEWGL:
            self.result = self.mnu_chknewgl()
        elif self.result == TAG_MNU_CONTUPD:
            self.result = self.mnu_chknewgl(True)
        elif self.result == TAG_MNU_DELETE:
            self.result = self.mnu_delete()
        elif self.result == TAG_MNU_RESTORE:
            self.result = self.mnu_restore()
        elif self.result == TAG_MNU_RESTOREALL:
            self.result = self.mnu_restoreall()
        elif self.result == TAG_MNU_RESCAN:
            self.result = self.mnu_rescan()
        elif self.result == TAG_MNU_REBSTL:
            self.result = self.mnu_rebstl()
        elif self.result == TAG_MNU_RAWADD:
            self.result = self.mnu_rawadd()
        elif self.result == TAG_MNU_MOV:
            self.result = self.mnu_mov()
        elif self.result == TAG_MNU_TVS:
            self.result = self.mnu_tvs()
        elif self.result == TAG_MNU_TVSU:
            self.result = self.mnu_tvsu()
        elif self.result == TAG_MNU_TVSSTALN:
            self.result = self.mnu_tvsstaln()
        elif self.result == TAG_MNU_ADVADD:
            self.result = self.mnu_advadd()
        elif self.result == TAG_MNU_OPEN:
            self.result = self.mnu_open()
        elif self.result == TAG_MNU_HELP:
            self.result = self.mnu_help()
        elif self.result == TAG_MNU_SET:
            self.result = self.mnu_set()
        elif self.result == TAG_MNU_VIDLIBU:
            self.result = self.mnu_vidlibu()
        elif self.result == TAG_MNU_VIDLIBCLN:
            self.result = self.mnu_vidlibcln()
        elif self.result == TAG_MNU_RESCANALLS:
            self.result = self.mnu_rescanalls()
        elif self.result == TAG_MNU_RESCANFULL:
            self.result = self.mnu_rescanfull()
        elif self.result == TAG_MNU_PBTYPES:
            self.result = self.mnu_pbtypes()
        elif self.result == TAG_MNU_DBSYNC:
            self.result = self.mnu_dbsync()
        elif self.result == TAG_MNU_DELMOV:
            self.result = self.mnu_delmov()
        elif self.result == TAG_MNU_DELTVS:
            self.result = self.mnu_deltvs()
        elif self.result == TAG_ACT_LPRESET:
            self.result = self.act_lpreset()
        elif self.result == TAG_ACT_SHADOWUPD:
            self.result = self.act_shadowupd()
        elif self.result == TAG_ACT_DONOTHING:
            self.result = self.act_donothing()
        elif self.result == TAG_ACT_CHCOLOR:
            self.result = self.act_chcolor()
        elif self.result == TAG_ACT_RENAMER:
            self.result = self.act_renamer()
        elif self.result == TAG_ACT_BACKUP:
            self.result = self.act_backup()
        elif self.result == TAG_ACT_REMBACK:
            self.result = self.act_remback()
        elif self.result == TAG_ACT_RESTBACK:
            self.result = self.act_restback()
        elif self.result == TAG_ACT_RESETTBU:
            self.result = self.act_resettbu()
        elif self.result == TAG_ACT_AUTOBACKUP:
            self.result = self.act_autobackup()
        elif self.result == TAG_ACT_RESKIN:
            self.result = self.act_reskin()
        elif self.result == TAG_ACT_DBXCONNECT:
            self.result = self.act_DBXConnect()
        elif self.result == TAG_ACT_DBXDISCONNECT:
            self.result = self.act_DBXDisconnect()
        elif self.result == TAG_ACT_SYNC:
            self.result = self.act_sync()
        elif self.result == TAG_ACT_WATCHSYNC:
            self.result = self.act_watchsync()
        elif self.result == TAG_ACT_STOPSRV:
            self.result = self.act_stopsrv()
        elif self.result == TAG_ACT_STARTSRV:
            self.result = self.act_startsrv()
        elif self.result == TAG_ACT_WMARK:
            self.result = self.act_wmark()
        elif self.result == TAG_ACT_PENDING:
            self.result = self.act_pending()
        ## Unknown action guard: an unrecognized action id
        ## (e.g. a stale RunScript param) left result == action forever and
        ## the main loop never reached TAG_MNU_CANCEL.
        if self.result == action and action and self.result not in _mnu_tags:
            self.result = TAG_MNU_CANCEL

        ## Check changes ...
        # A background run defers its scans to the end of the action, so the
        # folders it wrote are scanned once each instead of once per source.
        self.flush_scans()
        self.changer(action, tag=self.result)

    @staticmethod
    def _main_menu_items() -> list:
        # Main-menu content as DATA (not inline in __init__): menu order
        # and visibility are testable, and a second show() loop iteration
        # cannot inherit a mutated list. TagMenue only reads these dicts.
        # Contract keys: 'pos'/'tag' sort+dispatch, 'hideCond' visibility,
        # 'refPage' (camelCase!) reference page. Fresh list per call.
        return [
            # DELMOV last like DELTVS (pos 21): destructive actions stay
            # out of accidental-click reach
            {'pos': 22, 'tag': TAG_MNU_DELMOV,
             'hideCond': {TAG_CND_NOTISMOV}},
            # pos 21 (last content slot): destructive actions stay out of
            # accidental-click reach - was pos 1, reported as inconvenient
            {'pos': 21, 'tag': TAG_MNU_DELTVS,
             # NOTE: no TAG_CON_EXT here - DELMOV is already
             # container-independent, and delete operates on the resolved
             # TVS path + link_table just like SRCMAN which never
             # excluded EXT; hiding delete for plugin-browsed shows stranded
             # added shows with no delete path (screenshots TV_Old).
             # Cross-type is gated for VID/LOCAL only (is_movie is reliable
             # there); EXT items keep both types - the plugin scan cannot
             # tell movies from shows.
             'hideCond': {TAG_CND_NOTFOUND,
                          (TAG_CON_VID, TAG_CND_ISMOV),
                          (TAG_CON_LOCAL, TAG_CND_ISMOV)}},
            {'pos': 3, 'tag': TAG_MNU_MOV,
             'hideCond': {TAG_CON_LOCAL, TAG_CON_VID, TAG_TYP_FOLDER,
                          (TAG_CON_VID, TAG_CND_NOTISMOV),
                          (TAG_CON_LOCAL, TAG_CND_NOTISMOV)}},
            {'pos': 2, 'tag': TAG_MNU_TVS,
             'hideCond': {TAG_CON_LOCAL, TAG_CON_VID, TAG_CND_LISTEMPTY, TAG_CND_OLDSRC,
                          (TAG_CON_VID, TAG_CND_ISMOV),
                          (TAG_CON_LOCAL, TAG_CND_ISMOV)}},
            {'pos': 4, 'tag': TAG_MNU_TVSSTALN,
             'hideCond': {TAG_CON_LOCAL, TAG_CON_VID, TAG_CND_LISTEMPTY, TAG_CND_NEWSRC,
                          (TAG_CON_VID, TAG_CND_ISMOV),
                          (TAG_CON_LOCAL, TAG_CND_ISMOV)}},
            {'pos': 5, 'tag': TAG_MNU_RAWADD,
             'hideCond': {TAG_CON_LOCAL, TAG_CON_VID}},
            {'pos': 6, 'tag': TAG_MNU_TVSU,
             'hideCond': {TAG_CON_LOCAL, TAG_CON_VID, TAG_CND_LISTEMPTY, TAG_CND_NEWSRC,
                          (TAG_CON_VID, TAG_CND_ISMOV),
                          (TAG_CON_LOCAL, TAG_CND_ISMOV)}},
            {'pos': 7, 'tag': TAG_MNU_ADDFOL,
             'hideCond': {TAG_CON_LOCAL, TAG_CON_VID, TAG_CND_OLDFRC,
                          (TAG_CON_VID, TAG_CND_ISMOV),
                          (TAG_CON_LOCAL, TAG_CND_ISMOV)}},
            {'pos': 8, 'tag': TAG_MNU_UPDFOL,
             'hideCond': {TAG_CON_LOCAL, TAG_CON_VID, TAG_CND_NEWFRC,
                          (TAG_CON_VID, TAG_CND_ISMOV),
                          (TAG_CON_LOCAL, TAG_CND_ISMOV)}},
            {'pos': 19, 'tag': TAG_MNU_CONTUPD,
             'hideCond': {TAG_CND_NOUPDPRC}},
            {'pos': 9, 'tag': TAG_MNU_OPEN,
             'hideCond': {TAG_CND_NOTFOUND}},
            {'pos': 10, 'tag': TAG_MNU_CHKNEW,
             'hideCond': {TAG_CND_NOTFOUND}},
            {'pos': 15, 'tag': TAG_MNU_CHKNEWGL,
             'hideCond': {}},
            {'pos': 20, 'tag': TAG_MNU_CONTUPD,
             'hideCond': {TAG_CND_UPDPRC, TAG_CND_NOGL}},
            {'pos': 16, 'tag': TAG_MNU_VIDLIBU,
             'hideCond': {TAG_CND_NOUPD}},
            {'pos': 17, 'tag': TAG_MNU_VIDLIBCLN,
             'hideCond': {TAG_CND_NOUPD}},
            {'pos': 11, 'tag': TAG_MNU_SRCMAN,
             # all SRCMAN sub-items are hidden at NOTFOUND (they operate on
             # the current show), so the entry itself is dead there - hide it
             # in every container, not just VID/LOCAL
             'hideCond': {TAG_CND_NOTFOUND,
                          (TAG_CON_LOCAL, TAG_CND_NOTFOUND),
                          (TAG_CON_VID, TAG_CND_NOTFOUND)}},
            {'pos': 12, 'tag': TAG_MNU_UPDMAN,
             'hideCond': {}},
            {'pos': 13, 'tag': TAG_MNU_TVSMAN,
             'hideCond': {TAG_CND_ISMOV}},
            {'pos': 14, 'tag': TAG_MNU_PBTYPES,
             # container-independent global players-table UI (same
             # reasoning as DELTVS above) - never had a container guard
             # except the stray EXT one
             'hideCond': {}},
            {'pos': 18, 'tag': TAG_MNU_DBSYNC,
             'hideCond': {TAG_CND_DBXNOAUTH}},
            {'pos': 1, 'tag': TAG_MNU_HELP,
             'hideCond': {}, 'refPage': addon.SETPAGE - 1},
            {'pos': 2, 'tag': TAG_MNU_SET,
             'hideCond': {}, 'refPage': addon.SETPAGE - 1},
        ]

    def __init__(self, action=Empty, import_li=Empty, load_li=Empty) -> None:
        self.background = is_background()
        self.read_only = False
        # signal for srv.CAction - False on early returns (lock
        # taken / lib missing), True once the run actually started; CAction
        # must not reset its timer when the work did not happen
        PlgMain.last_run = False
        PlgMain.last_lock_owned = False
        ## Check and lock ...
        if not self.started(action):
            return
        if not self.check_exilib(action):
            # early return must release the lock taken by started()
            # above, otherwise a bad libpath leaves "Locked" for later runs
            self.started(action, lock=False)
            return
        if not self.read_only:
            # fset is a library file: a read-only run must not rewrite it
            check_lib_folders(False)

        CTVS.BGPROCESS = addon.BGUPD
        # LI is the repositories.li2 star-import shim - assigning
        # LI.DETVIDEXT would set an attribute on the shim module while
        # isFolder() reads the global inside models.li2_ (silently dead
        # setting). Set the real module's global instead.
        LI2M.DETVIDEXT = addon.DETVIDEXT

        ## Define empty objects ...
        self.link_table = None
        self.items = None
        self.TVS = None
        self.src = None

        self.f_list_upd = []
        self.s_list_upd = []
        self.re_errors = []

        self.forcetvstitle = False

        ## Set defaults ...
        if import_li:
            self.import_li(import_li)
        elif load_li:
            self.load_li(load_li)
        else:
            self.set_li()

        self.set_link_table()
        self.set_file(True if not action else False)
        self.set_tvs(self.path, self.is_found)

        self.dbx = self.dbx_sync_init()
        self.use_changer = False
        self.sync_alred = False
        # Marks of a previous run are not this run's work: a folder written
        # before this run was already scanned by that run.
        self._scan_pending = []
        clear_library_writes()
        PlgMain.last_run = True  # the run actually started

        self.result = Empty
        self.page_num = 0
        self.tvsm_page = 0
        self.srcm_page = 0

        ## Start main menue process ...
        while self.result != TAG_MNU_CANCEL: self.do_action(action)

        # A background run defers its scans to the end, so the folders it wrote
        # are scanned once each instead of once per source.
        self.flush_scans()

        ## Unlock ...
        self.started(action, lock=False)

        ## Delete all objects ...
        # do not remove - TestInitLifecycle pins attribute absence post-run
        del self.srcm_menue, self.tvsm_menue, self.main_menue
        del self.src, self.items, self.TVS, self.link_table

    def dbx_sync_init(self) -> sync.DbxSync:
        ## Lazy import: pulls the sync subsystem (GUI/progress/Dropbox)
        ## only when the main menu is actually built; skipped entirely
        ## on play/noaction paths
        from resources.lib.services import sync
        if self.background:
            return sync.DbxSync(background=True)
        return sync.DbxSync()

    def mnu_addfol(self) -> int:
        rd = TAG_MNU_SRCMAN

        tvs_names, tvs_paths = get_all_tvs()
        new_path = sub_menue(
            tvs_names, tvs_paths, cancel_val=Empty,
            default=DOS.unsl(self.TVS.lib_path),
            title=tit_name(TAG_MNU_ADDFOL, self.TVS.lib_name))

        if not new_path: return rd

        self.set_tvs(new_path, True)
        if not errord(add_fol_src(self.items, self.TVS), TAG_ERR_OK_ADDFOL, norm_name(self.TVS.lib_name)):
            if self.link_table.add(self.TVS.lib_path, self.items.vid_c_path) == -1:
                errord(TAG_ERR_LIBACT, Empty, norm_name(self.TVS.lib_name))
            else:
                self.use_changer = True

        return rd

    def mnu_updfol(self) -> int:
        rd = TAG_MNU_CANCEL

        if not errord(upd_fol_src(self.items, self.TVS), TAG_ERR_OK_UPDFOL, norm_name(self.TVS.lib_name)):
            self.use_changer = True

        return rd

    def mnu_brwsren(self) -> int | None:
        rd = TAG_MNU_BRWSREN

        srccl = self.src.clone(nofrc=True)

        mdefault = srccl.getlinkidx(self.items.vid_c_path)
        srccl(sub_menue(
            srccl.remnames, srccl.idxs, cancel_val=-1,
            default=mdefault, defidx=0,
            title=tit_name(TAG_MNU_BRWSREN, self.TVS.lib_name)))

        if not srccl.isidx: return TAG_MNU_SRCMAN

        while True:
            epsnames, epslinks = self.TVS.get_eps_names_and_links_forsrc(srccl.link)
            valnames = [itm for itm in epsnames]

            oldname = sub_menue(
                epsnames, valnames, cancel_val=Empty,
                title=tl(TAG_TTL_BRWSREN) % (
                    tla(TAG_MNU_BRWSREN),
                    norm_name(self.TVS.lib_name),
                    srccl.name))

            if not oldname: return rd

            scr_id = self.TVS.get_src_id(srccl.link)

            typ = sub_menue([TAG_DLG_RENM, TAG_DLG_PBTREM], cancel_val=Empty, title=oldname)

            if not typ:
                return rd
            changed = False
            if typ == TAG_DLG_PBTREM:
                changed = not errord(remove_eps(self.TVS, scr_id, oldname), TAG_ERR_OK_EPSREM, norm_name(self.TVS.lib_name), oldname)

            elif typ == TAG_DLG_RENM:
                new_name = GUI.dlg_in(tl(TAG_TTL_BRWSRENEP), oldname)

                if not new_name: return rd
                if oldname != new_name:
                    prefix = TAG_PAR_CALLURLTMPL % (addon.id, TAG_TYP_TVS, TAG_PAR_REPFN) if addon.CALLURL else Empty
                    changed = not errord(
                        ren_eps(self.TVS, scr_id, new_name, oldname, prefix),
                        TAG_ERR_OK_BRWSREN,
                        norm_name(self.TVS.lib_name))

            if changed and VideoLib().remove_episode(self.TVS.lib_path, DOS.join(self.TVS.lib_path, oldname + '.strm')):
                self.lib_update(path=self.TVS.lib_path)
                self.use_changer = True


    def mnu_rebstl(self) -> int:
        rd = TAG_MNU_TVSMAN

        if not errord(rebuild_link_table(), TAG_ERR_OK_REBSTL):
            self.use_changer = True

        return rd

    def mnu_join(self) -> int:
        rd = TAG_MNU_TVSMAN

        tvs_names, tvs_paths = get_all_tvs()
        tvs_names2 = [itm for itm in tvs_names]
        tvs_paths2 = [itm for itm in tvs_paths]
        join_paths = sub_menue(
            tvs_names, tvs_paths, cancel_val=Empty,
            cancel_name=TAG_MNU_OK, multi_sel=True,
            sel_markm=tl(TAG_MNU_SMM),
            default=DOS.unsl(self.TVS.lib_path),
            title=tit_name(TAG_MNU_JOIN))

        if not join_paths: return rd  # cancel stays silent (mnu_rawadd pattern)
        if len(join_paths) < 2: errord(TAG_ERR_NOTOJOIN, Empty); return rd

        if not confirm(TAG_MNU_JOIN): return rd

        tvs_names2.insert(0, tl(TAG_MNU_NEW))
        tvs_paths2.insert(0, TAG_MNU_NEW)
        main_paths = sub_menue(
            tvs_names2, tvs_paths2, cancel_val=Empty,
            default=DOS.unsl(self.TVS.lib_path),
            defidx=1, title=tit_name(TAG_TTL_CHSNAME))

        if not main_paths:
            return rd
        elif main_paths == TAG_MNU_NEW:
            new_name = GUI.dlg_in(tl(TAG_TTL_ENTNAME))
            if not new_name:
                return rd
        else:
            new_name = Empty

        errn, path, name = join_tvs(join_paths, main_paths, new_name, self.link_table)

        if not errord(errn, TAG_ERR_OK_JOIN, norm_name(name)):
            self.set_tvs(path, True)
            self.lib_clean()
            self.lib_update(path=LIB.tvsf)
            self.use_changer = True

        return rd

    def mnu_tvsren(self) -> int:
        rd = TAG_MNU_TVSMAN

        tvs_names, tvs_paths = get_all_tvs()
        new_path = sub_menue(
            tvs_names, tvs_paths, cancel_val=Empty,
            default=DOS.unsl(self.TVS.lib_path),
            title=tit_name(TAG_MNU_TVSREN))

        if not new_path:
            return rd

        self.set_tvs(new_path, True)
        old_name = self.TVS.lib_name
        new_name = GUI.dlg_in(tl(TAG_MNU_TVSREN), old_name)

        if not new_name: return rd
        prefix = TAG_PAR_CALLURLTMPL % (addon.id, TAG_TYP_TVS, TAG_PAR_REPFN) if addon.CALLURL else Empty
        if not errord(rename_tvs(new_name, self.TVS, prefix), TAG_ERR_OK_TVSREN, norm_name(old_name)):
            if self.link_table.chpath(new_path, self.TVS.lib_path) == -1:
                errord(TAG_ERR_LIBACT, Empty, norm_name(old_name))
                return rd
            if not VideoLib().remove_tvs(new_path): self.lib_clean()
            self.lib_update(path=LIB.tvsf)
            self.use_changer = True
            return TAG_MNU_TVSREN

        return rd

    def mnu_scrren(self) -> int:
        rd = TAG_MNU_SRCMAN

        mdefault = self.src.getlinkidx(self.items.vid_c_path)
        mdefidx = self.src.frclen if mdefault >= self.src.frclen else 0
        self.src(sub_menue(
            self.src.remnames, self.src.idxs,
            cancel_val=-1, default=mdefault,
            defidx=mdefidx,
            title=tit_name(TAG_MNU_SRCREN, self.TVS.lib_name)))

        if not self.src.isidx: return rd

        old_name = self.src.name
        new_name = GUI.dlg_in(tl(TAG_MNU_SRCREN), old_name)

        if not new_name: return rd

        if not errord(
                rename_src(old_name, new_name, self.src.isf, self.TVS),
                TAG_ERR_OK_SRCREN,
                norm_name(self.TVS.lib_name)):
            self.use_changer = True
            return TAG_MNU_SRCREN

        return rd

    def mnu_remsrc(self) -> int:
        rd = TAG_MNU_SRCMAN

        mdefault = self.src.getlinkidx(self.items.vid_c_path)
        mdefidx = self.src.frclen if mdefault >= self.src.frclen else 0
        self.src(sub_menue(
            self.src.remnames, self.src.idxs,
            cancel_val=-1, default=mdefault,
            defidx=mdefidx,
            title=tit_name(TAG_MNU_REMSRC, self.TVS.lib_name)))

        if not self.src.isidx: return rd

        if not confirm(TAG_MNU_REMSRC, norm_name(self.TVS.lib_name), self.src.name): return rd

        prefix = TAG_PAR_CALLURLTMPL % (addon.id, TAG_TYP_TVS, TAG_PAR_REPFN) if addon.CALLURL else Empty
        tvs_name = norm_name(self.TVS.lib_name)
        src_name = norm_name(self.src.name)
        # Count the real work BEFORE the bar is opened: the .strm files of
        # this source, the episodes the library still holds and the pack
        # rewrite.  A fixed two-step bar looked stuck at 50% while a big
        # season was being removed.
        file_count = 0
        if not self.src.isf:
            try:
                eps_names, _ = self.TVS.get_eps_names_and_links_forsrc(self.src.link)
                file_count = len(eps_names)
            except Exception:
                file_count = 0
        try:
            db_count = int(self.TVS.get_eps_count())
        except (AttributeError, TypeError, ValueError):
            db_count = 0
        if db_count < 0:
            db_count = 0
        # The removal takes a while (the .strm files go, the pack is
        # rewritten, the library is updated).  The bar is throttled: a step
        # on every deleted file redraws the home screen and the tiles
        # blink for the whole run.
        progress = CProgress(max(1, file_count + db_count + 1), bg=False,
                             throttle=True)
        progress.show(tla(TAG_MNU_REMSRC), src_name)
        link_error = False
        no_clean = True
        self.TVS._file_progress = lambda name: progress.step(norm_name(name))
        try:
            result = remove_src(self.src.link, self.src.isf, self.TVS, prefix)
            if result == TAG_ERR_OK:
                progress.step(src_name)
                if self.link_table.remove(self.src.link) == -1:
                    link_error = True
                else:
                    no_clean = VideoLib().eviscerate_tvs(
                        self.TVS.lib_path,
                        on_step=lambda: progress.step(src_name))
        finally:
            try:
                del self.TVS._file_progress
            except AttributeError:
                pass
            del progress
        if result == TAG_ERR_OK and not link_error:
            # Ask for the clean BEFORE opening the next progress and run the
            # clean without asking again: a modal bar over the confirmation
            # would never be answered and the script would wait forever.
            do_clean = not no_clean and GUI.dlg_yn(tl(TAG_CFR_CLEANVL))
            steps = 2 if do_clean else 1
            progress = CProgress(steps, bg=False, throttle=True)
            progress.show(tla(TAG_MNU_REMSRC), src_name)
            try:
                if do_clean:
                    self.lib_clean(ask=False)
                    progress.step(src_name)
                self.lib_update(path=LIB.tvsf)
                progress.step(src_name)
            finally:
                del progress
            self.use_changer = True
        if not errord(
                result,
                TAG_ERR_OK_REMSRC,
                tvs_name,
                src_name):
            if link_error:
                errord(TAG_ERR_LIBACT, Empty, tvs_name)
                return rd

        return rd

    def mnu_updman(self) -> int:
        rd = TAG_MNU_BACKMAIN

        exclude_addon = True

        if self.is_found:
            vrnts = [TAG_DLG_CURRTVS, TAG_TTL_EXITVS, TAG_DLG_EXCLADDON]
        else:
            vrnts = [TAG_TTL_EXITVS, TAG_DLG_EXCLADDON]

        result = sub_menue(
            vrnts, cancel_val=-1,
            cancel_name=TAG_MNU_CANCEL,
            title=de(tit_name(TAG_MNU_UPDMAN, self.TVS.lib_name)))
        if result == -1:
            return rd
        elif result == TAG_TTL_EXITVS:
            if self.mnu_showall() == TAG_MNU_TVSMAN: return rd
            result = TAG_DLG_CURRTVS

        if result == TAG_DLG_CURRTVS:
            exclude_addon = False
            src_def, frc_def = self.TVS.get_upd()
            mdefault = self.src.getlinkidx(self.items.vid_c_path)
            mdefidx = self.src.frclen if mdefault >= self.src.frclen else 0
            self.src(sub_menue(
                self.src.remnames, self.src.idxs,
                cancel_val=-1, cancel_name=TAG_MNU_OK,
                multi_sel=True, default=mdefault,
                sel_markm=tl(TAG_MNU_SM),
                multi_sel_def_list=self.src.getidxs(frc_def + src_def),
                defidx=mdefidx,
                title=de(tit_name(TAG_MNU_UPDMAN, self.TVS.lib_name))))
            if not errord(
                    set_upd_src(self.src.fnames, self.src.snames, self.TVS),
                    TAG_ERR_OK_SETUPD,
                    norm_name(self.TVS.lib_name)):
                self.use_changer = True

        if exclude_addon:
            plugs = get_tvs_plugs()
            plugs_nemes = [prefix_to_name(plg) for plg in plugs]

            plugin = sub_menue(plugs_nemes, plugs, cancel_val=-1, title=tla(TAG_DLG_EXCLADDON))

            if plugin == -1 or not GUI.dlg_yn(
                    tl(TAG_CFR_EXCLPLUG) % (prefix_to_name(plugin)),
                    title=tla(TAG_DLG_EXCLADDON)):
                return rd

            if not errord(exclude_upd_plug(plugin), TAG_ERR_OK_EXCLUPLUG):
                self.set_tvs(self.TVS.lib_path, self.is_found)
                self.use_changer = True

        return rd

    def mnu_showall(self) -> str:
        rd = TAG_MNU_TVSMAN

        tvs_names, tvs_paths = get_all_tvs()

        if not tvs_names: return rd

        new_path = sub_menue(
            tvs_names, tvs_paths, cancel_val=Empty,
            default=DOS.unsl(self.TVS.lib_path),
            title=tit_name(TAG_TTL_EXITVS))

        if not new_path: return rd

        self.set_tvs(new_path, True)
        self.page_num = 0
        self.forcetvstitle = True

        return Empty

    def mnu_chknew(self, globalupd=False, silent=False, shadsl=False) -> int:
        if addon.AUTOUPDSRC and addon.SILENTUPD and not globalupd:
            while True:
                result = self._mnu_chknew()
                if result != TAG_MNU_CHKNEW: return result

        else:
            return self._mnu_chknew(
                exsilent=silent,
                exshadu=True if globalupd and addon.AUTOUPDALL else shadsl,
                shadow=shadsl)

    def _report_empty_sources(self) -> None:
        """Tell the user about the sources that answered with nothing.

        The provider may have dropped the series, or it may be
        unreachable right now.  Nothing is marked and nothing is skipped
        - the next check asks again.

        The check the user starts himself always shows the whole list:
        he wants to know which series and which season are affected.  A
        background run only announces what is NEW - the service runs
        every few minutes, and the same broken source would shout every
        time.  A source that answers again is forgotten, so its next
        failure is announced anew.
        """
        empty = getattr(self, 'empty_sources', None)
        if not empty:
            return
        tvs = getattr(self, 'TVS', None)
        ok = getattr(tvs, 'ok_sources', None)
        if not isinstance(ok, (list, tuple)):
            ok = []
        lib_name = getattr(tvs, 'lib_name', Empty)
        for name, link in ok:
            self._forget_empty_told(f'{norm_name(lib_name)}|{norm_name(name)}'
                                    f'|{link}')

        if getattr(self, 'background', False):
            told = self._load_empty_told()
            fresh = []
            for show, name, link, reason in empty:
                key = f'{norm_name(show)}|{norm_name(name)}|{link}'
                if key in told:
                    continue
                told.add(key)
                fresh.append(f'{norm_name(show)} - {norm_name(name)}')
            self._save_empty_told(told)
            if not fresh:
                return
            if len(fresh) > TAG_PAR_SRCMISSING_MAX:
                fresh = fresh[:TAG_PAR_SRCMISSING_MAX] + ['...']
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}] the report about the silent sources '
                f'is shown: {len(fresh)} lines', xbmc.LOGINFO,
            )
            # a modal dialog would block the service - a toast does not,
            # and the user still learns that a source fell silent
            GUI.msg(tl(TAG_ERR_SRCMISSING), NewLine.join(fresh))
            return

        # the check the user started: the whole list, every source
        fresh = []
        stale = False
        for show, name, link, reason in empty:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}] source [{name}] of [{show}] answered '
                f'nothing ({reason}): [{link}]', xbmc.LOGWARNING,
            )
            fresh.append(f'{norm_name(show)} - {norm_name(name)}')
            if self._stale_link_hint(show, link):
                stale = True
        if len(fresh) > TAG_PAR_SRCMISSING_MAX:
            # the message box holds about five lines; a longer list used
            # to be cut to three entries and "...".  The scrollable list
            # dialog shows every source instead.
            lines = list(fresh)
            if stale:
                lines.append(tl(TAG_DLG_SRCSTALE))
            lines.append(tl(TAG_ERR_SRCMISSING2))
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}] the report about the silent sources '
                f'is shown: {len(fresh)} sources', xbmc.LOGINFO,
            )
            sub_menue(
                lines, list(range(len(lines))),
                cancel_val=-1, cancel_name=TAG_MNU_OK,
                title=tl(TAG_ERR_SRCMISSING),
            )
            return

        if stale:
            # the hint goes to the end, once: as a part of every line it
            # doubled the length of the list and the list was cut off
            fresh.append(tl(TAG_DLG_SRCSTALE))
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}] the report about the silent sources is '
            f'shown: {len(fresh)} lines', xbmc.LOGINFO,
        )
        errord(TAG_ERR_SRCMISSING, Empty, Empty, NewLine.join(fresh))

    def _stale_link_hint(self, show: str, link: str) -> str:
        """A hint that the link of the source may be an old one.

        When the show has another source, the series itself is there -
        only this link fell silent.  That is the picture of a source
        whose link the provider has changed: the source has to be
        created anew.  The hint is generic, no provider is known here.
        """
        tvs = getattr(self, 'TVS', None)
        if tvs is None:
            return Empty
        name = norm_name(show)
        if norm_name(getattr(tvs, 'lib_name', Empty)) != name:
            return Empty
        sources = getattr(tvs, '_sources', None)
        if not isinstance(sources, (list, tuple)):
            return Empty
        others = [src for src in sources
                  if isinstance(src, dict) and src.get('src_link') != link]
        if not others:
            return Empty
        return ' (' + tl(TAG_DLG_SRCSTALE) + ')'

    def _forget_empty_told(self, key: str) -> None:
        """Forget a source that answers again."""
        told = self._load_empty_told()
        if key in told:
            told.discard(key)
            self._save_empty_told(told)

    def _load_empty_told(self) -> set:
        """The sources that were reported already."""
        try:
            data = DOS.file(TAG_PAR_EMPTY_TOLD, addon.profile, f_type=FRead)
        except Exception:
            return set()
        if not isinstance(data, str):
            return set()
        return {line for line in data.split('\n') if line.strip()}

    def _save_empty_told(self, told: set) -> None:
        try:
            DOS.file(TAG_PAR_EMPTY_TOLD, addon.profile,
                     '\n'.join(sorted(told)), FWrite, True)
        except Exception as error:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}] the list of the reported sources was '
                f'not saved: [{error}]', xbmc.LOGWARNING,
            )

    def _mnu_chknew(self, exsilent=False, exshadu=False, shadow=False) -> int:
        rd = TAG_MNU_CANCEL

        self.chkfull = False
        if updnow(False) == TAG_ERR_LIBACT:
            errord(TAG_ERR_LIBACT, Empty)
            return TAG_ERR_LIBACT

        if not hasattr(self, 'usrc'):
            self.usrc = CSRC(*self.TVS.check_new_eps(tit_name(TAG_TTL_CHKUPD, self.TVS.lib_name)))
            # the sources that answered nothing - the provider may have
            # dropped the series, or it may be unreachable right now.  The
            # user is told; nothing is marked and nothing is skipped.
            self.empty_sources = [
                (self.TVS.lib_name, name, link, reason)
                for name, link, reason
                in (getattr(self.TVS, 'empty_sources', None) or ())
            ]
            self._report_empty_sources()

        if not self.usrc.idxs:
            errord(TAG_ERR_OK, TAG_ERR_OK_CHKNEW,
                   norm_name(self.TVS.lib_name))
            del self.usrc
            return rd

        remnames = [itm for itm in self.usrc.remnames]
        idxs = [itm for itm in self.usrc.idxs]

        nosilent = True if not exsilent and not self.usrc.srccount() else False
        allowmnu = True if not addon.AUTOUPDSRC and not exshadu else False
        if allowmnu or nosilent or not addon.SILENTUPD:
            mdefault = self.usrc.getlinkidx(self.items.vid_c_path)
            mdefidx = self.usrc.frclen if mdefault >= self.usrc.frclen else 0
            self.usrc(sub_menue(
                remnames, idxs, cancel_val=-1,
                default=mdefault, defidx=mdefidx,
                title=tit_name(TAG_TTL_NEWEPS, self.TVS.lib_name)))

            if not self.usrc.isidx: del self.usrc; return rd

        else:
            if not self.usrc.nextsidx():
                del self.usrc
                return rd

        if not addon.SILENTUPD:
            if not self._jump_to(self.usrc.link):
                errord(TAG_ERR_DEDLINK)
                self.usrc.exclude(self.usrc.link)
                return TAG_MNU_CHKNEW

            self.set_li()

            if self.usrc.isf:
                if updnow(True) == TAG_ERR_LIBACT:
                    errord(TAG_ERR_LIBACT, Empty)
                    return TAG_ERR_LIBACT
                return rd
            else:
                self.TVS.os_getraw()
                if self.usrc.link not in self.TVS.get_raw_link_list():
                    update_result = self.mnu_tvsu(False)
                else:
                    update_result = self.mnu_rawadd(True)
                if update_result != TAG_MNU_CANCEL:
                    self.back()
                    return update_result

            self.back()

        else:
            self.set_li(self.usrc.link, self.usrc.name)
            if self.usrc.isf:
                # a slow server may just be late - retry the link a few
                # times before declaring it dead and moving to the next source
                for _ in range(TAG_PAR_LNKRETRY):
                    if self._jump_to(self.usrc.link, GO_TARGET_GRACE): break
                else:
                    errord(TAG_ERR_DEDLINK)
                    self.usrc.exclude(self.usrc.link)
                    return TAG_MNU_CHKNEW
                if updnow(True) == TAG_ERR_LIBACT:
                    errord(TAG_ERR_LIBACT, Empty)
                    return TAG_ERR_LIBACT
                return rd

            self.TVS.os_getraw()
            if self.usrc.link not in self.TVS.get_raw_link_list():
                update_result = self.mnu_tvsu(False)
            elif not (addon.NOREPRAWAUTO and shadow):
                update_result = self.mnu_rawadd(True)
            else:
                update_result = TAG_MNU_CANCEL
            if update_result != TAG_MNU_CANCEL:
                return update_result

        self.set_li()

        self.usrc.exclude(self.usrc.link)

        if self.usrc.idxs: return TAG_MNU_CHKNEW

        del self.usrc

        self.lib_update(path=self.TVS.lib_path)
        self.use_changer = True
        self.chkfull = True

        return rd

    def act_shadowupd(self) -> int:
        result = self.mnu_chknewgl(shadow=addon.NOREPAUTO, shadu=True)
        if result not in (TAG_MNU_CANCEL, TAG_ERR_LIBACT) and addon.NOREPAUTO and self.f_list_upd:
            errord(TAG_ERR_OK, TAG_ERR_OK_NEWFRC)
        return TAG_MNU_CANCEL

    def mnu_chknewgl(self, updreload=False, shadow=False, shadu=False) -> int:
        if updnow(False) == TAG_ERR_LIBACT:
            errord(TAG_ERR_LIBACT, Empty)
            return TAG_ERR_LIBACT
        if updreload:
            try:
                self.s_list_upd, self.f_list_upd = load_tvs_upd(strict=True)
            except persistence.PersistenceFormatError:
                errord(TAG_ERR_LIBACT, Empty)
                return TAG_ERR_LIBACT
        resgl = self._mnu_chknewgl(updreload, shadow, shadu)
        if self.s_list_upd or self.f_list_upd:
            persist_result = save_tvs_upd(self.s_list_upd, self.f_list_upd)
        else:
            persist_result = clear_tvs_upd()
        if persist_result == TAG_ERR_LIBACT:
            errord(TAG_ERR_LIBACT, Empty)
            return TAG_ERR_LIBACT

        if not updreload and not shadu: EmgrControl().set_laactt(TAG_ACT_SHADOWUPD)

        return resgl

    def _mnu_chknewgl(self, updreload=False, shadow=False, shadu=False) -> int:
        rd = TAG_MNU_CANCEL

        au_finish = False if (addon.AUTOUPDALL or shadu) and addon.SILENTUPD else True

        if not updreload:
            self.empty_sources = []
            self.s_list_upd, self.f_list_upd = global_update_check(
                shadbg=shadu, empty_out=self.empty_sources)
            self._report_empty_sources()

        while True:
            if not self.s_list_upd and not self.f_list_upd: errord(TAG_ERR_OK, TAG_ERR_OK_CHKNEW); return rd

            tvs_names = (
                [tl(TAG_MNU_SRE) + norm_name(itm['name']) for itm in self.f_list_upd]
                + [norm_name(itm['name']) for itm in self.s_list_upd]
            )
            tvs_vals = range(len(tvs_names))

            if (not addon.AUTOUPDALL and not shadu) or not addon.SILENTUPD or au_finish:
                result = sub_menue(tvs_names, tvs_vals, cancel_val=-1, title=tit_name(TAG_MNU_CHKNEWGL))
            else:
                if self.s_list_upd:
                    result = len(self.f_list_upd)
                elif shadow:
                    return rd
                else:
                    au_finish = True
                    continue

            if result == -1: return rd

            if result < len(self.f_list_upd):
                idx = result
                self.set_tvs(self.f_list_upd[idx]['path'], True)
                name = self.f_list_upd[idx]['name']
            else:
                idx = result - len(self.f_list_upd)
                self.set_tvs(self.s_list_upd[idx]['path'], True)
                name = self.s_list_upd[idx]['name']

            flst = [[], []]
            for itm in self.f_list_upd:
                if itm['name'] == name: flst = [itm['ups'][0], itm['ups'][1]]; break

            slst = [[], []]
            for itm in self.s_list_upd:
                if itm['name'] == name: slst = [itm['ups'][0], itm['ups'][1]]; break

            lst = slst + flst
            self.usrc = CSRC(*lst)
            del flst, slst, lst

            while True:
                glsilent = True if (addon.AUTOUPDALL or shadu) and addon.SILENTUPD and not au_finish else False
                upres = self.mnu_chknew(globalupd=True, silent=glsilent, shadsl=shadu)

                if upres == TAG_ERR_LIBACT:
                    return upres

                idxf = -1
                idxs = -1
                for i, itm in enumerate(self.f_list_upd):
                    if itm['name'] == name: idxf = i; break
                for i, itm in enumerate(self.s_list_upd):
                    if itm['name'] == name: idxs = i; break

                # -1 means "not found" and must not index: f_list_upd[-1]
                # is the LAST entry, another show's pending update
                if idxf > -1:
                    try:
                        self.f_list_upd[idxf]['ups'] = self.usrc.getfrc()
                    except AttributeError:
                        # zero the ups only when usrc was fully
                        # consumed (chkfull); otherwise keep the pending data
                        if self.chkfull:
                            self.f_list_upd[idxf]['ups'] = [[], []]
                    except (KeyError, IndexError, TypeError):
                        pass  # item may be missing from update lists
                if idxs > -1:
                    try:
                        self.s_list_upd[idxs]['ups'] = self.usrc.getsrc()
                    except AttributeError:
                        if self.chkfull:
                            self.s_list_upd[idxs]['ups'] = [[], []]
                    except (KeyError, IndexError, TypeError):
                        pass  # item may be missing from update lists

                if idxf > -1 and (not self.f_list_upd[idxf]['ups'][0] or self.chkfull): self.f_list_upd.pop(idxf)
                if idxs > -1 and (not self.s_list_upd[idxs]['ups'][0] or self.chkfull): self.s_list_upd.pop(idxs)

                if upres == TAG_MNU_BACKMAIN: break
                if upres == TAG_MNU_CANCEL:
                    if is_upd_now():
                        return rd
                    else:
                        break

            del tvs_names, tvs_vals
            if not self.s_list_upd and not self.f_list_upd: break

        return rd

    def mnu_delete(self) -> int:
        rd = TAG_MNU_TVSMAN

        tvs_names, tvs_paths = get_all_tvs()
        new_path = sub_menue(
            tvs_names, tvs_paths, cancel_val=Empty,
            default=DOS.unsl(self.TVS.lib_path),
            title=tit_name(TAG_MNU_DELETE)
        )

        if not new_path: return rd

        if not confirm(TAG_MNU_DELETE, norm_target_name(new_path)): return rd

        self.set_tvs(new_path, True)
        # the name of the series is taken BEFORE the deletion - afterwards
        # it is gone and the message would carry the name of the addon
        tvs_name = norm_name(self.TVS.lib_name)
        # count the files of the whole show first; the old three-step bar
        # was pinned while a folder with hundreds of episodes was removed
        try:
            file_count = sum(1 for _ in DOS.scan_walk(self.TVS.lib_path))
        except Exception:
            file_count = 0
        # the same as with the removal of a source: the work takes a
        # while, and the bar is throttled so the home tiles do not blink
        # on every deleted file
        progress = CProgress(max(1, file_count + 3), bg=False,
                             throttle=True)
        progress.show(tla(TAG_MNU_DELETE), tvs_name)
        link_error = False
        no_clean = True
        try:
            result = delete_tvs(
                self.TVS,
                on_file=lambda name: progress.step(norm_name(name)))
            if result == TAG_ERR_OK:
                progress.step(tvs_name)
                no_clean = VideoLib().remove_tvs(self.TVS.lib_path)
                progress.step(tvs_name)
                if self.link_table.exclude(self.TVS.lib_path) == -1:
                    link_error = True
                progress.step(tvs_name)
        finally:
            del progress
        if result == TAG_ERR_OK and not link_error:
            self.set_file()
            self.set_tvs(self.path, self.is_found)
            self.page_num = 0
            # Ask for the clean BEFORE opening the next progress and run the
            # clean without asking again: a modal bar over the confirmation
            # would never be answered and the script would wait forever.
            if not no_clean and GUI.dlg_yn(tl(TAG_CFR_CLEANVL)):
                progress = CProgress(1, bg=False, throttle=True)
                progress.show(tla(TAG_MNU_DELETE), tvs_name)
                try:
                    self.lib_clean(ask=False)
                    progress.step(tvs_name)
                finally:
                    del progress
            self.use_changer = True
        if result == TAG_ERR_OK:
            if link_error:
                errord(TAG_ERR_LIBACT, Empty, tvs_name)
                return rd
            # the name of the series goes INTO the message - the same
            # way the name of a deleted movie does
            text = tl(TAG_ERR_OK_DELETE)
            if '%s' in text: text = text % tvs_name
            GUI.msg(text)
        else:
            errord(result, Empty, tvs_name)

        return rd

    def mnu_restoreall(self) -> int:
        rd = TAG_MNU_TVSMAN

        if not confirm(TAG_MNU_RESTOREALL): return rd

        prefix = TAG_PAR_CALLURLTMPL % (addon.id, TAG_TYP_TVS, TAG_PAR_REPFN) if addon.CALLURL else Empty
        if not errord(restore_all_tvs(prefix), TAG_ERR_OK_RESTOREALL):
            self.lib_clean()
            self.lib_update()
            self.use_changer = True

        return rd

    def mnu_restore(self) -> int:
        rd = TAG_MNU_TVSMAN

        tvs_names, tvs_paths = get_all_tvs()
        new_path = sub_menue(
            tvs_names, tvs_paths, cancel_val=Empty,
            default=DOS.unsl(self.TVS.lib_path),
            title=tit_name(TAG_MNU_RESTORE)
        )

        if not new_path: return rd

        if not confirm(TAG_MNU_RESTORE, norm_target_name(new_path)): return rd

        self.set_tvs(new_path, True)
        prefix = TAG_PAR_CALLURLTMPL % (addon.id, TAG_TYP_TVS, TAG_PAR_REPFN) if addon.CALLURL else Empty
        if not errord(restore_tvs(self.TVS, prefix), TAG_ERR_OK_RESTOR, norm_name(self.TVS.lib_name)):
            if not VideoLib().eviscerate_tvs(self.TVS.lib_path): self.lib_clean()
            self.lib_update(path=self.TVS.lib_path)
            self.use_changer = True
            return TAG_MNU_RESTORE

        return rd

    def mnu_rescanfull(self) -> int:
        rd = TAG_MNU_SRCMAN

        if not confirm(TAG_MNU_RESCANFULL): return rd

        tvs_names, tvs_paths = get_all_tvs()

        if not tvs_names: return rd

        self.re_errors = []

        progress = CProgress(len(tvs_names), bg=addon.BGUPD)
        progress.show(tla(TAG_MNU_RESCANFULL))

        current_path = self.TVS.lib_path
        for path in tvs_paths:
            self.set_tvs(path, True)
            progress.step(norm_name(self.TVS.lib_name), 1)
            self.mnu_rescanalls(full=True)

        self.set_tvs(current_path, True)
        self.set_li()
        # Close the bar first: a modal progress here would hide the
        # confirmation of the clean and the script would wait forever.
        del progress
        do_clean = GUI.dlg_yn(tl(TAG_CFR_CLEANVL))
        steps = 2 if do_clean else 1
        progress = CProgress(steps, bg=False)
        progress.show(tla(TAG_MNU_RESCANFULL))
        try:
            if do_clean:
                self.lib_clean(ask=False)
                progress.step()
            self.lib_update(path=LIB.tvsf)
            progress.step()
        finally:
            del progress
        self.use_changer = True

        for error in self.re_errors:
            errord(error[0], Empty, error[1], exten=error[2])

        had_errors = bool(self.re_errors)
        self.re_errors = []

        if not had_errors:
            errord(TAG_ERR_OK, TAG_ERR_OK_RESCANFULL)

        return rd

    def mnu_rescanalls(self, full=False) -> int:
        rd = TAG_MNU_SRCMAN

        srccl = self.src.clone(nofrc=True)

        if not full:
            self.re_errors = []

            if srccl.srccount() == 1:
                _res_itm = Empty
                _def_list = [0]
            else:
                _res_itm = tl(TAG_MNU_REMARKALL)
                _def_list = None

            mdefault = srccl.getlinkidx(self.items.vid_c_path)
            snames = [itm for itm in srccl.remnames]
            srccl(sub_menue(
                snames, srccl.idxs, cancel_val=-1,
                cancel_name=TAG_MNU_OK, multi_sel=True,
                default=mdefault, sel_markm=tl(TAG_MNU_SMM),
                title=tit_name(TAG_MNU_RESCANALLS, self.TVS.lib_name),
                reset_itm=_res_itm, multi_sel_def_list=_def_list
            ))
            srccl.filtering()

            if srccl.srccount() < 1: return rd
            if not confirm(TAG_MNU_RESCANALLS, norm_name(self.TVS.lib_name)): return rd

        self.TVS.os_getraw()

        while srccl.nextsidx():
            self.set_li(srccl.link, srccl.name)
            src_name = srccl.name
            srccl.exclude(srccl.link)
            if srccl.link in self.TVS.get_raw_link_list():
                seasons = self.TVS.get_multiseason_list(srccl.link)
                if len(seasons) > 1:
                    seasonsv = [itm for itm in seasons]
                    seasonsn = [tl(TAG_TTL_NM) % (itm) for itm in seasons]
                    season = sub_menue(
                        seasonsn, seasonsv, cancel_val=-1,
                        cancel_name=TAG_MNU_DEFNM,
                        title=tla(TAG_MNU_SRE)
                    )
                else:
                    season = Empty
                err = self.mnu_rawadd(rescan=True, season=season)
            else:
                prefix = TAG_PAR_CALLURLTMPL % (addon.id, TAG_TYP_TVS, TAG_PAR_REPFN) if addon.CALLURL else Empty
                err = rescan_src(self.items, self.TVS, prefix)

            if err != TAG_ERR_OK: self.re_errors.append([err, norm_name(self.TVS.lib_name), src_name])

        if not full:
            self.set_li()
            if not VideoLib().eviscerate_tvs(self.TVS.lib_path): self.lib_clean()
            self.lib_update(path=LIB.tvsf)
            self.use_changer = True

            for error in self.re_errors:
                errord(error[0], Empty, error[1], exten=error[2])

            had_errors = bool(self.re_errors)
            self.re_errors = []

            if not had_errors:
                errord(TAG_ERR_OK, TAG_ERR_OK_RESCANALLS, norm_name(self.TVS.lib_name))

        return rd

    def mnu_rescan(self) -> int:
        rd = TAG_MNU_SRCMAN

        if not confirm(
            TAG_MNU_RESCAN, norm_name(self.TVS.lib_name),
            self.src.getlinkname(self.items.vid_c_path)
        ): return rd

        if self.read_only:
            self._queue_task(kind='scan', folder=self.TVS.lib_path,
                             link=self.items.vid_c_path,
                             c_name=self.items.vid_c_name)
            return rd

        self.TVS.os_getraw()
        if self.items.vid_c_path in self.TVS.get_raw_link_list():
            seasons = self.TVS.get_multiseason_list(self.items.vid_c_path)
            if len(seasons) > 1:
                seasonsv = [itm for itm in seasons]
                seasonsn = [tl(TAG_TTL_NM) % (itm) for itm in seasons]
                season = sub_menue(seasonsn, seasonsv, cancel_val=Empty, cancel_name=TAG_MNU_DEFNM, title=tla(TAG_MNU_SRE))
            else:
                season = Empty
            err = self.mnu_rawadd(rescan=True, season=season)
        else:
            prefix = TAG_PAR_CALLURLTMPL % (addon.id, TAG_TYP_TVS, TAG_PAR_REPFN) if addon.CALLURL else Empty
            err = rescan_src(self.items, self.TVS, prefix)

        if not errord(err, TAG_ERR_OK_RESCAN, norm_name(self.TVS.lib_name)):
            if not VideoLib().eviscerate_tvs(self.TVS.lib_path): self.lib_clean()
            self.lib_update(path=LIB.tvsf)
            self.use_changer = True
            return TAG_MNU_CANCEL

        return rd

    def mnu_rawadd(self, update=False, rescan=False, season=Empty) -> int:
        rd = TAG_MNU_CANCEL

        if not update and not rescan:
            res_type = sub_menue([TAG_MNU_MOV, TAG_MNU_TVS])
        else:
            res_type = TAG_MNU_TVS

        if res_type == TAG_MNU_MOV:
            self.mnu_mov(rawadd=True)

        elif res_type == TAG_MNU_TVS:
            eplist = [itm[0] for itm in self.items.vid_list_items_raw]
            idxs = range(len(eplist))

            if update or rescan:
                newraw = []
                newrawr = []
                tvsraw = self.TVS.get_raw_eps_for_link(self.items.vid_c_path)
                for idx, itm in enumerate(eplist):
                    if itm not in tvsraw:
                        newraw.append(idx)
                    else:
                        newrawr.append(idx)

                idxs_def = newraw if not rescan else newrawr
                r_ttl = TAG_PAR_TTLQ % (tla(TAG_TTL_RAWADDEPS), norm_name(self.TVS.lib_name))

            else:
                idxs_def = idxs
                r_ttl = tla(TAG_TTL_RAWADDEPS)

            selitems = sub_menue(
                eplist, idxs, cancel_val=-1,
                cancel_name=TAG_MNU_OK, multi_sel=True,
                title=r_ttl, sel_markm=tl(TAG_MNU_SMM),
                multi_sel_def_list=idxs_def,
                reset_itm=tl(TAG_MNU_REMARKALL)
            )

            if not selitems: return TAG_MNU_BACKMAIN

            self.items.setmanually(selitems)

            if rescan:
                cornum = self.get_cornum()
                prefix = TAG_PAR_CALLURLTMPL % (addon.id, TAG_TYP_TVS, TAG_PAR_REPFN) if addon.CALLURL else Empty
                ares = rescan_src(self.items, self.TVS, prefix, season, cornum)
            else:
                if update:
                    ares = self.mnu_tvsu(False)
                else:
                    ares = self.mnu_tvs(raw=True)

            if ares == TAG_MNU_CANCEL:
                rawlist = [itm[0] for itm in self.items.vid_list_items_raw]
                if self.TVS.os_addraw(self.items.vid_c_path, rawlist) == -1:
                    errord(TAG_ERR_LIBACT, Empty, norm_name(self.TVS.lib_name))
                    return TAG_ERR_LIBACT
                else:
                    self.lib_update(path=self.TVS.lib_path)
                    self.use_changer = True
            else:
                return ares

        return rd

    def mnu_mov(self, rawadd=False) -> int:
        rd = TAG_MNU_BACKMAIN

        res_type = sub_menue([TAG_MNU_DEFNMMOV, TAG_MNU_NEWNMMOV], title=self.items.vid_curr)

        new_name = Empty
        if res_type == TAG_MNU_BACKMAIN:
            return rd
        elif res_type == TAG_MNU_NEWNMMOV:
            new_name = GUI.dlg_in(tl(TAG_TTL_ENTNAMEM))
            if not new_name:
                return rd

        prefix = TAG_PAR_CALLURLTMPL % (addon.id, TAG_TYP_MOV, TAG_PAR_REPFN) if addon.CALLURL else Empty
        if self.read_only:
            self._queue_task(kind='mov', link=self.items.vid_link,
                            current=self.items.vid_curr, new_name=new_name,
                            rawadd=bool(rawadd))
            return TAG_MNU_CANCEL
        if not errord(add_mov(self.items, new_name, prefix, rawadd), TAG_ERR_OK_MOVADD):
            self.lib_update(path=LIB.mov)
            self.use_changer = True
            return TAG_MNU_CANCEL

        return rd

    def mnu_tvs(self, raw=False) -> int:
        rd = TAG_MNU_BACKMAIN

        if not self.is_found:
            _tags = [TAG_MNU_ADDNEW, TAG_MNU_ADDEXIST, TAG_MNU_ADVADD]
        else:
            _tags = [TAG_DLG_CURRTVS, TAG_MNU_ADVADD]
        res_type = sub_menue(
            _tags,
            title=norm_name(self.TVS.lib_defname) if self.TVS.lib_defname
            else tit_name(TAG_TTL_ADDTVS)
        )

        if res_type == TAG_MNU_BACKMAIN:
            return rd
        elif res_type == TAG_MNU_ADVADD:
            return self.mnu_advadd(raw)
        elif res_type == TAG_MNU_ADDEXIST:
            tvs_names, tvs_paths = get_all_tvs()
            new_path = sub_menue(
                tvs_names, tvs_paths, cancel_val=Empty,
                default=DOS.unsl(self.TVS.lib_path),
                title=tit_name(TAG_TTL_CHSNAME)
            )

            if not new_path: return rd

            self.set_tvs(new_path, True)

            if DOS.exists(DOS.join(new_path, TAG_PAR_TVSRAWFILE)):
                self.TVS.os_getraw()
                return self.mnu_advadd(raw)

        prefix = TAG_PAR_CALLURLTMPL % (addon.id, TAG_TYP_TVS, TAG_PAR_REPFN) if addon.CALLURL else Empty

        if self.read_only:
            self._queue_task(kind='tvs', folder=self.TVS.lib_path,
                            lib_name=self.TVS.lib_name or Empty,
                            seq=int(getattr(self.TVS, 'seq', 0) or 0),
                            link=self.items.vid_c_path,
                            c_name=self.items.vid_c_name)
            return TAG_MNU_CANCEL

        errn = add_tvs(self.items, self.TVS, prefix)
        if not errord(errn, TAG_ERR_OK_TVSADD, norm_name(self.TVS.lib_name)):
            if self.link_table.add(self.TVS.lib_path, self.items.vid_c_path) == -1:
                errord(TAG_ERR_LIBACT, Empty, norm_name(self.TVS.lib_name))
            else:
                self.lib_update(path=LIB.tvsf)
                self.use_changer = True
                return TAG_MNU_CANCEL

        elif errn == TAG_ERR_NONAME:
            return self.mnu_advadd(raw)

        return rd

    def mnu_tvsstaln(self) -> int:
        rd = TAG_MNU_CANCEL

        self.mnu_advadd()
        # contract (TestMnuHandlers2.test_mnu_tvsstaln): the advadd
        # result is intentionally swallowed into CANCEL here

        return rd

    def get_cornum(self, cornum=None) -> list:
        eplist = [itm[0] for itm in self.items.vid_list_items]
        if not cornum: cornum = list(range(1, len(eplist) + 1))
        else: cornum = list(cornum)

        num_list = []
        while True:
            num_list = []
            cidx = 0
            for itm in eplist:
                while True:
                    cidx += 1
                    if cidx in cornum: break
                    if cidx > max(cornum): cornum.append(cidx); break

                    num_list.append(str(cidx) + Space + Space + tl(TAG_DLG_NUMSKIP))

                num_list.append(str(cidx) + Colon + Space + Space + itm)

            idxs = range(1, len(num_list) + 1)

            selitem = sub_menue(num_list, idxs, cancel_val=-1, cancel_name=TAG_MNU_OK, title=tla(TAG_MNU_NUMBCORR))
            if selitem == -1: break
            if selitem:
                if selitem in cornum:
                    cornum.remove(selitem)
                    cornum.append(len(num_list))
                else:
                    num_list.pop(selitem - 1)
                    cornum.append(selitem)

        return cornum

    def mnu_advadd(self, raw=False) -> int:
        rd = TAG_MNU_BACKMAIN

        newtvs = tl(TAG_MNU_NEW)

        def_eps_list = [itm[0] for itm in self.items.vid_list_items]

        def _get_param():
            defname = self.TVS.lib_name if self.TVS.lib_name else create_name(self.items.vid_folder_name_def)

            a_season, a_numb, mode = self.TVS.get_scr_numb_season_mode(self.items.vid_c_path)

            a_seq = self.TVS.seq
            a_seq_t = TAG_MNU_SEANUM if not a_seq else TAG_MNU_SEQNUM
            a_numb_t = TAG_MNU_SERDEF if not a_season else TAG_MNU_SERTPL
            a_tvs = norm_name(self.TVS.lib_name) if self.TVS.lib_name else newtvs
            a_name = defname

            return defname, a_seq, a_seq_t, a_numb, a_numb_t, a_season, a_tvs, a_name, mode

        defname, a_seq, a_seq_t, a_numb, a_numb_t, a_season, a_tvs, a_name, mode = _get_param()

        result = 0
        new_path = TAG_MNU_NEW if a_tvs == newtvs else Empty
        a_sort_od = TAG_MNU_ADVLSORTDOWN
        diflist = []
        cornum = []
        skip = 0
        old_season = a_season

        a_mode = tl(TAG_MNU_YES) if mode else tl(TAG_MNU_NO)

        while int(result) != -1:
            if not a_season: a_season = TAG_PAR_TVSDEFSEASON
            a_name2 = tl(TAG_MNU_DEFNM) if a_name == defname else a_name

            m_list = []
            m_vals = []
            m_list += [tl(TAG_MNU_ATVS) + a_tvs]
            m_vals += [0]

            if a_tvs == newtvs:
                m_list += [tl(TAG_MNU_ATVSNUMT) + tl(a_seq_t)]
                m_vals += [1]
                m_list += [tl(TAG_MNU_ATVSNM) + a_name2]
                m_vals += [2]

            if a_seq_t == TAG_MNU_SEANUM:
                m_list += [tl(TAG_MNU_ATVSSERT) + tl(a_numb_t)]
                m_vals += [3]

            if a_seq_t == TAG_MNU_SEANUM and a_numb_t == TAG_MNU_SERTPL:
                m_list += [tl(TAG_MNU_SEASON) + a_season]
                m_vals += [4]

            if a_numb_t == TAG_MNU_SERTPL or a_seq_t == TAG_MNU_SEQNUM:
                m_list += [tl(TAG_MNU_ADVLSORT) + tl(a_sort_od)]
                m_vals += [5]

            m_list += [tl(TAG_MNU_FOLDMODE) + a_mode]
            m_vals += [6]

            if a_numb_t == TAG_MNU_SERTPL or a_seq_t == TAG_MNU_SEQNUM:
                m_list += [tl(TAG_MNU_NUMBCORR)]
                m_vals += [7]

            m_list += [tl(TAG_MNU_EPSLISTCORR)]
            m_vals += [8]

            m_list += [tl(TAG_MNU_STARTADD)]
            m_vals += [9]

            if not skip:
                result = sub_menue(m_list, m_vals, cancel_val=-1, title=tl(TAG_TTL_ADVADD))
            else:
                result = skip
                skip = 0

            if result == 0:
                tvs_names, tvs_paths = get_all_tvs()
                tvs_names.insert(0, tl(TAG_MNU_NEW))
                tvs_paths.insert(0, TAG_MNU_NEW)
                new_path = sub_menue(
                    tvs_names, tvs_paths, cancel_val=Empty,
                    default=DOS.unsl(self.TVS.lib_path),
                    title=tit_name(TAG_TTL_CHSNAME), defidx=0
                )
                if new_path:
                    if new_path == TAG_MNU_NEW:
                        self.set_tvs(Empty, False)
                    else:
                        self.set_tvs(new_path, True)
                    defname, a_seq, a_seq_t, a_numb, a_numb_t, a_season, a_tvs, a_name, mode = _get_param()
                    old_season = a_season


            elif result == 1:
                a_seq_t = TAG_MNU_SEANUM if a_seq_t == TAG_MNU_SEQNUM else TAG_MNU_SEQNUM
                if cornum and (a_numb_t == TAG_MNU_SERTPL or a_seq_t == TAG_MNU_SEQNUM): skip = 7

            elif result == 2:
                new_name = create_name(GUI.dlg_in(tl(TAG_DLG_INNM), a_name))
                if new_name: a_name = new_name

            elif result == 3:
                a_numb_t = TAG_MNU_SERDEF if a_numb_t == TAG_MNU_SERTPL else TAG_MNU_SERTPL
                if cornum and (a_numb_t == TAG_MNU_SERTPL or a_seq_t == TAG_MNU_SEQNUM): skip = 7

            elif result == 4:
                new_season = GUI.dlg_innum(tl(TAG_DLG_INSE), a_season)
                if new_season: a_season = new_season

            elif result == 5:
                a_sort_od = TAG_MNU_ADVLSORTUP if a_sort_od == TAG_MNU_ADVLSORTDOWN else TAG_MNU_ADVLSORTDOWN
                self.items.reverse()

            elif result == 6:
                if not mode:
                    a_mode = tl(TAG_MNU_YES)
                    mode = True
                else:
                    a_mode = tl(TAG_MNU_NO)
                    mode = False

            elif result == 7:
                cornum = self.get_cornum(cornum)

            elif result == 8:
                eplist = [itm[0] for itm in self.items.vid_list_items_raw]
                seleplist = [itm[0] for itm in self.items.vid_list_items]
                idxs = range(len(eplist))
                idxs_def = [idx for idx, itm in enumerate(eplist) if itm in seleplist]

                selitems = sub_menue(
                    eplist, idxs, cancel_val=-1,
                    cancel_name=TAG_MNU_OK, multi_sel=True,
                    title=norm_name(self.TVS.lib_name),
                    sel_markm=tl(TAG_MNU_SMM),
                    multi_sel_def_list=idxs_def,
                    reset_itm=tl(TAG_MNU_REMARKALL)
                )

                if selitems:
                    self.items.setmanually(selitems)
                    if not raw:
                        sel_eps = [eplist[itm] for itm in selitems]
                        diflist_a = [itm for itm in sel_eps if itm not in def_eps_list]
                        diflist_b = [itm for itm in def_eps_list if itm not in sel_eps]
                        diflist = diflist_a + diflist_b

                if cornum and (a_numb_t == TAG_MNU_SERTPL or a_seq_t == TAG_MNU_SEQNUM): skip = 7

            elif result == 9:
                if a_name2 == tl(TAG_MNU_DEFNM) and new_path == TAG_MNU_NEW \
                        and not confirm(TAG_MNU_DEFNM, a_name): continue

                if mode and not self.read_only:
                    # a read-only run must not write the provider table: the
                    # applier sets the same default through add_tvs
                    self.items.convert_to_folder_mode()
                    url_prefix = get_url_prefix(self.items.vid_c_path)
                    if url_prefix:
                        p_table = PlayersTable()
                        p_table.set_p_type(url_prefix, 3)
                elif mode:
                    self.items.convert_to_folder_mode()

                if a_seq_t == TAG_MNU_SEQNUM:
                    if a_seq < 1: a_seq = 1
                    self.TVS.seq = a_seq
                if a_numb_t == TAG_MNU_SERDEF: a_season = Empty

                if new_path == TAG_MNU_NEW:
                    self.TVS.lib_name = a_name
                    self.TVS.lib_path = LIB.tvs(a_name)

                if old_season != a_season:
                    a_numb = 0

                prefix = TAG_PAR_CALLURLTMPL % (addon.id, TAG_TYP_TVS, TAG_PAR_REPFN) if addon.CALLURL else Empty

                if self.read_only:
                    self._queue_task(
                        kind='tvs', folder=self.TVS.lib_path,
                        lib_name=self.TVS.lib_name or Empty,
                        seq=int(getattr(self.TVS, 'seq', 0) or 0),
                        link=self.items.vid_c_path,
                        c_name=self.items.vid_c_name,
                        season=a_season or Empty, numb=a_numb or Empty,
                        folmode=bool(mode),
                        rawlist=([itm[0] for itm in self.items.vid_list_items_raw]
                                 if diflist and not raw else None))
                    return TAG_MNU_CANCEL

                errn = add_tvs(self.items, self.TVS, prefix, a_season, a_numb, cornum, folmode=mode)

                if not errord(errn, TAG_ERR_OK_TVSADD, norm_name(self.TVS.lib_name)):
                    if self.link_table.add(self.TVS.lib_path, self.items.vid_c_path) == -1:
                        errord(TAG_ERR_LIBACT, Empty, norm_name(self.TVS.lib_name))
                        return rd

                    if diflist and not raw:
                        rawlist = [itm[0] for itm in self.items.vid_list_items_raw]
                        if self.TVS.os_addraw(self.items.vid_c_path, rawlist) == -1:
                            errord(TAG_ERR_LIBACT, Empty, norm_name(self.TVS.lib_name))
                            return rd

                    if a_tvs != newtvs:
                        self.lib_update(path=self.TVS.lib_path)
                    else:
                        self.lib_update(path=LIB.tvsf)
                    self.use_changer = True

                    return TAG_MNU_CANCEL

        return rd

    def mnu_tvsu(self, isupd=True) -> int:
        rd = TAG_MNU_BACKMAIN

        prefix = TAG_PAR_CALLURLTMPL % (addon.id, TAG_TYP_TVS, TAG_PAR_REPFN) if addon.CALLURL else Empty

        season, numb, mode = self.TVS.get_scr_numb_season_mode(self.items.vid_c_path)
        if mode: self.items.convert_to_folder_mode()

        if not errord(
            add_tvs(self.items, self.TVS, prefix, season, numb, folmode=mode),
            TAG_ERR_OK_TVSUPD, norm_name(self.TVS.lib_name)
        ):
            if self.link_table.add(self.TVS.lib_path, self.items.vid_c_path) == -1:
                errord(TAG_ERR_LIBACT, Empty, norm_name(self.TVS.lib_name))
                return rd
            if isupd:
                self.lib_update(path=LIB.tvsf)
                self.use_changer = True
            return TAG_MNU_CANCEL
        return rd

    def _jump_to(self, link: str, timeout: int = 0) -> bool:
        """Open a link in the container and wait for the container to move.

        The jump is made in place (Container.Update), so the listing keeps
        its parent - the ".." item that goes one level up - and the
        history: "Back" returns where the jump came from.  Only if the
        container does not move, the link is opened in the videos window.
        """
        old_cont = self.items.vid_c_path
        if old_cont == link: return True
        GUI.go_target(link)
        if is_wait(old_cont, LI.get_cpath, GO_TARGET_GRACE):
            # what Kodi made of the link - the container path is the URL
            # as it was parsed, percent-decoding included
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}] _jump_to: container path='
                f'[{LI.get_cpath()}]', xbmc.LOGINFO,
            )
            return True
        GUI.go_target_window(link)
        return is_wait(old_cont, LI.get_cpath, timeout or addon.LNKTIMEOUT)

    def mnu_open(self) -> int:
        rd = TAG_MNU_BACKMAIN
        sub_link = sub_menue(
            self.src.remnames, self.src.links,
            cancel_val=Empty,
            title=tit_name(TAG_MNU_OPEN, self.TVS.lib_name)
        )

        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}] mnu_open: lib={self.TVS.lib_name} '
            f'path={self.path} container={self.container} '
            f'sources={len(self.src.links)} names={self.src.remnames} '
            f'chosen=[{sub_link}]', xbmc.LOGINFO,
        )

        if not sub_link: return rd

        # Read the provider listing in-process, the way the updater does
        # it (Files.GetDirectory), so the log tells whether the LINK is
        # good - independently of how the jump is made.  An empty listing
        # here means the provider answered nothing.
        try:
            probe = LI.VidItems(sub_link, Empty)
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}] mnu_open: provider listing items='
                f'{len(probe.vid_list_items)} raw={len(probe.vid_list_items_raw)}',
                xbmc.LOGINFO,
            )
        except Exception as error:
            probe = None
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}] mnu_open: provider listing failed: '
                f'[{error}]', xbmc.LOGWARNING,
            )

        # The source link points to the SEASON.  The series link - the one
        # whose listing holds the seasons - is what "open source" has to
        # use: Kodi resolves the ".." of a listing by its path, so the
        # query parameters of a season link are lost on the way up and
        # the provider answers with an empty season.
        target = sub_link
        series = self.TVS.get_series_link(sub_link)
        if not series:
            # the probe above already read this very link: hand it over so the
            # first candidate is not asked from the provider a second time
            series = CTVS.find_series_link(
                sub_link, getattr(probe, 'vid_jsp', None))
            if series and self.TVS.set_series_link(sub_link, series):
                self.TVS.dexport()
        if series:
            target = series
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}] mnu_open: opening the series '
                f'[{series}]', xbmc.LOGINFO,
            )

        if not self._jump_to(target):
            errord(TAG_ERR_DEDLINK); return rd

        return TAG_MNU_CANCEL

    def mnu_pbtypes(self) -> int:
        rd = TAG_MNU_BACKMAIN

        p_table = PlayersTable()
        plugs, types = p_table.getall()
        idxs = range(len(plugs))

        plugs_nemes = [prefix_to_name(plg) for plg in plugs]

        plugin = sub_menue(plugs_nemes, idxs, cancel_val=-1, title=tla(TAG_MNU_PBTYPES))

        if plugin != -1:
            rd = TAG_MNU_PBTYPES
            pbtypes_list_l = get_pbtypes_list() + [tl(TAG_DLG_PBTREM)]
            lastel = len(pbtypes_list_l)
            idxs = range(1, lastel + 1)

            ptype = sub_menue(
                pbtypes_list_l, idxs, cancel_val=-1,
                default=int(types[plugin]),
                title=tit_name(TAG_DLG_PBT2, prefix_to_name(plugs[plugin]))
            )

            if ptype != -1:
                if ptype == lastel:
                    p_table.remove_p_type(plugs[plugin])
                else:
                    p_table.set_p_type(plugs[plugin], ptype)

        return rd

    def mnu_delmov(self) -> int:
        rd = TAG_MNU_CANCEL

        title = self.items.vid_curr

        if GUI.dlg_yn(tl(TAG_DLG_MOVIEDEL), title=title):
            VideoLib().remove_movie(self.path)
            DOS.delf(self.path)
            GUI.msg(tl(TAG_ERR_OK_MTVSDEL) % title)
            self.use_changer = True

        return rd

    def mnu_deltvs(self) -> int:
        rd = TAG_MNU_CANCEL

        title = self.items.vid_curr
        path = self.TVS.lib_path

        if GUI.dlg_yn(tl(TAG_DLG_TVSDEL), title=title):
            if delete_tvs(self.TVS) == TAG_ERR_LIBACT:
                errord(TAG_ERR_LIBACT, Empty, title)
                return rd
            VideoLib().remove_tvs(self.TVS.lib_path)
            if self.link_table.exclude(path) == -1:
                errord(TAG_ERR_LIBACT, Empty, title)
                return rd
            GUI.msg(tl(TAG_ERR_OK_MTVSDEL) % title)
            self.use_changer = True

        return rd

    def mnu_dbsync(self) -> int:
        rd = TAG_MNU_CANCEL

        upload = False
        download = False
        confirmed = False
        forsend = False

        result_m = sub_menue([TAG_TTL_SVIDDB, TAG_TTL_SWS, TAG_TTL_SYNCUNLOCK, TAG_TTL_LOCKSY,
                              TAG_TTL_SYNCPREP], title=tla(TAG_MNU_DBSYNC))

        # The direction of the run is not a menu choice any more: a wholesale
        # transfer deletes the other side, and a tap that meant "send my
        # changes" deleted the other box's whole library when the cloud was not
        # empty. The run decides - see DbxSync.sync.
        mnu_list = [TAG_TTL_SYNCAUTO, TAG_TTL_SYNCSENDCH]

        if result_m == TAG_TTL_SVIDDB:
            pass  # fall through into the sync-mode submenu below
        elif result_m == TAG_TTL_SWS:
            pass  # fall through into the sync-mode submenu below
        elif result_m == TAG_TTL_SYNCPREP:
            return self.act_sync_prepare()
        elif result_m == TAG_TTL_LOCKSY:
            if GUI.dlg_yn(tl(TAG_DLG_LOCKSYQ)):
                lsync = self.dbx.just_lock()
                if lsync == -1:
                    errord(TAG_ERR_NODBXCONNECT)
                elif lsync == -2:
                    errord(TAG_ERR_DBXISLOCK)
                else:
                    errord(TAG_ERR_OK, TAG_ERR_OK_SYNCLOCK)
            # declining the lock confirmation must return to the main menu,
            # not fall through into the sync-mode submenu
            return TAG_MNU_BACKMAIN

        elif result_m == TAG_TTL_SYNCUNLOCK:
            corr_reset = False  # must be falsy: -1 was truthy -> un_lock ran without corruption
            corr_id = self.dbx.get_corrupted()
            if corr_id == -1: errord(TAG_ERR_NODBXCONNECT); return TAG_MNU_BACKMAIN
            if corr_id:
                adn_id = self.dbx.get_addon_uid()
                if adn_id == corr_id:
                    GUI.dlg_ok(tl(TAG_DLG_CORR1))
                    corr_reset = GUI.dlg_yn(tl(TAG_DLG_CORR_FORCE))
                    if corr_reset:
                        # The user confirmed a recovery of a cloud THIS box
                        # corrupted: replacing it is the right thing there, and
                        # it is the only case where a wholesale transfer runs.
                        upload = True
                        confirmed = True
                        result_m = TAG_TTL_SVIDDB
                        forsend = True

                    else:
                        corr_reset = GUI.dlg_yn(tl(TAG_DLG_CORR_UNL))

                else:
                    GUI.dlg_ok(tl(TAG_DLG_CORR2))
                    corr_reset = GUI.dlg_yn(tl(TAG_DLG_CORR3))

            if corr_reset and self.dbx.un_lock(reset_corr=True): errord(TAG_ERR_OK, TAG_ERR_OK_SYNCUNLOCK)
            if not forsend:
                return TAG_MNU_BACKMAIN
            else:
                self.dbx.progress_show_always = True

        else:
            return TAG_MNU_BACKMAIN

        if not forsend:
            result = sub_menue(mnu_list, title=tit_name(TAG_MNU_DBSYNC, tla(result_m)))

            if result == TAG_TTL_SYNCAUTO:
                upload = False
                download = False
            elif result == TAG_TTL_SYNCSENDCH:
                upload = False
                download = False
                if result_m == TAG_TTL_SVIDDB:
                    self.dbx.create_sync_file()
                else:
                    self.dbx.create_watched_info(standalone_progress=True)
            else:
                return TAG_MNU_DBSYNC

        if result_m == TAG_TTL_SVIDDB:
            self.act_sync(upload=upload, download=download, allreports=True,
                          confirmed=confirmed)
            EmgrControl().set_laactt(TAG_ACT_SYNC)
        else:
            self.act_watchsync(upload=upload, download=download, allreports=True)
            EmgrControl().set_laactt(TAG_ACT_WATCHSYNC)

        return rd

    def mnu_help(self) -> int:
        help.ShowHelp()
        return TAG_MNU_BACKMAIN

    def mnu_set(self) -> int:
        GUI.open_set()
        return TAG_MNU_CANCEL

    def mnu_vidlibu(self) -> int:
        if self.read_only:
            self._queue_task(kind='update', path=Empty)
            return TAG_MNU_CANCEL
        self.lib_update()
        return TAG_MNU_CANCEL

    def mnu_vidlibcln(self) -> int:
        if self.read_only:
            if not GUI.dlg_yn(tl(TAG_CFR_CLEANVL)):
                return TAG_MNU_CANCEL
            self._queue_task(kind='clean')
            return TAG_MNU_CANCEL
        self.lib_clean()
        return TAG_MNU_CANCEL

    def act_DBXConnect(self) -> int:
        if self.dbx.authorize() and self.dbx.is_authorize():
            addon.addon.setSetting('acsstkn', 'true')
        else:
            # A provider switch must not leave the previous provider's
            # shared flag enabled.
            addon.addon.setSetting('acsstkn', 'false')
        return TAG_MNU_CANCEL

    def act_DBXDisconnect(self) -> int:
        self.dbx.disable()
        addon.addon.setSetting('acsstkn', 'false')
        if self.dbx.is_gdrive: GUI.dlg_gdrive(3)
        else:                  GUI.dlg_dropbox(3)
        return TAG_MNU_CANCEL

    def act_watchsync(self, upload=False, download=False, allreports=False, hide=False) -> int:
        if not hide: self.dbx.progress_show_always = True
        # once per run, not per record: this is the path a box takes when the
        # service is off, and the flag of the settings screen has to follow the
        # token the run is using
        addon.sync_flag()

        sync_mode = self.dbx.watch_sync(upload=upload, download=download)

        errorn = TAG_ERR_OK
        rd = TAG_MNU_CANCEL
        repmsg = Empty

        if sync_mode == 0 and allreports:
            repmsg = TAG_ERR_OK_DBXWSMAC

        elif sync_mode == 11 or (sync_mode == 1 and allreports):
            repmsg = TAG_ERR_OK_DBXWSMUP

        elif sync_mode in [2, 22]:
            repmsg = TAG_ERR_OK_DBXWSMDL

        elif sync_mode == 3 and allreports:
            repmsg = TAG_ERR_OK_DBXSMMG

        elif sync_mode == -1:
            errorn = TAG_ERR_NODBXCONNECT
        elif sync_mode == -2:
            if allreports:
                errorn = TAG_ERR_DBXISLOCK
            else:
                # A background sync that lost the provider lock must leave a
                # trace.  A silent -2 is indistinguishable from "nothing to
                # do", which is how a single orphaned cloud lock managed to
                # stop syncing on two boxes with no error anywhere.
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}][sync] remote lock is held,'
                    ' sync skipped (a stale lock is reclaimed automatically)',
                    xbmc.LOGWARNING,
                )
        elif sync_mode == -3:
            errorn = TAG_ERR_MERGEABORT

        if repmsg or errorn != TAG_ERR_OK: errord(errorn, repmsg)
        self.sync_alred = True
        return rd

    def act_sync_prepare(self) -> int:
        """Build the packs from the local tree and publish the index.

        This is what a box does when the cloud has no index, and what a box
        can do on purpose: the library it holds becomes the master, and the
        other box takes it with the next sync.
        """
        if not self.dbx.is_authorize():
            errord(TAG_ERR_NODBXCONNECT)
            return TAG_MNU_BACKMAIN
        branch = sync_format4.Format4Sync(
            # the provider client, not the sync service
            sync_format4.provider_client(self.dbx), self.dbx.vdb_sync_loacal_dir,
            self.dbx.vdb_sync_loacal_pr_dir, self.dbx.vdb_template,
            lib_prefix=getattr(self.dbx, 'vdb_lil_dir', TAG_PAR_LIB_FOLDER),
            mov_folder=getattr(self.dbx, 'mov_folder', ''), tvs_folder=getattr(self.dbx, 'tvs_folder', ''))
        local, digests = self.dbx.scan_local()
        # the scan already hashes the portable form: the index carries those
        # hashes, not the raw local ones, and hashing the tree a second time
        # here was the second read of every file in the run
        groups = branch.group_count(local)
        # 62 packs go up, one request each - without a progress the user
        # sees nothing happen and assumes the action is dead
        progress = CProgress(max(groups, 1) + 2, bg=False)
        progress.show(tl(TAG_TTL_SYNCPREP))
        try:
            index = branch.prepare_migration(local, digests,
                                             on_dir=lambda name: progress.step(name))
        finally:
            del progress
        if not index.dirs:
            errord(TAG_ERR_LIB)
            return TAG_MNU_BACKMAIN
        errord(TAG_ERR_OK, TAG_ERR_OK_DBXSMDL)
        return TAG_MNU_BACKMAIN

    def act_sync(self, upload=False, download=False, allreports=False, hide=False,
                 confirmed=False) -> int:
        if not hide: self.dbx.progress_show_always = True

        if self.use_changer: self.lockal_changes_now()


        sync_mode = self.dbx.sync(upload=upload, download=download, confirmed=confirmed)

        errorn = TAG_ERR_OK
        rd = TAG_MNU_CANCEL
        repmsg = Empty

        if sync_mode == 0 and allreports:
            repmsg = TAG_ERR_OK_DBXSMAC

        elif sync_mode == 11 or (sync_mode == 1 and allreports):
            repmsg = TAG_ERR_OK_DBXSMUP

        elif sync_mode in [2, 22]:
            repmsg = TAG_ERR_OK_DBXSMDL

        elif sync_mode == 3 and allreports:
            repmsg = TAG_ERR_OK_DBXSMMG

        elif sync_mode == -1:
            errorn = TAG_ERR_NODBXCONNECT
        elif sync_mode == -2:
            if allreports:
                errorn = TAG_ERR_DBXISLOCK
            else:
                # A background sync that lost the provider lock must leave a
                # trace.  A silent -2 is indistinguishable from "nothing to
                # do", which is how a single orphaned cloud lock managed to
                # stop syncing on two boxes with no error anywhere.
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}][sync] remote lock is held,'
                    ' sync skipped (a stale lock is reclaimed automatically)',
                    xbmc.LOGWARNING,
                )
        elif sync_mode == -3:
            errorn = TAG_ERR_MERGEABORT

        if self.dbx.last_removed:
            if sync_mode == 2:
                VideoLib().clean_list(self.dbx.last_removed, allreports)
                VideoLib().os_clean_tvs(allreports)
            if sync_mode == 22:
                self.lib_clean()
            if sync_mode == 3:
                VideoLib().clean_list(self.dbx.last_removed, allreports)
                VideoLib().os_clean_tvs(allreports)

        # Scan only the folders this run wrote. A run that wrote nothing - every
        # directory was skipped because the local copy changed while the sync
        # ran - has nothing for the scan to find, and a scan of the whole
        # library for nothing is what made the service scan after every source.
        if sync_mode in [2, 3, 22] and library_writes():
            self.lib_update()
        if sync_mode in [2, 3, 22]:
            # A stray strm that arrived with the sync - or was left behind
            # when a provider error was materialised as an episode once - is
            # not named by any pack.  The per-show cleanup only runs when a
            # show is updated, so without this it stayed forever and
            # travelled to the other box with every sync.
            try:
                clean_orphan_strm_tree()
            except Exception as error:
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}][sync] orphan strm cleanup failed: [{error}]',
                    xbmc.LOGWARNING,
                )
            # The cleanup marks the folders it took files from.  A scan does not
            # remove the record of a file that is gone - the clean does - so
            # those marks are not work for a scan, and without this the flush
            # after the run would walk the bar over them.
            clear_library_writes()

        # The statuses are the other half of one pass: the same guard, the
        # same transport, one progress.  A run that could not connect or
        # lost the cloud lock has nothing to sync them with either.
        if (sync_mode in (0, 1, 2, 3, 11, 22) and addon.AUTOWS
                and self.dbx.is_authorize()):
            self.act_watchsync(upload=False, download=False, hide=True)

        if repmsg or errorn != TAG_ERR_OK: errord(errorn, repmsg)
        self.sync_alred = True

        return rd

    def act_lpreset(self) -> int:
        addon.addon.setSetting('libpath', TAG_PAR_SETDEF)
        return TAG_MNU_CANCEL

    def act_chcolor(self) -> int:
        pckdcolors = DOS.file(
            TAG_PAR_COLORS_FILE,
            DOS.join(addon.path, TAG_PAR_RESFOLDER, TAG_PAR_BSFOLDER),
            f_type=FRead
        )
        if isinstance(pckdcolors, int):
            # missing/unreadable colors file - no palette, no dialog
            errord(TAG_ERR_NOTFILE, Empty)
            return TAG_MNU_CANCEL
        colors = [color.replace(CR, Empty) for color in pckdcolors.split(NewLine)]
        colnames = [TAG_PAR_MNUCOLORFORMAT % (color, color) for color in colors]
        defcolor = addon.COLOR

        newcolor = sub_menue(colnames, colors, cancel_val=Empty, default=defcolor, title=tl(TAG_TTL_COLORIZE))

        if newcolor:
            addon.addon.setSetting('mnucolor', newcolor)
            addon.addon.setSetting('actcolor', newcolor)

        return TAG_MNU_CANCEL

    def act_reskin(self) -> int:
        try:
            skins = DOS.listdir(DOS.join(addon.path, *TAG_PAR_SKINSFOLDER))[0]
        except Exception:
            skins = []
        if not skins:
            # missing/unreadable skins folder - nothing to pick
            errord(TAG_ERR_LIB, Empty)
            return TAG_MNU_CANCEL
        skinsnames = [itm for itm in skins]
        defskin = addon.SKIN

        skin = sub_menue(skinsnames, skins, cancel_val=Empty, default=defskin, title=tl(TAG_TTL_RESKIN))

        if skin:
            addon.addon.setSetting('skin', skin)
            addon.addon.setSetting('actskin', skin)

        return TAG_MNU_CANCEL

    def act_renamer(self) -> int:
        rd = TAG_MNU_CANCEL
        if not confirm(TAG_ACT_RENAMER): return rd
        result = src_renamer()
        if result == TAG_ERR_LIBACT:
            errord(result, Empty)
        else:
            errord(TAG_ERR_OK, TAG_ERR_OK_RENAMER)
        return rd

    def act_resettbu(self) -> int:
        addon.addon.setSetting('bkuppath', TAG_PAR_SETDEF)
        return TAG_MNU_CANCEL

    def act_autobackup(self) -> int:
        return self.act_backup(True)

    def act_backup(self, auto=False) -> int:
        rd = TAG_MNU_CANCEL


        errord(backup(auto), TAG_ERR_OK_BACKUP)

        if not auto: EmgrControl().set_laactt(TAG_ACT_AUTOBACKUP)

        return rd

    def act_remback(self) -> int:
        rd = TAG_MNU_CANCEL

        if not confirm(TAG_ACT_REMBACK): return rd
        errord(remove_all_backups(), TAG_ERR_OK_REMBACK)

        return rd

    def _choose_backup(self, title_tag: int):
        """The backup the user picked, `Empty` when there is nothing to pick."""
        backups = get_all_sort_backups()
        if backups == -1:
            errord(TAG_ERR_NOBCKPATH, Empty)
            return Empty
        if not backups:
            errord(TAG_ERR_OK, TAG_ERR_OK_NOBACK)
            return Empty
        names = []
        for name in backups:
            pn = parse_backupname(name)
            names.append(tl(TAG_TTL_BCKNM) % (pn[0], pn[1], pn[2], pn[3], pn[4], pn[5], pn[6]))
        return sub_menue(names, backups, cancel_val=Empty, default=backups[0],
                         title=tl(title_tag))

    def act_restback(self) -> int:
        rd = TAG_MNU_CANCEL

        bckname = self._choose_backup(TAG_TTL_RESTBACK)
        if not bckname or not confirm(TAG_ACT_RESTBACK, src_name=bckname): return rd

        if not errord(restore_lib(bckname), TAG_ERR_OK_RESTBACK):
            self.lib_clean()
            self.lib_update()
            # the marks are not written here: the scan above runs in the
            # background, so the rows exist later (action 10217)
            if confirm(TAG_CFR_RESTCFG):
                errord(restore_settings(bckname), TAG_ERR_OK_RESTCFG)

        return rd

    def act_wmark(self) -> int:
        """Write the watch marks a backup carries into this library.

        A restore puts the files back; Kodi's database is empty on a box
        that was reset, so the checkmarks are gone until this writes them.
        Only raises: a row the library reports as watched is never lowered.
        """
        rd = TAG_MNU_CANCEL

        bckname = self._choose_backup(TAG_TTL_WMARK)
        if not bckname or not confirm(TAG_CFR_WMARK, src_name=bckname): return rd

        text = backup_member(bckname, TAG_PAR_ATL_DIR + '/' + TAG_PAR_WS_FILE)
        if not text:
            errord(TAG_ERR_NOWMARK)
            return rd
        document = DOS.join(addon.profile, TAG_PAR_WS_RESTORE_FILE)
        try:
            if DOS.file2(document, text, f_type=FWrite, f_rew=True) == -1:
                errord(TAG_ERR_BADZIP)
                return rd
            applied = self.dbx.apply_watch_document(document)
        finally:
            DOS.delf(document)
        if applied < 0:
            errord(TAG_ERR_BADZIP)
        else:
            GUI.msg(tl(TAG_TTL_NM) % addon.name, tl(TAG_ERR_OK_WMARK) % applied)
        return rd

    def _queue_task(self, **entry) -> bool:
        """Put work this read-only run cannot perform into the queue."""
        from resources.lib.services import pending_tasks
        entry['ts'] = time.time()
        queued = pending_tasks.enqueue(entry)
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}] add queued: kind=[{entry.get("kind")}] '
            f'link=[{entry.get("link")}] new={queued}', xbmc.LOGINFO,
        )
        errord(TAG_ERR_OK, TAG_ERR_OK_QUEUED)
        return queued

    def _apply_one(self, entry: dict) -> int:
        """Perform one queued add, the way the menu would have done it."""
        kind = entry.get('kind')
        link = entry.get('link') or Empty

        if kind == 'update':
            path = entry.get('path') or None
            self.lib_update(path=path)
            return TAG_ERR_OK
        if kind == 'clean':
            return TAG_ERR_OK if self.lib_clean(ask=False) else TAG_ERR_LIBACT
        if kind == 'scan':
            folder = entry.get('folder') or Empty
            if not link or not folder:
                return TAG_ERR_NONAME
            items = LI.VidItems(link, entry.get('c_name') or Empty)
            if not items.vid_list_items:
                return TAG_ERR_LISTEMPTY
            found = DOS.exists(DOS.join(folder, TAG_PAR_TVSPACK_FILE))
            tvs = CTVS.TVS(TAG_PAR_TVSPACK_FILE, folder, found)
            prefix = (TAG_PAR_CALLURLTMPL % (addon.id, TAG_TYP_TVS, TAG_PAR_REPFN)
                      if addon.CALLURL else Empty)
            code = rescan_src(items, tvs, prefix, ask=False)
            if code == TAG_ERR_OK:
                self.lib_update(path=folder)
                self.use_changer = True
            return code
        if kind == 'mov':
            items = _QueuedItems(entry.get('current') or Empty, link)
            prefix = (TAG_PAR_CALLURLTMPL % (addon.id, TAG_TYP_MOV, TAG_PAR_REPFN)
                      if addon.CALLURL else Empty)
            code = add_mov(items, entry.get('new_name') or Empty, prefix,
                           bool(entry.get('rawadd')))
            if code == TAG_ERR_OK:
                self.lib_update(path=LIB.mov)
                self.use_changer = True
            return code

        if kind != 'tvs':
            return TAG_ERR_INCINPUT
        folder = entry.get('folder') or Empty
        if not link or not folder:
            return TAG_ERR_NONAME
        items = LI.VidItems(link, entry.get('c_name') or Empty)
        if not items.vid_list_items:
            return TAG_ERR_LISTEMPTY
        found = DOS.exists(DOS.join(folder, TAG_PAR_TVSPACK_FILE))
        tvs = CTVS.TVS(TAG_PAR_TVSPACK_FILE, folder, found)
        if entry.get('lib_name'):
            tvs.lib_name = entry['lib_name']
        if entry.get('seq'):
            tvs.seq = int(entry['seq'])
        prefix = (TAG_PAR_CALLURLTMPL % (addon.id, TAG_TYP_TVS, TAG_PAR_REPFN)
                  if addon.CALLURL else Empty)
        code = add_tvs(items, tvs, prefix, entry.get('season') or Empty,
                       entry.get('numb') or Empty, None,
                       folmode=bool(entry.get('folmode')))
        if code != TAG_ERR_OK:
            return code
        if self.link_table.add(folder, link) == -1:
            return TAG_ERR_LIBACT
        rawlist = entry.get('rawlist')
        if rawlist and tvs.os_addraw(link, rawlist) == -1:
            return TAG_ERR_LIBACT
        self.lib_update(path=folder)
        self.use_changer = True
        return TAG_ERR_OK

    def act_pending(self) -> int:
        """Apply the adds that were queued while the library was busy."""
        from resources.lib.services import pending_tasks
        if not pending_tasks.entries():
            return TAG_MNU_CANCEL
        xbmc.log(f'[{TAG_PAR_SCRIPT_ID}] {tl(TAG_TTL_SERVICE_PENDING)}',
                 xbmc.LOGINFO)
        applied, failed = pending_tasks.apply_all(self._apply_one)
        if not applied and not failed:
            return TAG_MNU_CANCEL
        if applied and self.lockal_changes_now() \
                and addon.USESYNC and self.dbx.is_authorize():
            # `changer` is not consulted for a tagged action, so the change
            # the queue just made asks for its own sync
            self._request_sync()
        self.flush_scans()
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}] queued adds: applied={applied} '
            f'failed={failed}', xbmc.LOGINFO,
        )
        if failed:
            GUI.msgf(tl(TAG_TTL_NM) % addon.name,
                     tl(TAG_ERR_PENDING) % failed, nottype=GUI.NOT_WARNING)
        elif not self.background:
            GUI.msg(tl(TAG_TTL_NM) % addon.name, tl(TAG_ERR_OK_PENDING) % applied)
        return TAG_MNU_CANCEL

    def act_stopsrv(self) -> int:
        if DOS.file('stopsrv', addon.profile, Empty) == -1:
            errord(TAG_ERR_LIBACT)
            return TAG_MNU_BACKMAIN
        return TAG_MNU_CANCEL

    def act_startsrv(self) -> int:
        # guard against a double run: the loop writes srvstatusv='true' only
        # on its first iteration (up to 10s), so the flag is claimed here
        # synchronously - two rapid clicks must not spawn two loops
        if addon.SRVSTATUSV:
            return TAG_MNU_CANCEL
        from resources.lib.services import srv
        try:
            addon.addon.setSetting('srvstatusv', 'true')
        except Exception:
            pass  # best-effort: the loop re-asserts the flag itself
        try:
            GUI.Thrd(srv.service, True)
        except Exception:
            try:
                addon.addon.setSetting('srvstatusv', 'false')
            except Exception:
                pass
            raise
        return TAG_MNU_CANCEL

    def act_donothing(self) -> int:
        return TAG_MNU_CANCEL

