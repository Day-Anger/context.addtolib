# tests/test_relay.py
"""Unit tests for resources/lib/services/relay.py (LAN auth relay).

Real HTTP over 127.0.0.1 with ephemeral ports - no mocks, no Kodi needed
beyond the import harness. Run with: python tests/run_all.py
"""

from __future__ import annotations

import re
import socket
import urllib.parse
import urllib.request
import urllib.error
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.relay as relay


AUTH_URL = ('https://www.dropbox.com/oauth2/authorize?client_id=test-key'
            '&response_type=code&token_access_type=offline')


def _open_relay():
    # loopback only: hermetic, no firewall/LAN involved. advertise pins
    # the display path (picked-display logic is covered by the mocked
    # _pick_display tests below, not by live sockets).
    srv = relay.AuthRelay(AUTH_URL, port=0, host='127.0.0.1', advertise='127.0.0.1')
    base = srv.start()
    return srv, base


def _http(method, url, body=None, headers=None):
    req = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as err:
        return err.code, err.read()


class RelayBasicsCase(helpers.AddonTestCase):
    def test_start_returns_reachable_base_url(self):
        srv, base = _open_relay()
        self.addCleanup(srv.stop)
        self.assertTrue(base.startswith('http://'))
        self.assertTrue(base.endswith('/'))
        status, _body = _http('GET', base)
        self.assertEqual(status, 200)

    def test_form_has_authorize_link_and_no_placeholders(self):
        srv, base = _open_relay()
        self.addCleanup(srv.stop)
        _status, body = _http('GET', base)
        text = body.decode('utf-8')
        self.assertIn('oauth2/authorize', text)
        self.assertIn('Dropbox', text)
        self.assertNotIn('##AUTHURL##', text)
        self.assertNotIn('##PROVIDER##', text)

    def test_unknown_path_is_404(self):
        srv, base = _open_relay()
        self.addCleanup(srv.stop)
        status, _body = _http('GET', base + 'nope')
        self.assertEqual(status, 404)

    def test_stop_releases_port(self):
        srv, base = _open_relay()
        port = int(urllib.parse.urlsplit(base).port)
        srv.stop()
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            probe.bind(('127.0.0.1', port))
        finally:
            probe.close()

    def test_wait_without_server_is_empty(self):
        srv = relay.AuthRelay(AUTH_URL, port=0, host='127.0.0.1')
        self.assertEqual(srv.wait_code(0.01), '')


class RelayCodeCase(helpers.AddonTestCase):
    def _post_code(self, base, code):
        body = urllib.parse.urlencode({'code': code}).encode('ascii')
        return _http('POST', base + 'code', body=body,
                     headers={'Content-Type': 'application/x-www-form-urlencoded'})

    def test_valid_code_roundtrip(self):
        srv, base = _open_relay()
        self.addCleanup(srv.stop)
        status, _body = self._post_code(base, 'Abcdef1234-_.~XYZ')
        self.assertEqual(status, 200)
        self.assertEqual(srv.wait_code(2.0), 'Abcdef1234-_.~XYZ')

    def test_code_is_stripped(self):
        srv, base = _open_relay()
        self.addCleanup(srv.stop)
        status, _body = self._post_code(base, '  code-42  ')
        self.assertEqual(status, 200)
        self.assertEqual(srv.wait_code(2.0), 'code-42')

    def test_garbage_code_rejected(self):
        srv, base = _open_relay()
        self.addCleanup(srv.stop)
        for bad in ('x', 'has space', 'semi;colon', 'quo"te', 'uni-Привет'):
            status, _body = self._post_code(base, bad)
            self.assertEqual(status, 400, bad)
        self.assertEqual(srv.wait_code(0.2), '')

    def test_oversized_post_rejected(self):
        srv, base = _open_relay()
        self.addCleanup(srv.stop)
        status, _body = self._post_code(base, 'A' * (relay.MAX_POST_BYTES + 1))
        self.assertIn(status, (400, 413))
        self.assertEqual(srv.wait_code(0.2), '')

    def test_wrong_route_rejected(self):
        srv, base = _open_relay()
        self.addCleanup(srv.stop)
        status, _body = _http('POST', base + 'register', body=b'code=x')
        self.assertEqual(status, 404)


class RelayHelpersCase(helpers.AddonTestCase):
    def test_lan_ip_is_dotted_quad(self):
        self.assertTrue(re.match(r'^\d+\.\d+\.\d+\.\d+$', relay.lan_ip()))

    def test_double_start_is_idempotent(self):
        srv, base = _open_relay()
        self.addCleanup(srv.stop)
        self.assertEqual(srv.start(), base)

    def test_double_stop_is_safe(self):
        srv, base = _open_relay()
        srv.stop()
        srv.stop()

    def test_filter_ips(self):
        self.assertEqual(relay._filter_ips(['192.168.1.5', '192.168.1.5', '', 'nope',
                                            '127.0.0.1', '169.254.9.9', '10.0.0.300',
                                            '1.2.3', '172.21.3.253']),
                         ['192.168.1.5', '172.21.3.253'])

    def test_lan_ips_sane(self):
        ips = relay.lan_ips()
        self.assertTrue(ips)
        self.assertEqual(len(ips), len(set(ips)))
        for ip in ips:
            self.assertTrue(re.match(r'^\d+\.\d+\.\d+\.\d+$', ip))

    def test_advertise_override(self):
        srv = relay.AuthRelay(AUTH_URL, port=0, host='127.0.0.1', advertise='mybox')
        try:
            base = srv.start()
            self.assertTrue(base.startswith('http://mybox:'))
            self.assertTrue(base.endswith('/'))
        finally:
            srv.stop()

    def test_advertise_normalizes_scheme_and_path(self):
        srv = relay.AuthRelay(AUTH_URL, port=0, host='127.0.0.1',
                              advertise='http://mybox/some/path')
        try:
            base = srv.start()
            self.assertTrue(base.startswith('http://mybox:'))
        finally:
            srv.stop()

    def test_self_check_true_and_false(self):
        srv, base = _open_relay()
        try:
            port = int(urllib.parse.urlsplit(base).port)
            self.assertTrue(relay._self_check('127.0.0.1', port))
        finally:
            srv.stop()
        closed = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        closed.bind(('127.0.0.1', 0))
        free = closed.getsockname()[1]
        closed.close()
        self.assertFalse(relay._self_check('127.0.0.1', free))

    def test_pick_display_prefers_reachable(self):
        srv = relay.AuthRelay(AUTH_URL, port=0, host='127.0.0.1')
        srv.start()
        try:
            with mock.patch.object(relay, 'lan_ips',
                                   return_value=['10.9.9.9', '127.0.0.1']):
                with mock.patch.object(relay, '_self_check', return_value=True):
                    self.assertEqual(srv._pick_display(), '10.9.9.9')
        finally:
            srv.stop()

    def test_pick_display_skips_loopback_and_dead(self):
        srv = relay.AuthRelay(AUTH_URL, port=0, host='127.0.0.1')
        srv.start()
        try:
            with mock.patch.object(relay, 'lan_ips',
                                   return_value=['127.0.0.1', '10.9.9.9']):
                with mock.patch.object(relay, '_self_check', return_value=False):
                    with mock.patch.object(relay, 'lan_ip', return_value='192.168.7.7'):
                        self.assertEqual(srv._pick_display(), '192.168.7.7')
        finally:
            srv.stop()

    def test_reachable_bases_lists_self_openable(self):
        srv = relay.AuthRelay(AUTH_URL, port=0, host='127.0.0.1')
        srv.start()
        try:
            with mock.patch.object(relay, 'lan_ips',
                                   return_value=['10.9.9.9', '127.0.0.1']):
                with mock.patch.object(relay, '_self_check',
                                       side_effect=lambda ip, port: ip == '10.9.9.9'):
                    bases = srv.reachable_bases()
            self.assertEqual(len(bases), 1)
            self.assertTrue(bases[0].startswith('http://10.9.9.9:'))
            self.assertTrue(bases[0].endswith('/'))
        finally:
            srv.stop()

    def test_reachable_bases_falls_back_to_all_when_none_reachable(self):
        # strict local filter / VPN hairpin: self-check finds nothing,
        # the honest list of ALL candidates is shown instead of nothing
        srv = relay.AuthRelay(AUTH_URL, port=0, host='127.0.0.1')
        srv.start()
        try:
            with mock.patch.object(relay, 'lan_ips',
                                   return_value=['10.9.9.9', '192.168.1.5']):
                with mock.patch.object(relay, '_self_check', return_value=False):
                    bases = srv.reachable_bases()
            port = srv._server.server_address[1]
            self.assertEqual(bases, [f'http://10.9.9.9:{port}/',
                                     f'http://192.168.1.5:{port}/'])
        finally:
            srv.stop()

    def test_reachable_bases_empty_without_server(self):
        srv = relay.AuthRelay(AUTH_URL, port=0, host='127.0.0.1')
        self.assertEqual(srv.reachable_bases(), [])

    def test_reachable_bases_trusts_override(self):
        srv = relay.AuthRelay(AUTH_URL, port=0, host='127.0.0.1', advertise='mybox')
        srv.start()
        try:
            with mock.patch.object(relay, 'lan_ips', return_value=[]):
                bases = srv.reachable_bases()
            self.assertEqual(len(bases), 1)
            self.assertTrue(bases[0].startswith('http://mybox:'))
        finally:
            srv.stop()


class RelaySkinCase(helpers.AddonTestCase):
    """Per-skin styling: relay pages match the addon's selected skin."""

    def _get(self, skin):
        srv = relay.AuthRelay(AUTH_URL, port=0, host='127.0.0.1',
                              advertise='127.0.0.1', skin=skin)
        base = srv.start()
        try:
            status, body = _http('GET', base)
            self.assertEqual(status, 200)
            return body.decode('utf-8')
        finally:
            srv.stop()

    def test_default_skin_dark_bg(self):
        self.assertIn('background:#1a1a1a', self._get('Default'))

    def test_simple_black_skin(self):
        self.assertIn('background:#000', self._get('Simple Black'))

    def test_white_snow_light_bg(self):
        self.assertIn('background:#f5f5f5', self._get('White Snow'))

    def test_unknown_skin_falls_back_to_default(self):
        self.assertIn('background:#1a1a1a', self._get('NoSuchSkin'))

    def test_done_page_matches_skin(self):
        srv = relay.AuthRelay(AUTH_URL, port=0, host='127.0.0.1',
                              advertise='127.0.0.1', skin='White Snow')
        base = srv.start()
        self.addCleanup(srv.stop)
        body = urllib.parse.urlencode({'code': 'SkinTest123'}).encode('ascii')
        status, resp = _http('POST', base + 'code', body=body,
                             headers={'Content-Type':
                                      'application/x-www-form-urlencoded'})
        self.assertEqual(status, 200)
        text = resp.decode('utf-8')
        self.assertIn('background:#f5f5f5', text)
        self.assertIn('Done', text)
