# resources/lib/services/relay.py
from __future__ import annotations
#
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
########## LAN AUTH RELAY (stdlib http.server, no dependencies):
#
# When the phone shares a LAN with the box, the 47-char Dropbox code never
# has to be typed on the remote: the addon serves one tiny page
# (GET /: authorize link + code form), the phone posts the code back
# (POST /code), the dialog picks it up from memory and finishes PKCE.
#
# Lifetime = lifetime of the auth dialog (started before page 1, stopped
# in finally). Two routes, no static files, no directory listing, no
# credentials in logs. A posted code is useless without the PKCE verifier,
# which never leaves the box - so plain LAN HTTP is enough (same call as
# the Dbmc register page and the YouTube :50152 config page).

import re
import socket
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn
from typing import cast

import xbmc
from resources.lib.constants import Empty, TAG_PAR_SCRIPT_ID
import resources.lib.utils.lanip as LANIP

#: Default listen port (>1024: no admin rights needed anywhere).
#: ephemeral (0) is used automatically when this one is busy.
RELAY_PORT = 8765

#: Hard cap on a POST body: a code is dozens of chars, never kilobytes.
MAX_POST_BYTES = 4096

#: read cap: oversized bodies are drained (then rejected) instead of
#: answered mid-upload - answering first makes Windows RST the connection
#: and the client sees a socket error instead of the HTTP status.
READ_CAP_BYTES = 65536

#: sane auth-code shape (base64url-ish; Dropbox codes live here with margin)
CODE_PATTERN = re.compile(r'^[A-Za-z0-9_\-.~]{4,256}$')

#: socket setup / read timeouts: LAN only, fail fast instead of hanging
SOCK_TIMEOUT = 5.0

#: self-check of one display candidate: refusal is instant, a blackholed
#: (VPN down, dead virtual adapter) interface burns the whole timeout
SELF_CHECK_TIMEOUT = 1.0
#: Bound one complete candidate pass; startup must not scale with adapters.
MAX_PROBE_SECONDS = 3.0
#: Candidate reachability is stable for one authorization dialog; avoid
#: repeating the same blocking probes when the user opens the chooser again.
CANDIDATE_CACHE_SECONDS = 5.0
#: Bound concurrent HTTP handlers so a slow phone cannot exhaust the box.
MAX_RELAY_CONNECTIONS = 4


def _escape(text: str) -> str:
    return (text.replace('&', '&amp;').replace('<', '&lt;')
                .replace('>', '&gt;').replace('"', '&quot;'))


#: per-skin page themes: the relay pages are the phone's view of the
#: addon, so they follow the addon's selected skin (Default / Simple
#: Black / White Snow) instead of a fixed theme. Unknown names fall
#: back to Default. Accent is the skins' deepskyblue; White Snow is the
#: light one (dimgray text on a light background).
_STYLES: dict[str, str] = {
    'Default': (
        'body{font-family:sans-serif;margin:2em auto;max-width:28em;padding:0 1em;'
        'background:#1a1a1a;color:#d0d0d0;}'
        'h2{color:#00bfff;margin:0 0 .8em;}'
        'input{width:100%;font-size:1.2em;padding:.5em;box-sizing:border-box;'
        'background:#2a2a2a;color:#d0d0d0;border:1px solid #444;}'
        'button{font-size:1.2em;padding:.5em 1.2em;margin-top:.6em;'
        'background:#00bfff;color:#1a1a1a;border:none;border-radius:3px;}'
        'a.btn{display:inline-block;font-size:1.2em;padding:.5em 1.2em;'
        'background:#00bfff;color:#1a1a1a;text-decoration:none;border-radius:3px;}'
        'p{margin:.6em 0;}'
    ),
    'Simple Black': (
        'body{font-family:sans-serif;margin:2em auto;max-width:28em;padding:0 1em;'
        'background:#000;color:#d0d0d0;}'
        'h2{color:#00bfff;margin:0 0 .8em;}'
        'input{width:100%;font-size:1.2em;padding:.5em;box-sizing:border-box;'
        'background:#111;color:#d0d0d0;border:1px solid #333;}'
        'button{font-size:1.2em;padding:.5em 1.2em;margin-top:.6em;'
        'background:#00bfff;color:#1a1a1a;border:none;border-radius:3px;}'
        'a.btn{display:inline-block;font-size:1.2em;padding:.5em 1.2em;'
        'background:#00bfff;color:#1a1a1a;text-decoration:none;border-radius:3px;}'
        'p{margin:.6em 0;}'
    ),
    'White Snow': (
        'body{font-family:sans-serif;margin:2em auto;max-width:28em;padding:0 1em;'
        'background:#f5f5f5;color:#696969;}'
        'h2{color:#00bfff;margin:0 0 .8em;}'
        'input{width:100%;font-size:1.2em;padding:.5em;box-sizing:border-box;'
        'background:#fff;color:#696969;border:1px solid #ccc;}'
        'button{font-size:1.2em;padding:.5em 1.2em;margin-top:.6em;'
        'background:#00bfff;color:#1a1a1a;border:none;border-radius:3px;}'
        'a.btn{display:inline-block;font-size:1.2em;padding:.5em 1.2em;'
        'background:#00bfff;color:#1a1a1a;text-decoration:none;border-radius:3px;}'
        'p{margin:.6em 0;}'
    ),
}

_DEFAULT_STYLE = _STYLES['Default']


def _style_for(skin: str) -> str:
    return _STYLES.get(skin, _DEFAULT_STYLE)


def _page(title: str, body: str, style: str) -> str:
    return (f'<!DOCTYPE html><html><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{title}</title>'
            f'<style>{style}</style></head><body>{body}</body></html>')


def _form_page(provider: str, auth_url: str, style: str) -> str:
    return _page(
        f'{provider} - Kodi',
        f'<h2>{_escape(provider)} - Kodi / Коди</h2>'
        '<p>1. Open Dropbox and allow access / Открой Dropbox и разреши доступ:<br>'
        f'<a class="btn" href="{_escape(auth_url)}" target="_blank" '
        'rel="noopener">Allow / Разрешить</a></p>'
        '<p>2. Copy the code / Скопируй код.</p>'
        '<p>3. Paste it here and press OK / Вставь его сюда и нажми OK:</p>'
        '<form method="post" action="/code">'
        '<input name="code" type="text" autocomplete="off" maxlength="256">'
        '<button type="submit">OK</button></form>',
        style,
    )


def _done_page(style: str) -> str:
    return _page('OK',
        '<h2>Done / Готово</h2>'
        '<p>Return to Kodi / Вернись к Kodi. You can close this page / Можно закрыть.</p>',
        style,
    )


def _fail_page(style: str) -> str:
    return _page('Error',
        '<h2>Bad code / Неверный код</h2>'
        '<p>Go back and try again / Вернись назад и повтори.</p>',
        style,
    )


def _filter_ips(raw: list[str]) -> list[str]:
    """Keep physical-LAN IPv4: route-level validity (RFC 1918, no special
    addresses, no default virtual subnets), order kept, no duplicates.
    Single source of truth lives in lanip (pure: unit-tested there too)."""
    out: list[str] = []
    for ip in raw:
        if not ip or ip in out:
            continue
        if LANIP._is_valid_for_route(ip):
            out.append(ip)
    return out


def _udp_winner() -> str:
    """Address of the default route (sends no packets)."""
    return LANIP._get_ip_from_udp_route() or Empty


def lan_ips() -> list[str]:
    """All physical LAN IPv4 candidates, source-priority order.

    Kodi API first (immune to a virtual adapter hijacking the default
    route), then the route probe, then hostname enumeration.
    """
    return LANIP.get_all_valid_lan_ips()


def lan_ip() -> str:
    """Best-effort LAN address of this box.

    Falls back to loopback when offline: the relay then only serves
    this machine, and the dialog degrades to the full-URL mode.
    """
    ips = lan_ips()
    return ips[0] if ips else '127.0.0.1'


def _self_check(ip: str, port: int) -> bool:
    """Can this box itself reach ip:port? A candidate nobody here can
    open (VPN tunnel with filtered inbound like Kaspersky WG, dead
    virtual adapter) is useless to the phone too - filter it out."""
    try:
        with socket.create_connection((ip, port), timeout=SELF_CHECK_TIMEOUT) as sock:
            sock.close()
        return True
    except OSError:
        return False


class _RelayState:
    def __init__(self) -> None:
        self.event = threading.Event()
        self.code = Empty


class _RelayHandler(BaseHTTPRequestHandler):
    server_version = 'AddToLibRelay'
    sys_version = Empty
    timeout = SOCK_TIMEOUT

    @property
    def _relay(self) -> '_RelayServer':
        # self.server is typed BaseServer upstream; our server always
        # carries provider/authorize_url/state (set in _RelayServer.__init__)
        return cast('_RelayServer', self.server)

    def _send_page(self, status: int, body: str) -> None:
        data = body.encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        ## NOTE: never log paths/bodies here - the query may carry secrets
        path = urllib.parse.urlsplit(self.path).path
        if path == '/' or path == '/index.html':
            page = _form_page(self._relay.provider, self._relay.authorize_url,
                              self._relay.style)
            self._send_page(200, page)
        else:
            self._send_page(404, _fail_page(self._relay.style))

    def do_POST(self) -> None:
        ## NOTE: never log paths/bodies here - the body carries the code
        path = urllib.parse.urlsplit(self.path).path
        try:
            length = int(self.headers.get('Content-Length') or 0)
        except (TypeError, ValueError):
            length = 0
        if length <= 0:
            self._send_page(411, _fail_page(self._relay.style))
            return
        if length > READ_CAP_BYTES:
            # absurd size: reject without draining (documented RST corner,
            # unreachable for any real code form)
            self._send_page(413, _fail_page(self._relay.style))
            return
        try:
            raw = self.rfile.read(length)
        except OSError:
            self._send_page(400, _fail_page(self._relay.style))
            return
        if len(raw) != length:
            self._send_page(400, _fail_page(self._relay.style))
            return
        if path != '/code':
            self._send_page(404, _fail_page(self._relay.style))
            return
        fields = urllib.parse.parse_qsl(raw.decode('utf-8', 'replace'))
        code = Empty
        for key, value in fields:
            if key == 'code':
                code = value.strip()
                break
        if len(code) > MAX_POST_BYTES or not CODE_PATTERN.match(code):
            self._send_page(400, _fail_page(self._relay.style))
            return
        self._relay.state.code = code
        self._relay.state.event.set()
        self._send_page(200, _done_page(self._relay.style))

    def log_message(self, *args: object) -> None:
        # stdlib logs every hit to stderr by default - stay silent instead
        # (request lines must never reach any log).
        pass


class _RelayServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 8
    block_on_close = False

    def __init__(self, address, provider: str, authorize_url: str, state: _RelayState,
                 style: str) -> None:
        self.provider = provider
        self.authorize_url = authorize_url
        self.state = state
        self.style = style
        self._connection_slots = threading.BoundedSemaphore(MAX_RELAY_CONNECTIONS)
        super().__init__(address, _RelayHandler)

    def process_request(self, request, client_address):
        if not self._connection_slots.acquire(blocking=False):
            try:
                request.sendall(
                    b'HTTP/1.1 503 Service Unavailable\r\n'
                    b'Connection: close\r\nRetry-After: 1\r\n'
                    b'Content-Length: 0\r\n\r\n'
                )
            except OSError:
                pass
            finally:
                self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._connection_slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._connection_slots.release()


class AuthRelay:
    """Short-lived LAN relay for one Dropbox authorization.

    Typical use (main thread only - see authorize_dropbox wiring):
        relay = AuthRelay(authorize_url)
        base = relay.start()  # '' when nothing could bind
        code = relay.wait_code(1.0)  # quanta; caller watches Cancel
        ...
        relay.stop()  # always, in finally
    """

    def __init__(self, authorize_url: str, provider: str = 'Dropbox',
                 port: int = RELAY_PORT, host: str = '0.0.0.0',
                 advertise: str = Empty, skin: str = 'Default') -> None:
        self.authorize_url = authorize_url
        self.provider = provider
        self.port = port
        self.host = host
        # manual display override (IP/hostname only): when auto-detection
        # picks the wrong interface (VPN/WSL/virtual), the owner pins the
        # LAN-reachable one; the bind itself always stays 0.0.0.0
        self.advertise = advertise
        # addon skin name -> page theme (unknown names fall back to Default)
        self.skin = skin
        self._style = _style_for(skin)
        self._display = Empty
        self._server: _RelayServer | None = None
        self._thread: threading.Thread | None = None
        self._state = _RelayState()
        self._candidate_lock = threading.Lock()
        self._candidate_ips: list[str] = []
        self._reachable: list[str] = []
        self._reachable_key: tuple[str, ...] = ()
        self._reachable_at = -CANDIDATE_CACHE_SECONDS - 1.0

    def start(self) -> str:
        """Bind (default port, then ephemeral) and serve. Returns the base
        URL for the dialog/QR, or Empty when nothing could bind - the
        caller then degrades to the full-URL manual mode."""
        if self._server is not None:
            return self.base_url()
        for port in (self.port, 0):
            try:
                server = _RelayServer((self.host, port), self.provider,
                                      self.authorize_url, self._state,
                                      self._style)
                break
            except OSError:
                server = None
        if server is None:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][relay] bind failed on port {self.port} '
                f'and on an ephemeral port, manual mode', xbmc.LOGWARNING,
            )
            return Empty
        # poll_interval bounds stop() latency (shutdown is processed once
        # per loop turn); 0.1 s is invisible for a minutes-lived dialog
        # server and keeps the suite fast
        thread = threading.Thread(target=server.serve_forever,
                                  kwargs={'poll_interval': 0.1},
                                  daemon=True)
        thread.start()
        self._server = server
        self._thread = thread
        self._display = self._pick_display()
        bound = server.server_address[1]
        xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][relay] listening on port '
                 f'{bound}, display {self._display}, '
                 f'candidates {self._lan_candidates()}', xbmc.LOGINFO)
        if bound != self.port:
            # something else already owns the default port: the phone must
            # use whatever the QR shows, never the hardcoded default
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][relay] default port {self.port} was '
                f'taken, serving on {bound} instead - the phone must open '
                f'the address in the QR', xbmc.LOGWARNING,
            )
        return self.base_url()

    def _pick_display(self) -> str:
        """Address shown when no choice is offered: manual override first,
        then the first self-reachable candidate, else the primary."""
        override = self._override_host()
        if override:
            return override
        ips = self._reachable_ips()
        return ips[0] if ips else lan_ip()

    def _override_host(self) -> str:
        override = self.advertise.strip()
        if '://' in override:
            override = override.split('://', 1)[1]
        return override.split('/', 1)[0]

    def _lan_candidates(self) -> list[str]:
        # Enumeration is cheap and can reflect a network change; the costly
        # reachability probes below are cached by this exact candidate set.
        candidates = list(lan_ips())
        with self._candidate_lock:
            if candidates != self._candidate_ips:
                self._candidate_ips = candidates
                self._reachable = []
                self._reachable_key = ()
                self._reachable_at = -CANDIDATE_CACHE_SECONDS - 1.0
        return list(candidates)

    def _reachable_ips(self) -> list[str]:
        """Candidates this box itself can open, default-route order."""
        if self._server is None:
            return []
        candidates = self._lan_candidates()
        key = tuple(candidates)
        now = time.monotonic()
        with self._candidate_lock:
            if (key == self._reachable_key
                    and now - self._reachable_at < CANDIDATE_CACHE_SECONDS):
                return list(self._reachable)
        port = self._server.server_address[1]
        deadline = time.monotonic() + MAX_PROBE_SECONDS
        reachable = []
        for ip in candidates:
            if time.monotonic() >= deadline:
                break
            if not ip.startswith('127.') and _self_check(ip, port):
                reachable.append(ip)
        with self._candidate_lock:
            self._reachable = list(reachable)
            self._reachable_key = key
            self._reachable_at = time.monotonic()
        return reachable

    def reachable_bases(self) -> list[str]:
        """Base URLs for the choice dialog.

        Self-reachable candidates first (a VPN tunnel with filtered
        inbound is useless to the phone too). When the self-check finds
        nothing - strict local filter, VPN hairpin, whatever - fall back
        to ALL candidates: an honest list beats an empty one, the human
        reading their own network picks correctly, and a wrong pick just
        falls back to manual entry. A pinned override is trusted as the
        single entry.
        """
        if self._server is None:
            return []
        port = self._server.server_address[1]
        override = self._override_host()
        if override:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][relay] pinned advertise address '
                f'{override}:{port}', xbmc.LOGINFO,
            )
            return [f'http://{override}:{port}/']
        ips = self._reachable_ips() or self._lan_candidates()
        # the offered addresses decide whether the phone can come back at
        # all, so they belong in the log at INFO, not behind a debug toggle
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}][relay] offering {len(ips)} address(es) '
            f'on port {port} to the phone: {ips}', xbmc.LOGINFO,
        )
        return [f'http://{ip}:{port}/' for ip in ips]

    def base_url(self) -> str:
        if self._server is None or not self._display:
            return Empty
        return f'http://{self._display}:{self._server.server_address[1]}/'

    def wait_code(self, timeout: float) -> str:
        """Wait up to timeout seconds for the posted code (one quantum;
        the dialog loop calls this repeatedly so Cancel stays live)."""
        if self._server is None:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][relay] wait_code without a running '
                f'server, nothing can arrive', xbmc.LOGWARNING,
            )
            return Empty
        self._state.event.wait(timeout)
        code = self._state.code
        if code:
            # arrival is the one poll outcome worth INFO; the empty polls in
            # between would flood the log
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][relay] authorization code received '
                f'from the phone (len {len(code)})', xbmc.LOGINFO,
            )
        return code

    def stop(self) -> None:
        server, self._server = self._server, None
        thread, self._thread = self._thread, None
        with self._candidate_lock:
            self._candidate_ips = []
            self._reachable = []
            self._reachable_key = ()
            self._reachable_at = -CANDIDATE_CACHE_SECONDS - 1.0
        if server is None:
            self._state.code = Empty
            self._state.event.clear()
            return
        # wake any waiter (dialog watch thread) so it exits promptly
        # instead of sleeping out the full wait_code timeout
        self._state.event.set()
        try:
            server.shutdown()
        except Exception:
            pass
        try:
            server.server_close()
        except Exception:
            pass
        if thread is not None:
            thread.join(timeout=SOCK_TIMEOUT)
        self._state.code = Empty
        self._state.event.clear()
