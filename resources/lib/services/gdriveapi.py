# resources/lib/services/gdriveapi.py
from __future__ import annotations
#
#     Copyright (C) 2026 Day-Anger
#     (adapted from dropboxapi.py - Dropbox ATL API)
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
########## GOOGLE DRIVE ATL API (v3 thin client, no SDK):

### Import modules ...
from resources.lib.services.gdrive import GD_FOLDER_MIME, GD_VERIFY_URL, GdAuthError, GdClient, GdError, GdNotFound
from resources.lib.constants import BACKSLASH, Empty, FRead, FORWARDSLASH, FWrite, TAG_PAR_SCRIPT_ID
from resources.lib.constants import TAG_DLG_GDWAIT, TAG_PAR_GDACCESSTOKEN_FILE, TAG_PAR_GDCLIENTID
from resources.lib.constants import TAG_PAR_GDCLIENTSECRET, TAG_TTL_GDTTL
from resources.lib.constants import MAX_RETRY_AFTER
from resources.lib.utils.tools import wait
from resources.lib.kodi.un import LIB, addon
from resources.lib.services.dropboxapi import BULK_READ_CHUNK, _PACE_LOCK, _guarded_call, _rate_of
from typing import Any, Callable
from concurrent.futures import ThreadPoolExecutor
import json
import threading
import time
import xbmc
import xbmcvfs
import xbmcgui
import resources.lib.repositories.dos as DOS

# Bounded pool for the per-file transport work.  The Google transport used
# to have no pool at all, so every file cost a serial round trip.
BULK_WORKERS = 8
BULK_PROGRESS_EVERY = 25
# Pause the whole pool when the provider throttles us, and how often a
# throttled item is re-queued before the batch gives up.
THROTTLE_PAUSE = 15.0
BULK_ITEM_RETRIES = 3
# Request pacing - see DropboxConnect.
MIN_REQUEST_INTERVAL = 0.25
MAX_REQUEST_INTERVAL = 30.0


### GD decorators (module level: plain functions, not methods) ...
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
        attempt = 0
        while True:
            try:
                self._wait_throttle()
                self._pace()
                result = decfunct(*args, **kwargs)
                self._interval = max(_rate_of(self) * 0.85, MIN_REQUEST_INTERVAL)
                return result
            # retry only TRANSIENT transport errors (auth/programming bugs
            # surface at once, not after N waits); exponential backoff,
            # honoring the server's Retry-After when present
            except GdAuthError:
                self.raise_report()
                raise
            except GdError as err:
                if not err.retryable or attempt >= self.limit_count:
                    self.raise_report()
                    raise
                sleep = max(self.limit_time * (2 ** attempt), min(err.retry_after, MAX_RETRY_AFTER))
                if getattr(err, 'status', 0) == 429:
                    # the whole pool is being throttled, not just this
                    # worker - hold every worker back or the burst keeps
                    # the limiter angry until the batch dies
                    sleep = max(sleep, THROTTLE_PAUSE)
                    self._throttle_until = time.time() + sleep
                    self._interval = min(_rate_of(self) * 2.0, MAX_REQUEST_INTERVAL)
                wait(sleep)
                attempt += 1
            except OSError:
                # A raw OSError is a local/unknown failure, not evidence of a
                # retryable provider response.  Report once and fail fast.
                self.raise_report()
                raise

    return _try_by_limit


### GD Main Class ...
class GDriveConnect():

    def __init__(self, limit_time, limit_count, raise_report) -> None:
        # BYOK: non-empty settings override the compiled OAuth client
        # (same contract as DropboxConnect.app_key)
        byok_id = addon.GDCLIENTID.strip()
        byok_secret = addon.GDCLIENTSECRET.strip()
        self.client_id = byok_id if byok_id else TAG_PAR_GDCLIENTID
        self.client_secret = byok_secret if byok_secret else TAG_PAR_GDCLIENTSECRET
        # refresh tokens live in the addon profile, never in LIB.lib (R-1)
        self.token_path = addon.profile
        self.token_file = TAG_PAR_GDACCESSTOKEN_FILE
        self._migrate_token_file(LIB.lib)
        self._v2 = GdClient(self.client_id, self.client_secret)
        self._refresh = self.load_refresh_token()
        self._access: Any = Empty
        self._access_expires_at = 0.0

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
            xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][gdriveapi] token migrate err: [{err}]', xbmc.LOGWARNING)

    def _apply_token_set(self, token_set: dict) -> None:
        # refresh responses carry no refresh_token (it stays valid) -
        # overwriting with Empty here bricked every later refresh
        if token_set.get('refresh_token'):
            self._refresh = token_set['refresh_token']
        self._access = token_set['access_token']
        try:
            expires_in = float(token_set.get('expires_in', 3600))
        except (TypeError, ValueError):
            expires_in = 3600.0
        self._access_expires_at = time.time() + expires_in - 60.0

    def _store_refresh(self, token_set: dict) -> bool:
        previous = (self._refresh, self._access, self._access_expires_at)
        try:
            self._apply_token_set(token_set)
            payload = json.dumps({'refresh_token': self._refresh, 'client_id': self.client_id})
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
        data = self._v2.refresh(self._refresh)
        self._apply_token_set(data)

    def _auth_token(self) -> str:
        if not self._refresh:
            raise GdAuthError('not authorized')
        if not self._access or time.time() >= self._access_expires_at:
            self._refresh_access()
        return self._access

    def _call(self, method, *args, **kwargs):
        token = self._auth_token()
        try:
            return method(token, *args, **kwargs)
        except GdAuthError:
            # stale-access race (expiry between check and server):
            # one transparent refresh, then fail fast to re-auth UI
            self._refresh_access()
            return method(self._auth_token(), *args, **kwargs)

    def Connect(self) -> bool:
        if not self._refresh:
            # Same contract as the Dropbox transport: every failed connect names
            # its cause in the log, so "no token" and "the call failed" are
            # distinguishable after the fact.
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][gdriveapi] Connect err: no stored token '
                '(re-authorization required)', xbmc.LOGWARNING,
            )
            return False
        try:
            self._v2.about(self._auth_token())
            return True
        except Exception as err:
            xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][gdriveapi] Connect err: [{err}]', xbmc.LOGWARNING)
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

    def load_refresh_token(self) -> str:
        raw = DOS.file(self.token_file, self.token_path, f_type=FRead)
        if isinstance(raw, int): return Empty
        try:
            data = json.loads(raw)
        except ValueError:
            return Empty  # garbage: re-auth required
        if not isinstance(data, dict): return Empty
        if data.get('client_id') != self.client_id: return Empty  # another app
        refresh = data.get('refresh_token')
        return refresh if isinstance(refresh, str) and refresh else Empty

    def authorize_gdrive(self, inbox_wnd) -> bool:
        """Device flow: show the verification URL + user code, poll until
        the user approves (or cancels / the device code expires)."""
        if not self.client_id or not self.client_secret:
            # the OAuth client of Google is the user's own (BYOK) - without
            # it the device flow can only answer invalid_client
            return False
        try:
            device = self._v2.start_device()
        except Exception:
            return False
        device_code = device.get('device_code')
        if not device_code:
            return False
        url = device.get('verification_url') or GD_VERIFY_URL
        user_code = device.get('user_code', '')
        try:
            interval = float(device.get('interval', 5) or 5)
            deadline = time.time() + float(device.get('expires_in', 1800) or 1800)
        except (TypeError, ValueError):
            interval = 5.0
            deadline = time.time() + 1800.0
        if not inbox_wnd(0, url, user_code):
            return False  # user cancelled
        # Poll with a visible progress dialog: the device code lives up to
        # `expires_in` minutes and the addon holds the double-run lock while
        # polling. Without feedback the user sees a "blocked by background
        # process" wall and no way to abort; Cancel closes the dialog and
        # releases the lock on clean exit.
        progress = xbmcgui.DialogProgress()
        msg = addon.tlraw(TAG_DLG_GDWAIT)
        if '%' in msg:  # missing .po entry falls back to the raw tag id
            msg = msg % (user_code, int((deadline - time.time()) / 60))
        progress.create(addon.tlraw(TAG_TTL_GDTTL), msg)
        while time.time() < deadline:
            if progress.iscanceled():
                progress.close()
                return False
            wait(interval)
            try:
                token_set = self._v2.poll_token(device_code)
            except GdError as err:
                if err.retryable:
                    if err.retry_after:
                        wait(err.retry_after)
                    continue  # authorization_pending / slow_down
                progress.close()
                inbox_wnd(2)
                return False
            except Exception:
                progress.close()
                inbox_wnd(2)
                return False
            if not token_set.get('refresh_token'):
                progress.close()
                inbox_wnd(2)
                return False  # online-only grant, unusable for sync
            previous = (self._refresh, self._access, self._access_expires_at)
            self._apply_token_set(token_set)
            if not self.Connect():
                self._refresh, self._access, self._access_expires_at = previous
                progress.close()
                inbox_wnd(2)
                return False
            if not self._store_refresh(token_set):
                self._refresh, self._access, self._access_expires_at = previous
                progress.close()
                inbox_wnd(2)
                return False
            progress.close()
            inbox_wnd(1)
            return True
        progress.close()
        inbox_wnd(2)
        return False

    # Dropbox-era alias: sync.py still calls authorize_dropbox; renamed to
    # authorize_gdrive when the Dropbox transport is removed (Phase 3).
    def authorize_dropbox(self, inbox_wnd) -> bool:
        return self.authorize_gdrive(inbox_wnd)

    ### Path model: Drive is ID-based, the '/' paths from sync.py are
    ### resolved component by component (root = 'root').

    def _resolve_dir(self, token: str, path: str, create: bool = False) -> str:
        """Resolve a '/' path to a Drive folder id. create=True makes
        missing components (implicit root dirs like SYNC_TMP)."""
        current = 'root'
        for comp in path.split(FORWARDSLASH):
            if not comp:
                continue
            matches = self._call(self._v2.find_by_name, current, comp, True)
            if len(matches) > 1:
                raise GdError(0, 'duplicate_path', 'multiple Drive folders: %s' % comp)
            if matches:
                current = matches[0]['id']
            elif create:
                meta = self._call(self._v2.mkdir, current, comp)
                current = meta['id']
            else:
                raise GdNotFound(path)
        return current

    def _resolve_file(self, token: str, path: str, create: bool = False) -> tuple[str, str]:
        """Split a '/' path into (parent folder id, file name)."""
        parts = path.split(FORWARDSLASH)
        name = parts[-1]
        parent = FORWARDSLASH.join(parts[:-1])
        parent_id = self._resolve_dir(token, parent, create=create)
        return parent_id, name

    def _file_id(self, token: str, path: str) -> str:
        parent_id, name = self._resolve_file(token, path)
        matches = self._call(self._v2.find_by_name, parent_id, name)
        if not matches:
            raise GdNotFound(path)
        if len(matches) > 1:
            raise GdError(0, 'duplicate_path', 'multiple Drive files: %s' % path)
        return matches[0]['id']

    def _upload_path(self, token: str, dbx_file: str, data: bytes) -> dict:
        parent_id, name = self._resolve_file(token, dbx_file, create=True)
        matches = [
            match for match in self._v2.find_by_name(token, parent_id, name)
            if match.get('mimeType') != GD_FOLDER_MIME
        ]
        if len(matches) > 1:
            raise GdError(0, 'duplicate_path', 'multiple Drive files: %s' % dbx_file)
        if matches:
            return self._v2.update_content(token, matches[0]['id'], data)
        return self._v2.upload(token, parent_id, name, data)

    def _download_path(self, token: str, dbx_file: str) -> tuple[dict, bytes]:
        file_id = self._file_id(token, dbx_file)
        return self._v2.download(token, file_id)

    def _mkdir_path(self, token: str, dbx_dirpath: str) -> dict:
        # _resolve_dir(create=True) already returns an existing folder ID or
        # creates only the missing component; calling mkdir again duplicates
        # Drive's legal same-name folders.
        return {'id': self._resolve_dir(token, dbx_dirpath, create=True)}

    def _delete_path(self, token: str, dbx_path: str) -> None:
        file_id = self._file_id(token, dbx_path)
        self._v2.remove(token, file_id)

    def _copy_path(self, token: str, from_path: str, to_path: str) -> dict:
        file_id = self._file_id(token, from_path)
        parent_id, name = self._resolve_file(token, to_path, create=True)
        matches = [
            match for match in self._v2.find_by_name(token, parent_id, name)
            if match.get('mimeType') != GD_FOLDER_MIME
        ]
        if matches:
            raise GdError(0, 'destination_exists', 'copy destination exists: %s' % to_path)
        return self._v2.copy(token, file_id, parent_id, name)

    def _rename_path(self, token: str, from_path: str, to_path: str) -> dict:
        file_id = self._file_id(token, from_path)
        meta = self._v2.get_metadata(token, file_id)
        old_parents = meta.get('parents') or []
        parent_id, name = self._resolve_file(token, to_path, create=True)
        return self._v2.update(token, file_id, name=name,
                               add_parents=parent_id,
                               remove_parents=','.join(old_parents))

    def _listdir_path(self, token: str, dbx_path: str) -> tuple[list, list]:
        folder_id = self._resolve_dir(token, dbx_path)
        dirs, fls = self._v2.list_folder(token, folder_id)
        dir_list = [self.join(dbx_path, d['name']) for d in dirs]
        fls_list = [self.join(dbx_path, f['name']) for f in fls]
        return dir_list, fls_list

    def _listdir_path_meta(self, token: str, dbx_path: str) -> tuple[list, list]:
        """Same as _listdir_path but keeps (path, size, mtime) per file
        for merge change detection. The plain variant keeps returning
        paths - its shape is pinned by existing callers and tests."""
        from resources.lib.utils.tools import parse_cloud_mtime
        folder_id = self._resolve_dir(token, dbx_path)
        dirs, fls = self._v2.list_folder(token, folder_id)
        dir_list = [self.join(dbx_path, d['name']) for d in dirs]
        meta_list = []
        for f in fls:
            try:
                size = int(f.get('size') or 0)
            except (TypeError, ValueError):
                size = 0
            meta_list.append((
                self.join(dbx_path, f.get('name') or ''),
                size,
                parse_cloud_mtime(f.get('modifiedTime')),
            ))
        return dir_list, meta_list

    ### DropboxConnect-compatible public interface ...

    @progress_decorator
    @limit_decorator
    def put_binary(self, dbx_file: str, data: bytes) -> Any:
        """Upload raw bytes.

        The text helpers decode UTF-8, which a pack (a zip) is not.
        """
        return self._retry_call(self._call, self._upload_path, dbx_file, data)

    def get_binary(self, dbx_file: str, local_file: str) -> int:
        """Download raw bytes to a local file.

        Written through xbmcvfs, not a raw open: the target may live on a
        VFS backend, and the VFS write is the staged one.
        """
        if DOS.is_relative(local_file):
            raise GdError(0, 'local_write', 'relative local path: %s' % local_file)
        _meta, body = self._retry_call(self._call, self._download_path, dbx_file)
        if not DOS.mkdirs(DOS.gettail(local_file)):
            raise GdError(0, 'local_write', 'cannot create local directory: %s' % local_file)
        with xbmcvfs.File(local_file, 'wb') as out:
            out.write(body)
        return len(body)

    def send_file(self, local_file: str, dbx_file: str) -> None:
        content = DOS.file2(local_file, f_type=FRead)
        if not isinstance(content, str):
            raise GdError(0, 'unreadable_local', 'cannot read: %s' % local_file)
        self._call(self._upload_path, dbx_file, content.encode('utf-8'))

    @progress_decorator
    @limit_decorator
    def fetch_text(self, dbx_file: str) -> tuple[Any, str] | None:
        """Download and decode WITHOUT touching the filesystem.

        The caller owns the VFS side, so this is safe to call from a
        worker thread: the pool then does sockets only.  Returns
        (meta, text), or None when the remote file does not exist.
        """
        try:
            _meta, body = self._call(self._download_path, dbx_file)
        except GdNotFound:
            return None
        try:
            text = body.decode('utf-8')
        except UnicodeDecodeError:
            raise GdError(0, 'bad_encoding', 'not UTF-8 text: %s' % dbx_file)
        return _meta, text

    def get_file(self, dbx_file: str, local_file: str) -> Any:
        fetched = self.fetch_text(dbx_file)
        if fetched is None: return Empty
        _meta, text = fetched

        if not DOS.mkdirs(DOS.gettail(local_file)):
            raise GdError(0, 'local_write', 'cannot create local directory: %s' % local_file)
        if DOS.file2(local_file, text, f_type=FWrite) == -1:
            raise GdError(0, 'local_write', 'cannot write local file: %s' % local_file)
        return _meta

    def _parallel_map(self, fn, items: list, step: bool = False) -> list:
        """Bounded pool, results in submission order - the Google transport
        had no pool at all, so the per-file loops ran strictly serial.
        fn must be GUI-free (no progress/report/dialogs): only sockets may
        run off the main thread.  A throttled item is re-queued instead of
        failing the batch."""
        stop = threading.Event()
        total = len(items)
        out = [None] * total
        attempts = [0] * total
        pending = list(range(total))
        done = 0
        pool = ThreadPoolExecutor(max_workers=BULK_WORKERS,
                                  thread_name_prefix='gd-bulk')
        try:
            while pending:
                batch = pending
                pending = []
                futs = [(idx, pool.submit(_guarded_call, stop, fn, items[idx]))
                        for idx in batch]
                for idx, fut in futs:
                    try:
                        out[idx] = fut.result()
                    except GdError as err:
                        attempts[idx] += 1
                        if getattr(err, 'retryable', False) and attempts[idx] < BULK_ITEM_RETRIES:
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
            xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][gdriveapi] bulk failed: [{err}]', xbmc.LOGWARNING)
            self.raise_report()
            raise
        finally:
            pool.shutdown(wait=True)

    def _wait_throttle(self) -> None:
        """Hold every worker back while the provider is throttling us."""
        until = getattr(self, '_throttle_until', 0.0)
        now = time.time()
        if until > now:
            wait(until - now)

    def _rate(self) -> float:
        """Current request interval, tolerant of a half-built transport."""
        value = getattr(self, '_interval', MIN_REQUEST_INTERVAL)
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return MIN_REQUEST_INTERVAL
        return float(value)

    def _pace(self) -> None:
        """Keep the request rate under the provider's limit (shared).

        The slot is reserved under a lock - reading and writing the
        shared timestamp without one let every worker pass the gate at
        the same instant, which is the burst the limiter refuses.
        """
        interval = _rate_of(self)
        with _PACE_LOCK:
            now = time.time()
            start = max(getattr(self, '_next_request_at', 0.0), now)
            self._next_request_at = start + interval
        delay = start - time.time()
        if delay > 0:
            wait(delay)

    def _retry_call(self, decfunct, *args, **kwargs):
        """Retry engine without the report dialog: pool workers share the
        policy but must never touch GUI (the single report happens once,
        upstream, in the calling thread).  Same policy as `limit_decorator`,
        which the text helpers already run through.

        `put_binary` and `get_binary` call this method, and it was missing on
        `GDriveConnect` (only `DropboxConnect` had it), so every pack upload or
        download through the Google transport raised AttributeError.
        """
        attempt = 0
        while True:
            try:
                self._wait_throttle()
                self._pace()
                result = decfunct(*args, **kwargs)
                # decay the rate gently back towards the floor
                self._interval = max(_rate_of(self) * 0.85, MIN_REQUEST_INTERVAL)
                return result
            except GdAuthError:
                raise
            except GdError as err:
                if not err.retryable or attempt >= self.limit_count:
                    raise
                sleep = max(self.limit_time * (2 ** attempt),
                            min(err.retry_after, MAX_RETRY_AFTER))
                if getattr(err, 'status', 0) == 429:
                    # The whole pool is being throttled, not just this
                    # worker.  Holding back only the unlucky one keeps the
                    # burst going and the limiter angrier.
                    sleep = max(sleep, THROTTLE_PAUSE)
                    self._throttle_until = time.time() + sleep
                    self._interval = min(_rate_of(self) * 2.0, MAX_REQUEST_INTERVAL)
                # Silent retries are indistinguishable from a hang - say so.
                xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][gdriveapi] retry '
                         f'{attempt + 1}/{self.limit_count} in {sleep:.0f}s '
                         f'(status {getattr(err, "status", 0)}, '
                         f'asked {err.retry_after:.0f}s)',
                         xbmc.LOGWARNING)
                wait(sleep)
                attempt += 1

    def run_parallel(self, fn: Callable[[Any], Any], items: list,
                     step: bool = False) -> list:
        """Public entry to the bounded pool (see DropboxConnect)."""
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
        self._call(self._copy_path, from_path, to_path)

    @progress_setmsgdecorator(1)
    def get_files_list(self, dbx_flist: list, dbx_prefix: str, local_path: str,
                       msgn: int = 1) -> None:
        """Download a list of remote files into local_path.

        The fetch runs in the bounded pool (sockets only) and the write
        happens in this thread - Kodi's VFS is not thread safe.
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
                    raise GdError(0, 'local_write', 'cannot create local directory: %s' % local_file)
                if DOS.file2(local_file, text, f_type=FWrite) == -1:
                    raise GdError(0, 'local_write', 'cannot write local file: %s' % local_file)

    @progress_setmsgdecorator(2)
    def send_files_list(self, local_flist: list, local_prefix: str, dbx_dir: str) -> None:
        for local_file in local_flist:
            dbx_file = self.join(dbx_dir, self.convert_to_dbx(local_file, local_prefix))
            self.send_file(local_file, dbx_file)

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
        self._call(self._mkdir_path, dbx_dirpath)

    @progress_setmsgdecorator(4)
    def send_dir(self, local_dir: str, dbx_dir: str, move: bool = False, template=Empty) -> None:
        def is_templ(file, template):
            for tmpl in template:
                if file.find(tmpl) != -1: return True
            return False

        local_dir_list, local_fls_list = DOS.listdir(local_dir)
        for drs in local_dir_list:
            local_sub_dir = DOS.join(local_dir, drs)
            dbx_sub_dir = self.join(dbx_dir, drs)
            self.create_dir(dbx_sub_dir)
            self.send_dir(local_sub_dir, dbx_sub_dir, move, template=template)

        for fls in local_fls_list:
            if template and not is_templ(fls, template): continue
            local_fl = DOS.join(local_dir, fls)
            dbx_fl = self.join(dbx_dir, fls)
            self.send_file(local_fl, dbx_fl)
            if move: DOS.delf(local_fl)

        if move: DOS.rmdir(local_dir)

    @limit_decorator
    def listdir(self, dbx_path: str) -> tuple[list, list]:
        return self._call(self._listdir_path, dbx_path)

    def walk_files(self, dbx_dir: str, template=Empty) -> list:
        def is_templ(file, template):
            for tmpl in template:
                if file.find(tmpl) != -1: return True
            return False

        files_list: list = []
        dbx_dir_list, dbx_fls_list = self.listdir(dbx_dir)
        for drs in dbx_dir_list:
            files_list += self.walk_files(drs, template=template)

        for fls in dbx_fls_list:
            if template and not is_templ(fls, template): continue
            files_list.append(fls)

        return files_list

    def walk_meta(self, dbx_dir: str, template=Empty) -> list:
        """Recursive walk keeping (path, size, mtime) per file for merge
        change detection. Same round-trip count as walk_files."""
        def is_templ(file, template):
            for tmpl in template:
                if file.find(tmpl) != -1: return True
            return False

        meta_list: list = []
        dbx_dir_list, dbx_meta_list = self._call(self._listdir_path_meta, dbx_dir)
        for drs in dbx_dir_list:
            meta_list += self.walk_meta(drs, template=template)

        for meta in dbx_meta_list:
            if template and not is_templ(meta[0], template): continue
            meta_list.append(meta)

        return meta_list

    def exists(self, dbx_path: str) -> bool:
        try:
            self._call(self._file_id, dbx_path)
            return True
        except GdNotFound:
            return False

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
        self._call(self._delete_path, dbx_path)

    @limit_decorator
    def rename(self, dbx_path_name: str, dbx_new_path_name: str) -> None:
        self._call(self._rename_path, dbx_path_name, dbx_new_path_name)