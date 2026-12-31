# resources/lib/services/srv.py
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
########## MAIN SERVICE (logic of service.py entry point):

### Import modules ...
import context_ex as context
import lfm_service, deb
import json
import time, xbmcvfs, xbmc
from typing import Any, Callable
from resources.lib.services import watch_events
from resources.lib.services import pending_tasks
# Thrd import removed - runtime uses context.GUI.Thrd; the name here was only for stringified annotations
from resources.lib.constants import (
    FRead,
    TAG_ACT_SKIP_ON_STARTUP,
    TAG_ACT_SYNC,
    TAG_ACT_WATCHSYNC,
    TAG_PAR_SYNCDONE_FILE,
    TAG_PAR_SYNCREQ_FILE,
    TAG_SET_RUN,
    TAG_SET_STOP,
    TAG_TTL_SERVICE_BACKUP,
    TAG_TTL_SERVICE_DISABLED,
    TAG_TTL_SERVICE_EMERGENCY,
    TAG_TTL_SERVICE_END,
    TAG_TTL_SERVICE_ERROR,
    TAG_TTL_SERVICE_SCAN,
    TAG_TTL_SERVICE_START,
    TAG_TTL_SERVICE_SYNC,
)

### Define ...
MSG_START = 'Main service started'
MSG_END = 'Main service stopped'
msg_e_exit = 'Emergency exit was detected. Background process %s will be skipped'
MSG_PROCESS_ERROR = 'Background process ERROR'

# adnname is built lazily on first use (same crash shape as PBTYPES_LIST):
# building it at import time via tl() crashed the service on import
# when a translation was missing.
def get_adnname() -> str:
    try:
        return context.tl(context.TAG_TTL_NM) % (context.addon.name)
    except TypeError:
        # missing/broken translation (no placeholder): degrade to the plain name
        return context.addon.name


def _tmsg(tag: int, fallback: str, *args: object) -> str:
    """Localize a service message while keeping a safe English fallback."""
    try:
        value = context.tl(tag)
        if not isinstance(value, str) or not value or value.isdigit():
            value = fallback
        return value % args if args else value
    except (AttributeError, TypeError, ValueError):
        return fallback % args if args else fallback


### Log message ...
def log(event):
    xbmc.log(f'[{context.addon.id}] >> {event}', xbmc.LOGINFO)


# The two actions that write watched state into the video database.  They must
# not run while Kodi is scanning that same library: both processes then sit on
# the same SQLite file and the same SD card, and the scan drops to about half
# its rate while the status apply runs.  A scan is a normal Kodi activity
# (startup scan, a menu "update library", the addon's own action 10201), and
# the request that waits here is not lost: the sync keeps it until a run
# actually finishes (`syncdone`).
_SYNC_ACTIONS = frozenset((TAG_ACT_SYNC, TAG_ACT_WATCHSYNC))


def _library_is_scanning() -> bool:
    """Whether Kodi is scanning the video library right now."""
    try:
        return bool(xbmc.getCondVisibility('Library.IsScanningVideo'))
    except Exception:
        return False


class _WatchMonitor(xbmc.Monitor):
    """Kodi's monitor, plus the watched-state announcements.

    A click in the UI arrives as
    `VideoLibrary.OnUpdate {"item": {"id", "type"}, "playcount": N}` - the exact
    row and count at the moment it happened, which is the one clock an unmark
    has.  The observation is written to the pending file (see watch_events) and
    the next sync stamps the record with it.
    """

    def onNotification(self, sender, method, data):
        try:
            if method not in ('VideoLibrary.OnUpdate', 'VideoLibrary.OnMarkWatched'):
                return
            # Kodi hands the payload over as the JSON text of the announcement,
            # not as a dict (a dict is accepted too, so a build that changes that
            # does not silence the observation again)
            payload = data
            if isinstance(payload, (str, bytes)):
                try:
                    payload = json.loads(payload)
                except (ValueError, TypeError):
                    return
            if not isinstance(payload, dict):
                return
            item = payload.get('item') or {}
            kind = item.get('type')
            playcount = payload.get('playcount')
            if kind not in ('episode', 'movie') or playcount is None:
                return
            watch_events.observe(kind, int(item.get('id') or 0), int(playcount))
        except Exception as error:
            log(f'watch announcement ignored: [{error}]')


### Action class ...
class CAction:

    def __init__(
        self, act_id: int, startup: bool,
        skip: Callable[[], bool],
        event_time: Callable[[], int],
        log_msg: str, *args: Any, pending: Callable[[], bool] | None = None,
    ) -> None:
        self.timer: float = time.time()
        self.act_id = act_id
        self.log_msg = log_msg
        self.startup = startup
        self.skip = skip
        self.event_time = event_time
        self.args = args
        # "the work is being asked for right now" - the sync action uses it to
        # run as soon as the library has been quiet, instead of waiting out its
        # ten-minute cadence (see sync_requested)
        self.pending = pending
        # explicit runs (bckupex) must bypass the emergency-exit
        # suppression even if a backup completed recently
        self.force = False
        # consecutive PlgMain failures (backoff): a persistently crashing
        # action must not respawn every tick with a toast and an _errors_
        # entry; after MAX_FAILURES it stays disabled until restart
        self.failures = 0
        self.disabled = False
        self.MAX_FAILURES = 3
        # lost startup-guard races: the service starts every action at once
        # and one wins the guard, so the losers must come back shortly rather
        # than a full interval later (a backup of a small library finishes in
        # milliseconds, yet the sync then waited 10 minutes and the addon
        # looked idle).  Bounded so a genuinely busy guard still degrades to
        # the normal cadence instead of polling forever.  Kept out of
        # `timer` on purpose: that is the action's own cadence and the
        # did-not-run contract requires it to stay untouched.
        self.race_losses = 0
        self.race_due_at = 0.0
        # the moment the race was lost: a retry is only owed when this action's
        # own work was NOT done after that moment
        self.race_lost_at = 0.0
        # the moment THIS action stamped LAACTT for itself. A stamp in the file
        # that is newer than it belongs to another path (the menu or the thread a
        # change spawns), so the work is already done and the cadence run is a
        # repeat of it.
        self.stamped_at = 0.0
        self.MAX_RACE_LOSSES = 3
        self.RACE_RETRY_SEC = 30
        # the scan deferral is logged once per wait, not once per tick
        self.deferred_for_scan = False

    def is_due(self, now: float | None = None) -> bool:
        """Single rule for "should this action run right now".

        Both the service spawn loop and __call__ ask exactly this question.
        Two copies of the condition drift: a copy without `race_due_at` makes a
        lost guard race schedule a short retry that nothing honours, and the
        loser sits out a full interval.  One rule, one place to change.
        """
        if self.disabled: return False
        now = time.time() if now is None else now
        if self.startup: return True
        if now - self.timer >= self.event_time() * 60: return True
        if self.pending is not None and self.pending() and not self.race_due_at:
            # a lost guard race already scheduled this action's retry: the
            # pending hook must not turn that retry into a poll every tick
            return True
        return bool(self.race_due_at) and now >= self.race_due_at

    def __call__(self) -> None:
        if self.is_due():
            if self.skip(): return

            if self.act_id in _SYNC_ACTIONS and _library_is_scanning():
                # The scan owns the database and the SD card; writing thousands
                # of status rows into the same library makes both slower (see
                # the note on _SYNC_ACTIONS).  `timer` is deliberately left
                # alone: this is a wait, not a run, so the action is due again
                # on the next tick and starts as soon as the scan ends.
                if not self.deferred_for_scan:
                    log(f'Action {self.act_id} waits for the video library scan')
                    self.deferred_for_scan = True
                return
            self.deferred_for_scan = False

            if self.startup and not self.force and context.EmgrControl().is_emgr_exit(
                    self.act_id, self.event_time() * 60, _service_started_at):
                log(_tmsg(TAG_TTL_SERVICE_EMERGENCY, msg_e_exit, self.act_id))
                self.startup = False
                return

            # A scheduled retry is a run that did not happen because the guard
            # was held.  It is only owed when this action's own work was NOT done
            # after the moment the race was lost.  The cooldown was consulted on
            # the startup branch only, so a loser came back RACE_RETRY_SEC later
            # and did the winner's work again: the service's sync action lost the
            # guard to the backup at 12:48:10, a manual sync ran 12:48:34-12:48:46
            # and stamped this action, and the retry came at the next tick
            # (12:48:50) and ran the same sync a second time.
            if (self.race_due_at and not self.force and context.EmgrControl().ran_after(
                    self.act_id, self.race_lost_at, _service_started_at)):
                log(f'Action {self.act_id} was done while the guard was held, retry skipped')
                self.race_due_at = 0.0
                self.race_lost_at = 0.0
                return

            # The same rule on the normal cadence. A change runs the sync in a
            # thread of its own so the addon gives the lock back, and that thread
            # stamped nothing: the service came back on its timer 60-70 seconds
            # later and ran the same sync a second time, finding nothing to
            # transfer. The stamp this action wrote for itself is what tells its
            # own work from another path's work; with no stamp of its own in this
            # process there is nothing to compare against, and the startup
            # cooldown above is what covers that case.
            if self.stamped_at and not self.force and context.EmgrControl().ran_after(
                    self.act_id, self.stamped_at, _service_started_at, strict=True):
                log(f'Action {self.act_id} was done by another path, skipped')
                self.timer = time.time()
                self.startup = False
                # The acknowledged work is consumed.  Without this the same
                # foreign stamp is read as fresh work on every later tick, and
                # the action never runs again: box 3, sync action 10213, was
                # skipped at 19:29 (right: the background sync stamped at
                # 19:24:28), then at 19:39, 19:49 and 19:59 with nothing done
                # in between - the stamp in LAACTT never moved.
                self.stamped_at = time.time()
                return

            for arg in self.args:
                if arg == TAG_ACT_SKIP_ON_STARTUP:
                    if self.startup: break
                    else: continue
                if not arg(): return

            if self.log_msg:
                # an action with no message is silent when it has nothing to
                # do (the queue action runs once a minute)
                log(self.log_msg)
            previous_background = getattr(context, 'is_background', lambda: False)()
            set_background = getattr(context, 'set_background', None)
            if callable(set_background):
                set_background(True)
            try:
                context.PlgMain(self.act_id)
            except Exception:
                # delete only the lock here - the old remover()
                # also destroyed a pending stopsrv command and a li_dump
                r_file = context.DOS.join(context.addon.profile, context.TAG_PAR_STRARTF)
                owner_file = context.DOS.join(context.addon.profile, context.TAG_PAR_STRARTF_OWNER)
                release = getattr(context.PlgMain, 'release_lock_if_owned', None)
                released = (release(r_file, owner_file,
                                    getattr(context.PlgMain, 'last_lock_token', ''))
                            if callable(release) else False)
                if released is not True and not context.DOS.exists(owner_file):
                    context.DOS.delf(r_file)
                context.GUI.msgf(get_adnname(), _tmsg(TAG_TTL_SERVICE_ERROR, MSG_PROCESS_ERROR), context.GUI.NOT_ERROR)
                deb.addraise(context.DOS.join(context.addon.profile, lfm_service.error_file))
                self.failures += 1
                if self.failures >= self.MAX_FAILURES:
                    log(f'Action {self.act_id} failed {self.failures} times in a row, disabled until service restart')
                    self.disabled = True
                raise
            finally:
                if callable(set_background):
                    set_background(previous_background)

            # PlgMain may have returned early (lock taken by
            # another process / lib missing) - the work did NOT happen,
            # do not reset the timer and do not record LAACTT
            if not context.PlgMain.last_run:
                log(f'Action {self.act_id} skipped (PlgMain did not run)')
                # A lost guard race must not leave `startup` armed: the
                # service loop respawns an armed action on every tick (10s),
                # so the loser kept re-contesting the guard, spamming the log
                # and stealing it back from manual menu actions.  The action
                # now falls back to its normal timer cadence.
                self.startup = False
                self.race_losses += 1
                if self.race_losses <= self.MAX_RACE_LOSSES:
                    # ...but not straight to a full interval either: come back
                    # shortly so the next attempt lands just after the winner
                    # releases the guard.  `timer` stays untouched.
                    self.race_lost_at = time.time()
                    self.race_due_at = self.race_lost_at + self.RACE_RETRY_SEC
                return

            self.timer = time.time()
            self.startup = False
            self.failures = 0
            self.race_losses = 0
            self.race_due_at = 0.0
            self.race_lost_at = 0.0

            context.EmgrControl().set_laactt(self.act_id)
            # Recorded after the write, so this action's own stamp is never read
            # as another path's work.
            self.stamped_at = time.time()

    ### Skip functions ...


def skip() -> bool:
    return context.DOS.exists(context.DOS.join(context.addon.profile, context.TAG_PAR_STRARTF))


def remover() -> None:
    r_file = context.DOS.join(context.addon.profile, context.TAG_PAR_STRARTF)
    owner_file = context.DOS.join(context.addon.profile, context.TAG_PAR_STRARTF_OWNER)
    stale_cleanup = getattr(context.PlgMain, 'clear_stale_startup_lock', None)
    stale_cleared = stale_cleanup() if callable(stale_cleanup) else False
    # A live owner sidecar is a hard stop.  Legacy lock files without a
    # sidecar retain the historical startup cleanup behavior.
    if stale_cleared is not True and not context.DOS.exists(owner_file):
        context.DOS.delf(r_file)
    r_file = context.DOS.join(context.addon.profile, lfm_service.ITD_FILE)
    context.DOS.delf(r_file)
    r_file = context.DOS.join(context.addon.profile, 'stopsrv')
    context.DOS.delf(r_file)


def _reset_srvstatus() -> None:
    # Clear the running flag on early-exit paths too: a hard service death
    # would leave srvstatusv='true' forever, and the settings Start/Stop
    # buttons stay dead until a Kodi restart.
    try:
        context.addon.addon.setSetting('srvstatusv', 'false')
    except Exception:
        pass  # best-effort: settings may be unavailable at this point


def provider_authorized() -> bool:
    """Return the effective auth state for the selected sync provider.

    The state is the token record, not the settings flag.  `CAddon.sync_flag()`
    reads the record and brings the flag it shows in the settings screen in
    step with it, so a box whose token is valid does not stay hidden behind a
    flag that only the connect button ever wrote.  With no token files at all
    the flag is all there is - the legacy profile contract and the service's
    existing startup contract.
    """
    return context.addon.sync_flag()


# How long the library has to stay quiet after the last change before the
# requested sync runs.  A series is added season by season: a run between two
# seasons is a run for nothing, it takes the cloud lock and it makes the next
# add meet the lock of the previous run.  The service asks once per ten-second
# tick, so the run lands 60-70 seconds after the last change.
SYNC_REQUEST_QUIET_SEC = 60.0


def sync_requested(now: float | None = None) -> bool:
    """Whether a library change is waiting for a sync.

    `context_ex.PlgMain._request_sync` writes the marker with the time of the
    change when an action that changed the library completes.  The service's
    sync action asks this on every tick, so several seasons added in a row
    collapse into one run: the marker is rewritten by every season and the
    run happens only after the quiet window has passed.

    The request is answered by a run that FINISHED (`syncdone`, written by
    `DbxSync.sync`), not by one that merely started: a run refused the cloud
    lock, or unable to connect, must leave the change pending - otherwise the
    change waits for the ten-minute timer and looks lost.
    """
    if not context.addon.AUTOSYNC or not provider_authorized():
        # nothing would run the sync: do not wake the action on every tick
        return False
    raw = context.DOS.file(TAG_PAR_SYNCREQ_FILE, context.addon.profile,
                           f_type=FRead)
    if not isinstance(raw, str):
        return False
    try:
        requested = float(raw.strip())
    except (TypeError, ValueError):
        return False  # a corrupt marker must not run the sync forever
    now = time.time() if now is None else now
    if now - requested < SYNC_REQUEST_QUIET_SEC:
        return False
    return _last_sync_done() < requested


def _last_sync_done() -> float:
    """When the last sync run finished, 0.0 when none did."""
    raw = context.DOS.file(TAG_PAR_SYNCDONE_FILE, context.addon.profile,
                           f_type=FRead)
    if not isinstance(raw, str):
        return 0.0
    try:
        return float(raw.strip())
    except (TypeError, ValueError):
        return 0.0


def _service_status_guard(fn):
    def wrapped(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        finally:
            _reset_srvstatus()
    return wrapped


# Wall-clock of the current service run.  LAACTT timestamps persist in the
# profile across Kodi restarts, so without a session boundary a quick
# restart lets the previous session's cooldown suppress this session's
# startup run - the addon then looks like it "does nothing" until the
# interval expires.  Set once when the service starts.
_service_started_at: float = 0.0


### Main ...
@_service_status_guard
def service(report: bool = False, t0: float | None = None) -> None:
    ## Check Allow services option ...
    if not context.addon.USESRV:
        log(_tmsg(TAG_TTL_SERVICE_DISABLED,
                   'Service disabled by setting (usesrv=false)'))
        _reset_srvstatus()
        return

    ## SEC : Service termination: check BEFORE the startup
    ## remover() eats it - "create file, restart Kodi" must work
    if xbmcvfs.exists(context.DOS.join(context.addon.profile, 'stopsrv')):
        context.DOS.delf(context.DOS.join(context.addon.profile, 'stopsrv'))
        log("SEC file 'stopsrv' found before start - service not started")
        _reset_srvstatus()
        return

    ## SEC : Skip cleaning ...
    if not xbmcvfs.exists(context.DOS.join(context.addon.profile, 'nocln')): remover()
    else: context.DOS.delf(context.DOS.join(context.addon.profile, 'nocln'))

    ## SEC : Exit (don't allow services) ...
    if xbmcvfs.exists(context.DOS.join(context.addon.profile, 'nos')):
        log("SEC file 'nos' found - services disabled")
        _reset_srvstatus()
        return

    ## Load monitor ...
    monitor = _WatchMonitor()

    ## SEC : Backup and exit ...
    _terminate = False
    _bckup_on_startup = context.addon.BKUPSTARTUP
    if xbmcvfs.exists(context.DOS.join(context.addon.profile, 'bckupex')):
        context.DOS.delf(context.DOS.join(context.addon.profile, 'bckupex'))
        _bckup_on_startup = True
        _terminate = True

    ## Create background processes (Args after TAG_ACT_SKIP_ON_STARTUP - ignored on sturtup) ...
    global _service_started_at
    _service_started_at = time.time()
    # CAction needs callables so timer values and enable flags are re-read
    # on every tick (settings may change while the service runs) ...
    def _bcktime() -> int: return context.addon.BKUPTIME
    def _bckauto() -> bool: return context.addon.BKUPAUTO
    def _autime() -> int: return context.addon.AUTIME
    def _silent() -> bool: return context.addon.SILENTUPD
    def _shadow() -> bool: return context.addon.ALLOWSHADOW
    def _synctime() -> int: return context.addon.AUTOSYNCTIME
    def _acsstkn() -> bool: return provider_authorized()
    def _autosync() -> bool: return context.addon.AUTOSYNC

    backup = CAction(
        10209, _bckup_on_startup, skip,
        _bcktime, _tmsg(TAG_TTL_SERVICE_BACKUP, 'Backup creating started ...'),
        TAG_ACT_SKIP_ON_STARTUP, _bckauto,
    )
    backup.force = _terminate  # bckupex must bypass the emergency-exit suppression
    shadowupd = CAction(
        10201, context.addon.STARTUPSHAD, skip,
        _autime, _tmsg(TAG_TTL_SERVICE_SCAN, 'Background scanning started ...'),
        _silent, TAG_ACT_SKIP_ON_STARTUP, _shadow,
    )
    sync = CAction(
        10213, context.addon.STRTUPSYNC, skip,
        _synctime, _tmsg(TAG_TTL_SERVICE_SYNC, 'Synchronization started ...'),
        _acsstkn, TAG_ACT_SKIP_ON_STARTUP, _autosync,
        # a change of the library asks for a run of its own; the quiet window
        # collapses the seasons added in a row into one run
        pending=sync_requested,
    )
    # Adds the user made while the library was busy.  The action takes the
    # guard like any other run, so it waits on its own cadence until the
    # scan/sync/update that blocked the add is done.  One minute, not the
    # five of a provider retry: an empty queue costs one file read, and the
    # user should not wait for a free library any longer than that.
    # `skip` refuses the run before the guard and the lock files: an empty
    # queue must not cost a lock write every minute on an SD card.
    pending = CAction(
        10218, False, lambda: not pending_tasks.entries(), lambda: 1, '',
    )
    pending.timer = 0.0  # due on the first tick, whatever the queue holds

    ## Define LFM, per-action worker threads (the old single-slot
    ## rotation let one hung worker starve all other timers for its whole
    ## duration - now each action runs in its own thread when due) ...
    LFM: Any | None = None
    threads: dict = {backup: None, sync: None, shadowupd: None, pending: None}

    ## Set LFM terminator ...
    lfmstop = False

    def is_lfm_stop(): return lfmstop

    ## Log start ...
    log(_tmsg(TAG_TTL_SERVICE_START, MSG_START))
    if t0 is not None:
        log(f'Service ready in {time.perf_counter() - t0:.2f}s (imports + init)')
    if report: context.GUI.msg(get_adnname(), _tmsg(TAG_TTL_SERVICE_START, MSG_START))

    ## Start service ...
    while not monitor.abortRequested():
        ## Check Allow services option ...
        if not context.addon.USESRV: break

        ## SEC : Service termination ...
        if xbmcvfs.exists(context.DOS.join(context.addon.profile, 'stopsrv')):
            context.DOS.delf(context.DOS.join(context.addon.profile, 'stopsrv'))
            break

        ## Set service 'Running' status ...
        if not context.addon.SRVSTATUSV or context.addon.SRVSTATUS != context.addon.tlraw(TAG_SET_RUN):
            context.addon.addon.setSetting('srvstatusv', 'true')
            context.addon.addon.setSetting('srvstatus', context.addon.tlraw(TAG_SET_RUN))

        ## Start (Stop) Launching from memory (LFM) Service ...
        if context.addon.USELFM:
            lfmstop = False
            if LFM is not None and not LFM.is_alive(): LFM = None  # Start LFM if it stopped
            if LFM is None: LFM = context.GUI.Thrd(lfm_service.service, is_lfm_stop, report)  # Create and start LFM
        else: lfmstop = True  # Stop LFM (report is only read at LFM start)

        ## Run background processes by timer (per-action threads) ...
        for act, thrd in list(threads.items()):
            if thrd is not None and not thrd.is_alive():
                threads[act] = None
            if threads[act] is None and act.is_due():
                threads[act] = context.GUI.Thrd(act)
                if act is backup and _terminate: break

        if _terminate: break

        ## Check exit ...
        if monitor.waitForAbort(10): break

    ## Wait LFM stopping (bounded: a worker stuck on a dialog or a
    ## stalled player must not block service exit forever) ...
    lfmstop = True
    wtime = 0
    while LFM is not None and LFM.is_alive():
        if wtime > 30:
            log('LFM thread still alive after 30s, abandoning')
            break
        # abortable sleep: a plain time.sleep here delayed Kodi
        # shutdown until the bound expired even when abort was requested
        if monitor.waitForAbort(1): break
        wtime += 1
    ## Wait sub processes stopping (bounded per action) ...
    for act, thrd in threads.items():
        wtime = 0
        while thrd is not None and thrd.is_alive():
            if wtime > 60:
                log(f'Background thread {act.act_id} still alive after 60s, abandoning')
                break
            if monitor.waitForAbort(1): break
            wtime += 1

    ## End service (log end) ...

    ## Set service 'Stopped' status ...
    if context.addon.addon is not None:
        context.addon.addon.setSetting('srvstatusv', 'false')
        context.addon.addon.setSetting('srvstatus', context.addon.tlraw(TAG_SET_STOP))
        log(_tmsg(TAG_TTL_SERVICE_END, MSG_END))

    # No "stopped" toast when Kodi itself is shutting down
    if not monitor.abortRequested():
        context.GUI.msg(get_adnname(), _tmsg(TAG_TTL_SERVICE_END, MSG_END))
