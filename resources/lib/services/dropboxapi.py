# resources/lib/services/dropboxapi.py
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
########## DROPBOX ATL API (v2 thin client, no SDK):

### Import modules ...
from resources.lib.services.dbxv2 import DbxAuthError, DbxClient, DbxError, DbxNotFound
from resources.lib.constants import BACKSLASH, Empty, FRead, FORWARDSLASH, FWrite, TAG_PAR_SCRIPT_ID
from resources.lib.constants import TAG_PAR_DBXAPPKEY, TAG_PAR_DBXACCESSTOKEN_FILE
from resources.lib.constants import MAX_RETRY_AFTER
from resources.lib.utils.tools import wait
from resources.lib.kodi.un import LIB, addon
from typing import Any, Callable
from concurrent.futures import ThreadPoolExecutor
import json
import threading
import time
import xbmc
import xbmcvfs
import resources.lib.repositories.dos as DOS


### DBX decorators (module level: plain functions, not methods) ...
def progress_setmsgdecorator(msgn):
    def _inside_decorator(decfunct):
        def _set_msg(*args, **kwargs):
            self = args[0]
            self.progmsg = self.prog_msgs[msgn]
            if self.progstepfnc is not None: self.progstepfnc(self.progmsg, blank=True)
            result = decfunct(*args, **kwargs)
            self.progmsg = self.progmsgdefault
            return result

        return _set_msg

    return _inside_decorator


def progress_decorator(decfunct):
    def _use_progress(*args, **kwargs):
        self = args[0]
        if self.progstepfnc is not None: self.progstepfnc(self.progmsg)
        return decfunct(*args, **kwargs)

    return _use_progress

def limit_decorator(decfunct):
    def _try_by_limit(*args, **kwargs):
        self = args[0]
        try:
            return self._retry_call(decfunct, *args, **kwargs)
        except (DbxError, OSError) as err:
            # the raise_report dialog points at kodi.log - keep the promise
            xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][dropboxapi] call failed: [{err}]', xbmc.LOGWARNING)
            self.raise_report()
            raise

    return _try_by_limit


### Bulk transfer: bounded parallelism for many small files ...
BULK_WORKERS = 8
BULK_PROGRESS_EVERY = 25
# Pause the whole pool when the provider throttles us.  The backoff of a
# single worker is not enough: with eight workers the burst continues and
# the limiter keeps answering 429 until the batch dies.
THROTTLE_PAUSE = 15.0
# Request pacing.  The provider throttles the whole account, so the pool
# has to settle on a rate it can carry: the floor is the steady rate, a
# 429 doubles the interval and successes decay it back.
MIN_REQUEST_INTERVAL = 0.25
MAX_REQUEST_INTERVAL = 30.0


def _rate_of(client) -> float:
    """Request interval of a transport, tolerant of a half-built one."""
    value = getattr(client, '_interval', MIN_REQUEST_INTERVAL)
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return MIN_REQUEST_INTERVAL
    return float(value)


# The slot reservation must be atomic - without it every worker reads the
# same timestamp and they all fire at once.
_PACE_LOCK = threading.Lock()
# How often a throttled item is re-queued before the batch gives up.  Each
# attempt already carries the transport's own retry budget, so this is the
# outer safety net, not the first line of defence.
BULK_ITEM_RETRIES = 3
# read-ahead bound: bytes are staged per chunk, never for the whole tree
# (20k files must not spike tens of MB on 256MB boxes)
BULK_READ_CHUNK = 100


class _BulkAborted(Exception):
    """Cooperative pool cancellation: raised by not-yet-started workers
    after the batch already failed (never surfaces to the caller - the
    real error always comes first in submission order)."""


def _guarded_call(stop, fn, item):
    if stop.is_set():
        raise _BulkAborted()
    return fn(item)


### DBX Main Class ...
def _auth_stage(stage: str) -> None:
    """Report one provider-authorization stage.

    The credential-bearing functions must stay free of xbmc.log/print
    (tests/test_auth.py::test_no_logging_in_auth_paths), so the flow reports
    its progress through this helper instead.  Only a fixed stage name is
    ever passed - never a code, verifier, URL or token.
    """
    xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][auth] {stage}', xbmc.LOGINFO)


class DropboxConnect():

    def __init__(self, limit_time, limit_count, raise_report) -> None:
        # BYOK: the app key is the user's own (the settings value).  A box
        # that was linked before BYOK keeps the key its stored token was
        # issued to, so the switch needs no re-authorization; a new box
        # with no key at all cannot authorize until one is entered.
        byok = addon.DBXAPPKEY.strip()
        self.app_key = byok if byok else TAG_PAR_DBXAPPKEY
        # refresh tokens live in the addon profile, never in LIB.lib (R-1):
        # LIB.lib is user data (media library, backups), the profile is
        # credentials
        self.token_path = addon.profile
        self.token_file = TAG_PAR_DBXACCESSTOKEN_FILE
        self._migrate_token_file(LIB.lib)
        if not self.app_key:
            self.app_key = self._token_app_key()
        self._v2 = DbxClient(self.app_key)
        self._refresh = self.load_refresh_token()
        self._access: Any = Empty
        self._access_expires_at = 0.0
        self._refresh_lock = threading.Lock()

        self.limit_time = limit_time
        self.limit_count = limit_count
        self.raise_report = raise_report

        self.progstepfnc: Callable[..., Any] | None = None
        self.progmsgdefault = Empty
        self.progmsg = self.progmsgdefault
        self.prog_msgs: list = []

    def _migrate_token_file(self, legacy_dir: str) -> None:
        # One-time move of the token file from the legacy LIB.lib location
        # into the addon profile. Best-effort: never blocks construction.
        try:
            if DOS.compath(legacy_dir, self.token_path):
                return  # degenerate config: same dir, nothing to move
            old = DOS.join(legacy_dir, self.token_file)
            new = DOS.join(self.token_path, self.token_file)
            if DOS.exists(new) or not DOS.exists(old):
                return  # already migrated or nothing to migrate
            content = DOS.file2(old, f_type=FRead)
            if not isinstance(content, str) or not content:
                return  # garbage stays put; the user simply re-auths
            DOS.mkdirs(self.token_path)
            if not isinstance(DOS.file2(new, content, f_type=FWrite, f_rew=True), str):
                return  # write failed: leave the legacy file in place
            DOS.delf(old)
        except Exception as err:
            xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][dropboxapi] token migrate err: [{err}]', xbmc.LOGWARNING)

    def _apply_token_set(self, token_set: dict) -> None:
        # refresh responses carry no refresh_token (it stays valid) -
        # overwriting with Empty here bricked every later refresh
        if token_set.get('refresh_token'):
            self._refresh = token_set['refresh_token']
        self._access = token_set['access_token']
        try:
            expires_in = float(token_set.get('expires_in', 14400))
        except (TypeError, ValueError):
            expires_in = 14400.0
        self._access_expires_at = time.time() + expires_in - 60.0

    def _store_refresh(self, token_set: dict) -> bool:
        previous = (self._refresh, self._access, self._access_expires_at)
        try:
            self._apply_token_set(token_set)
            payload = json.dumps({'refresh_token': self._refresh, 'app_key': self.app_key})
            result = DOS.file(self.token_file, self.token_path, payload,
                              f_type=FWrite, f_rew=True)
        except (OSError, TypeError, ValueError):
            self._refresh, self._access, self._access_expires_at = previous
            return False
        if result == -1:
            self._refresh, self._access, self._access_expires_at = previous
            return False
        return True

    def _refresh_access(self) -> None:
        with self._refresh_lock:
            # Another bulk worker may have refreshed while this one waited.
            if self._access and time.time() < self._access_expires_at:
                return
            data = self._v2.refresh(self._refresh)
            self._apply_token_set(data)

    def _auth_token(self) -> str:
        if not self._refresh:
            raise DbxAuthError('not authorized')
        if not self._access or time.time() >= self._access_expires_at:
            self._refresh_access()
        return self._access

    def _rate(self) -> float:
        """Current request interval, tolerant of a half-built transport."""
        return _rate_of(self)

    def _pace(self) -> None:
        """Keep the request rate under the provider's limit.

        A pause only helps the worker that got refused.  The others keep
        the burst going, the limiter stays angry and the whole batch
        walks into 429.  The start times are shared, so the pool settles
        on a rate the account can actually carry.

        The slot is reserved under a lock: reading and writing the shared
        timestamp without one let all workers pass the gate at the same
        instant, which is exactly the burst the limiter refuses.
        """
        interval = _rate_of(self)
        with _PACE_LOCK:
            now = time.time()
            start = max(getattr(self, '_next_request_at', 0.0), now)
            self._next_request_at = start + interval
        delay = start - time.time()
        if delay > 0:
            wait(delay)

    def _wait_throttle(self) -> None:
        """Hold every worker back while the provider is throttling us."""
        until = getattr(self, '_throttle_until', 0.0)
        now = time.time()
        if until > now:
            wait(until - now)

    def _retry_call(self, decfunct, *args, **kwargs):
        """Retry engine without the report dialog: pool workers share the
        policy but must never touch GUI (the single report happens once,
        upstream, in the calling thread). Auth/programming bugs surface at
        once, transient transport errors back off exponentially, honoring
        the server's Retry-After when present."""
        attempt = 0
        while True:
            try:
                self._wait_throttle()
                self._pace()
                result = decfunct(*args, **kwargs)
                # decay the rate gently back towards the floor
                self._interval = max(_rate_of(self) * 0.85, MIN_REQUEST_INTERVAL)
                return result
            except DbxAuthError:
                raise
            except DbxError as err:
                if not err.retryable or attempt >= self.limit_count:
                    raise
                sleep = max(self.limit_time * (2 ** attempt), err.retry_after)
                # Honor the server's Retry-After, but never past the ceiling:
                # this runs once per file, so an unbounded sleep turned a
                # rate limit into an apparently hung sync holding every lock.
                if sleep > MAX_RETRY_AFTER:
                    sleep = MAX_RETRY_AFTER
                if err.status == 429:
                    # The whole pool is being throttled, not just this
                    # worker.  Holding back only the unlucky one keeps the
                    # burst going and the limiter angrier - until the batch
                    # dies with "bulk failed" and the upload is lost.
                    sleep = max(sleep, THROTTLE_PAUSE)
                    self._throttle_until = time.time() + sleep
                    # slow the whole pool down, not just this request
                    self._interval = min(_rate_of(self) * 2.0, MAX_REQUEST_INTERVAL)
                # Silent retries are indistinguishable from a hang - say so.
                xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][dropboxapi] retry '
                         f'{attempt + 1}/{self.limit_count} in {sleep:.0f}s '
                         f'(status {err.status}, asked {err.retry_after:.0f}s)',
                         xbmc.LOGWARNING)
                wait(sleep)
                attempt += 1
            except OSError:
                # Raw OSError has no provider status/retry contract.  Surface
                # local permission/path failures immediately; transient wire
                # errors are converted to DbxError(retryable=True) by dbxv2.
                raise

    def _call(self, method, *args, **kwargs):
        token = self._auth_token()
        try:
            return method(token, *args, **kwargs)
        except DbxAuthError:
            # stale-access race (expiry between check and server):
            # one transparent refresh, then fail fast to re-auth UI
            self._refresh_access()
            return method(self._auth_token(), *args, **kwargs)

    def Connect(self) -> bool:
        if not self._refresh:
            # A failed connect has to leave a trace either way.  The exception
            # branch below logged, this one did not: the user saw "Can't connect"
            # and the log could not say whether the token was absent or the
            # provider call failed - those are two different fixes.
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][dropboxapi] Connect err: no stored token '
                '(re-authorization required)', xbmc.LOGWARNING,
            )
            return False
        try:
            self._v2.account_info(self._auth_token())
            return True
        except Exception as err:
            xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][dropboxapi] Connect err: [{err}]', xbmc.LOGWARNING)
            return False

    def Disconnect(self) -> None:
        self._access = Empty
        self._access_expires_at = 0.0

    def disable_a_token(self) -> None:
        if not self._refresh: return  # nothing to disable
        self._v2.revoke(self._auth_token())
        self._refresh = Empty
        self._access = Empty
        self._access_expires_at = 0.0
        DOS.delf(DOS.join(self.token_path, self.token_file))

    def is_a_token(self) -> bool:
        return bool(self._refresh)

    def _token_app_key(self) -> str:
        """The app key the stored token was issued to (empty when none).

        The token file is the only place that key can come from: no key is
        compiled in and none is set, so the box that is already linked keeps
        working with the client its token belongs to.
        """
        raw = DOS.file(self.token_file, self.token_path, f_type=FRead)
        if isinstance(raw, int):
            return Empty
        try:
            data = json.loads(raw)
        except ValueError:
            return Empty
        if not isinstance(data, dict):
            return Empty
        key = data.get('app_key')
        return key if isinstance(key, str) else Empty

    def load_refresh_token(self) -> str:
        raw = DOS.file(self.token_file, self.token_path, f_type=FRead)
        if isinstance(raw, int): return Empty
        try:
            data = json.loads(raw)
        except ValueError:
            return Empty  # v1 raw token or garbage: re-auth required
        if not isinstance(data, dict): return Empty
        if data.get('app_key') != self.app_key: return Empty  # another app
        refresh = data.get('refresh_token')
        return refresh if isinstance(refresh, str) and refresh else Empty

    def authorize_dropbox(self, inbox_wnd) -> bool:
        if not self.app_key:
            # the App key of the Dropbox app is the user's own (BYOK): there
            # is no client to authorize without it
            _auth_stage('no OAuth client configured')
            return False
        authorize_url, verifier = self._v2.start_pkce()
        # the dialog itself offers the relay-vs-manual choice and owns
        # the relay lifetime; the transport only exchanges the code
        _auth_stage('dialog requested')
        code = inbox_wnd(0, authorize_url)
        ## NOTE: `code`/`verifier` are OAuth credentials - never log them
        if code:
            _auth_stage('authorization code received, exchanging')
            try: token_set = self._v2.finish_pkce(verifier, code)
            except Exception:
                _auth_stage('code exchange rejected by provider')
                inbox_wnd(2); return False
            if not token_set.get('refresh_token'):
                _auth_stage('grant carries no refresh token (online-only)')
                inbox_wnd(2); return False  # online-only grant, unusable for sync
            # the grant is accepted: persist before verifying, so a
            # transient verification failure cannot discard good tokens
            if not self._store_refresh(token_set):
                _auth_stage('token store failed')
                inbox_wnd(2)
                return False
            # fresh grant, flaky first ping: Dropbox occasionally 500s the
            # account_info right after issuing tokens - a single short
            # retry beats failing the whole auth over a hiccup
            if not self.Connect():
                wait(3.0)
                if not self.Connect():
                    _auth_stage('account verify failed after retry')
                    inbox_wnd(2); return False
            _auth_stage('authorized')
            inbox_wnd(1)
            return True
        # An empty code is either a user cancel or a phone that never
        # reached the relay.  The dialog already told those two apart and
        # showed the error page itself where it was warranted, so here the
        # outcome is only recorded - never a second error dialog.
        _auth_stage('no authorization code (cancelled, or the phone could '
                    'not reach the relay)')
        return False

    @progress_decorator
    @limit_decorator
    def put_binary(self, dbx_file: str, data: bytes) -> Any:
        """Upload raw bytes.

        The text helpers decode UTF-8, which a pack (a zip) is not.  The
        provider API itself takes bytes, so the binary path needs no
        encoding of its own.
        """
        return self._retry_call(self._call, self._v2.upload, dbx_file, data)

    def get_binary(self, dbx_file: str, local_file: str) -> int:
        """Download raw bytes to a local file.

        Written through xbmcvfs, not a raw open: the target may live on a
        VFS backend, and the VFS write is the staged one.
        """
        _meta, body = self._retry_call(self._call, self._v2.download, dbx_file)
        if DOS.is_relative(local_file):
            raise DbxError(0, 'local_write', 'relative local path: %s' % local_file)
        if not DOS.mkdirs(DOS.gettail(local_file)):
            raise DbxError(0, 'local_write', 'cannot create local directory: %s' % local_file)
        with xbmcvfs.File(local_file, 'wb') as out:
            out.write(body)
        return len(body)

    def send_file(self, local_file: str, dbx_file: str) -> None:
        content = DOS.file2(local_file, f_type=FRead)
        if not isinstance(content, str):
            raise DbxError(0, 'unreadable_local', 'cannot read: %s' % local_file)
        self._call(self._v2.upload, dbx_file, content.encode('utf-8'))

    def try_lock(self, local_file: str, dbx_file: str) -> bool:
        """Atomically create a lock; Dropbox add mode fails on an existing path."""
        content = DOS.file2(local_file, f_type=FRead)
        if not isinstance(content, str):
            # a silent False here reads as "another box holds the lock"
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][dropboxapi] lock staging read failed:'
                f' [{local_file}] got {type(content).__name__}',
                xbmc.LOGWARNING,
            )
            return False
        try:
            self._call(self._v2.upload, dbx_file, content.encode('utf-8'), False)
        except DbxError as error:
            if error.status == 409:
                return False
            raise
        return True

    @progress_decorator
    @limit_decorator
    def fetch_text(self, dbx_file: str) -> tuple[Any, str] | None:
        """Download and decode WITHOUT touching the filesystem.

        The caller owns the VFS side, so this is safe to call from a
        worker thread: the pool then does sockets only, the same way the
        upload path does.  Returns (meta, text), or None when the remote
        file does not exist.
        """
        try:
            _meta, body = self._call(self._v2.download, dbx_file)
        except DbxNotFound:
            return None
        try:
            text = body.decode('utf-8')
        except UnicodeDecodeError:
            raise DbxError(0, 'bad_encoding', 'not UTF-8 text: %s' % dbx_file)
        return _meta, text

    def get_file(self, dbx_file: str, local_file: str) -> Any:
        # No exists() pre-check: download() already 404s with DbxNotFound, and
        # the compare loop calls this once per shared key - the extra metadata
        # round trip doubled the request count and earned a rate limit.
        fetched = self.fetch_text(dbx_file)
        if fetched is None: return Empty
        _meta, text = fetched

        if not DOS.mkdirs(DOS.gettail(local_file)):
            raise DbxError(0, 'local_write', 'cannot create local directory: %s' % local_file)
        if DOS.file2(local_file, text, f_type=FWrite) == -1:
            raise DbxError(0, 'local_write', 'cannot write local file: %s' % local_file)
        return _meta

    def run_parallel(self, fn: Callable[[Any], Any], items: list,
                     step: bool = False) -> list:
        """Public entry to the bounded pool.

        The sync layer needs it to fan the per-file comparisons out; the
        pool keeps the worker count bounded and the results in submission
        order, so the first-submitted error surfaces as before.
        """
        return self._parallel_map(fn, items, step=step)

    @progress_setmsgdecorator(0)
    def copy_dir(self, from_path: str, to_path: str, move: bool = False) -> None:
        dbx_dir_list, dbx_fls_list = self.listdir(from_path)
        for drs in dbx_dir_list:
            drs_name = drs.replace(from_path, Empty)
            drs_target = self.join(to_path, drs_name)
            self.copy_dir(drs, drs_target, move=move)

        for fls in dbx_fls_list:
            fls_name = fls.replace(from_path, Empty)
            fls_target = self.join(to_path, fls_name)
            self.copy_file(fls, fls_target)
            if move: self.delete(fls)

        if move: self.delete(from_path)

    @progress_decorator
    @limit_decorator
    def copy_file(self, from_path: str, to_path: str) -> None:
        self._call(self._v2.copy, from_path, to_path)

    @progress_setmsgdecorator(1)
    def get_files_list(self, dbx_flist: list, dbx_prefix: str, local_path: str,
                       msgn: int = 1) -> None:
        """Download a list of remote files into local_path.

        The fetch runs in the bounded pool (sockets only) and the write
        happens in this thread - Kodi's VFS is not thread safe.  Serially
        this was one round trip per file, so a 1278-file library took
        about twenty minutes.
        """
        if not dbx_flist:
            return
        if self.progstepfnc is not None:
            self.progstepfnc(self.prog_msgs[msgn], blank=True)

        def worker(dbx_file):
            return self.fetch_text(dbx_file)

        for start in range(0, len(dbx_flist), BULK_READ_CHUNK):
            batch = dbx_flist[start:start + BULK_READ_CHUNK]
            for dbx_file, fetched in zip(batch, self.run_parallel(worker, batch)):
                if fetched is None:
                    continue    # gone from the cloud: nothing to write
                _meta, text = fetched
                separator = DOS.pathsep(local_path)
                local_file = DOS.join(local_path, self.convert_to_local(dbx_file, dbx_prefix, separator))
                if not DOS.mkdirs(DOS.gettail(local_file)):
                    raise DbxError(0, 'local_write', 'cannot create local directory: %s' % local_file)
                if DOS.file2(local_file, text, f_type=FWrite) == -1:
                    raise DbxError(0, 'local_write', 'cannot write local file: %s' % local_file)

    def _parallel_map(self, fn, items: list, step: bool = False) -> list:
        """Run fn(item) on a bounded pool, gathering in submission order so
        the first-submitted error surfaces exactly like the serial loop.
        fn must be GUI-free (no progress/report/dialogs - Kodi forbids them
        off the main flow); the single report happens here, once, upstream.
        Progress ticks sparsely (every BULK_PROGRESS_EVERY completions plus
        a final one) - per-file GUI updates alone cost seconds at 20k.
        Cancellation is cooperative via a stop flag: no cancel_futures
        (missing from some embedded interpreters) - on the first failure
        pending items abort on pickup and only running ones drain.
        A throttled item is re-queued instead of failing the batch: the
        provider throttles per request, so one unlucky file must not throw
        away a thousand good ones."""
        stop = threading.Event()
        total = len(items)
        out = [None] * total
        attempts = [0] * total
        pending = list(range(total))
        done = 0
        pool = ThreadPoolExecutor(max_workers=BULK_WORKERS,
                                  thread_name_prefix='dbx-bulk')
        try:
            while pending:
                batch = pending
                pending = []
                futs = [(idx, pool.submit(_guarded_call, stop, fn, items[idx]))
                        for idx in batch]
                for idx, fut in futs:
                    try:
                        out[idx] = fut.result()
                    except DbxError as err:
                        attempts[idx] += 1
                        if err.retryable and attempts[idx] < BULK_ITEM_RETRIES:
                            pending.append(idx)
                            continue
                        raise
                    done += 1
                    if step and self.progstepfnc is not None and (
                            done % BULK_PROGRESS_EVERY == 0 or done == total):
                        self.progstepfnc(self.progmsg)
            return out
        except Exception as err:
            stop.set()
            xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][dropboxapi] bulk failed: [{err}]', xbmc.LOGWARNING)
            self.raise_report()
            raise
        finally:
            pool.shutdown(wait=True)

    def _upload_pair(self, pair) -> None:
        """Pool worker: pure wire (no GUI/progress/FS) - bytes are staged
        upfront by the caller; same retry policy, report happens upstream."""
        dbx_path, data = pair
        self._retry_call(self._call, self._v2.upload, dbx_path, data)

    def _mkdir_quiet(self, dbx_dirpath: str) -> None:
        """Pool-safe mkdir core: same retry policy and conflict tolerance
        as create_dir, but no progress/report (those stay upstream)."""
        try:
            self._retry_call(self._call, self._v2.mkdir, dbx_dirpath)
        except DbxError as err:
            if 'conflict/folder' not in (err.summary or ''):
                raise

    def _send_staged(self, staged: list) -> None:
        """Upload (local_file, dbx_file) pairs in bounded read chunks: the
        pool stays fed while resident bytes stay flat regardless of library
        size. Reads stay in this thread; only sockets go to the pool."""
        for start in range(0, len(staged), BULK_READ_CHUNK):
            payloads = []
            for local_file, dbx_file in staged[start:start + BULK_READ_CHUNK]:
                content = DOS.file2(local_file, f_type=FRead)
                if not isinstance(content, str):
                    raise DbxError(0, 'unreadable_local', 'cannot read: %s' % local_file)
                payloads.append((dbx_file, content.encode('utf-8')))
            self._parallel_map(self._upload_pair, payloads, step=True)

    @progress_setmsgdecorator(2)
    def send_files_list(self, local_flist: list, local_prefix: str, dbx_dir: str) -> None:
        # new shows bring new subdirs: ensure remote parents first, shallow
        # first (mkdir creates one level only); create_dir tolerates the
        # ones already there, so no exists round-trips are needed
        staged = []
        parents = []
        for local_file in local_flist:
            dbx_file = self.join(dbx_dir, self.convert_to_dbx(local_file, local_prefix))
            staged.append((local_file, dbx_file))
            parent = dbx_file.rpartition(FORWARDSLASH)[0]
            if parent and parent not in parents:
                parents.append(parent)
        for parent in sorted(parents, key=len):
            self.create_dir(parent)
        self._send_staged(staged)

    @progress_setmsgdecorator(3)
    def delete_files_list(self, dbx_flist: list) -> None:
        for dbx_file in dbx_flist:
            self.delete(dbx_file)

    def convert_to_dbx(self, local_file: str, local_prefix: str) -> str:
        fl_nopr = local_file.replace(local_prefix, Empty)
        fl_dbx = fl_nopr.replace(BACKSLASH, FORWARDSLASH)
        if fl_dbx[0] == FORWARDSLASH: fl_dbx = fl_dbx[1:]
        return fl_dbx

    def convert_to_local(self, dbx_file: str, dbx_prefix: str, separator: str) -> str:
        fl_nopr = dbx_file.replace(dbx_prefix, Empty)
        fl_local = DOS.convpath(fl_nopr, separator)
        if fl_local[0] == separator: fl_local = fl_local[1:]
        return fl_local

    @limit_decorator
    def create_dir(self, dbx_dirpath: str) -> None:
        # upload-full rebuilds the tmp tree right after deleting it, yet a
        # concurrent run (service sync + watchsync worker threads sharing a
        # tick) or a leftover entry 409s on an existing folder - a present
        # folder is the desired end state anyway (files are overwritten), so
        # tolerate exactly path/conflict/folder; anything else still raises
        try:
            self._call(self._v2.mkdir, dbx_dirpath)
        except DbxError as err:
            if 'conflict/folder' not in (err.summary or ''):
                raise

    def _collect_send_tree(self, local_dir: str, dbx_dir: str, template=Empty) -> tuple[list, list]:
        """Walk locally, collecting (dir-paths, file-pairs); no wire yet.
        Callers sort dirs shallow-first themselves (mkdir makes one level
        only)."""
        dir_paths = []
        file_pairs = []

        def is_templ(file, template):
            for tmpl in template:
                if file.find(tmpl) != -1: return True
            return False

        def _walk(ldir, ddir):
            local_dir_list, local_fls_list = DOS.listdir(ldir)
            for drs in local_dir_list:
                lsub = DOS.join(ldir, drs)
                dsub = self.join(ddir, drs)
                dir_paths.append((lsub, dsub))
                _walk(lsub, dsub)
            for fls in local_fls_list:
                if template and not is_templ(fls, template): continue
                file_pairs.append((DOS.join(ldir, fls), self.join(ddir, fls)))

        _walk(local_dir, dbx_dir)
        return dir_paths, file_pairs

    @progress_setmsgdecorator(4)
    def send_dir(self, local_dir: str, dbx_dir: str, move: bool = False, template=Empty) -> None:
        dir_paths, file_pairs = self._collect_send_tree(local_dir, dbx_dir, template)
        # phase 2: mkdirs, then uploads via bounded chunks (flat memory on
        # low-RAM boxes); reads stay in this thread, only sockets pool
        self._parallel_map(self._mkdir_quiet,
                           sorted([dsub for _, dsub in dir_paths],
                                  key=lambda p: p.count(FORWARDSLASH)),
                           step=True)
        self._send_staged(file_pairs)
        # phase 3: move cleanup only after full success - no prod caller
        # passes move=True, and the all-or-nothing variant keeps a failed run
        # from deleting half of its local files
        if move:
            for local_fl, _dbx_fl in file_pairs:
                DOS.delf(local_fl)
            for lsub, _dsub in sorted(dir_paths,
                                      key=lambda t: t[0].count(FORWARDSLASH) + t[0].count(BACKSLASH),
                                      reverse=True):
                DOS.rmdir(lsub)
            DOS.rmdir(local_dir)

    @limit_decorator
    def listdir(self, dbx_path: str, recursive: bool = False) -> tuple[list, list]:
        return self._call(self._v2.list_folder, dbx_path, recursive)

    def walk_files(self, dbx_dir: str, template=Empty) -> list:
        def is_templ(file, template):
            for tmpl in template:
                if file.find(tmpl) != -1: return True
            return False

        # one recursive server-side walk (plus pagination) instead of a
        # list call per directory - hundreds of round trips at 200+ shows
        _dirs, dbx_fls_list = self.listdir(dbx_dir, True)
        return [fls for fls in dbx_fls_list
                if not template or is_templ(fls, template)]

    def walk_meta(self, dbx_dir: str, template=Empty) -> list:
        """Same walk as walk_files but keeps (path, size, mtime) per file
        for merge change detection. walk_files() keeps returning plain
        paths - its shape is pinned by existing callers and tests."""
        from resources.lib.utils.tools import parse_cloud_mtime

        def is_templ(file, template):
            for tmpl in template:
                if file.find(tmpl) != -1: return True
            return False

        out = []
        for entry in self._call(self._v2.list_folder_entries, dbx_dir):
            path = DbxClient._clean(entry.get('path_display') or entry.get('name') or '')
            if not path or (template and not is_templ(path, template)):
                continue
            try:
                size = int(entry.get('size') or 0)
            except (TypeError, ValueError):
                size = 0
            mtime = parse_cloud_mtime(entry.get('server_modified') or entry.get('client_modified'))
            out.append((path, size, mtime))
        return out

    def exists(self, dbx_path: str) -> bool:
        try:
            self._call(self._v2.get_metadata, dbx_path)
            return True
        except DbxNotFound:
            return False

    def file_revision(self, dbx_file: str) -> str:
        """The remote revision of a file, empty when it is not there.

        One metadata call instead of the whole document: the sync asks this
        before downloading the index (165 KB in the live library) and reads
        its local copy when the revision did not change.  `exists()` pays the
        same call and throws the answer away.
        """
        try:
            meta = self._call(self._v2.get_metadata, dbx_file)
        except DbxNotFound:
            return Empty
        if not isinstance(meta, dict):
            return Empty
        revision = meta.get('rev') or meta.get('content_hash')
        if revision:
            return str(revision)
        # a build that answers without a revision still gives a usable pair
        if meta.get('size') is not None:
            return '%s:%s' % (meta.get('size'), meta.get('server_modified') or Empty)
        return Empty

    @progress_setmsgdecorator(5)
    def get_dir(self, dbx_dir: str, local_dir: str, move: bool = False, template=Empty) -> None:
        def is_templ(file, template):
            for tmpl in template:
                if file.find(tmpl) != -1: return True
            return False

        dbx_dir_list, dbx_fls_list = self.listdir(dbx_dir)
        for drs in dbx_dir_list:
            dbx_sub_dir = drs
            local_sub_dir = DOS.join(local_dir, drs.replace(dbx_dir, Empty))
            self.get_dir(dbx_sub_dir, local_sub_dir, move, template=template)

        for fls in dbx_fls_list:
            if template and not is_templ(fls, template): continue
            local_fl = DOS.join(local_dir, fls.replace(dbx_dir, Empty))
            dbx_fl = fls
            self.get_file(dbx_fl, local_fl)
            if move: self.delete(dbx_fl)

        if move: self.delete(dbx_dir)

    def join(self, *args: str) -> str:
        return FORWARDSLASH.join(args)

    @progress_decorator
    @limit_decorator
    def delete(self, dbx_path: str) -> None:
        if not self.exists(dbx_path): return
        self._call(self._v2.remove, dbx_path)

    @limit_decorator
    def rename(self, dbx_path_name: str, dbx_new_path_name: str) -> None:
        self._call(self._v2.move, dbx_path_name, dbx_new_path_name)
