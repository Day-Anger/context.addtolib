# tests/test_lanip.py
"""Unit tests for resources/lib/utils/lanip.py (physical LAN IP stack).

No real network: the UDP probe and getaddrinfo are faked at the socket
boundary, xbmc.getIPAddress via the mock_kodi state. Run with:
python tests/run_all.py
"""

from __future__ import annotations

from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmc
import resources.lib.utils.lanip as lanip


def _sockaddr(ip: str):
    return (2, 1, 0, '', (ip, 0))


def _fake_udp(sockname_ip: str | None):
    """Fake socket.socket class: connect records target, getsockname
    returns sockname_ip (None simulates OSError on connect)."""
    seen: dict[str, object] = {}

    class FakeSock:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def settimeout(self, timeout: float) -> None:
            seen['timeout'] = timeout

        def connect(self, target) -> None:
            seen['target'] = target
            if sockname_ip is None:
                raise OSError('no route')

        def getsockname(self):
            return (sockname_ip, 0)

        def __enter__(self):
            return self

        def __exit__(self, *args) -> None:
            pass

    return FakeSock, seen


class ValidatorsCase(helpers.AddonTestCase):
    def test_route_valid(self):
        for ip in ('192.168.1.5', '10.0.0.5', '172.16.5.5',
                   '172.21.3.253', '172.31.255.1', '10.9.9.9'):
            self.assertTrue(lanip._is_valid_for_route(ip), ip)

    def test_route_invalid(self):
        for ip in ('', 'nope', '1.2.3', '10.0.0.300', '127.0.0.1',
                   '169.254.9.9', '0.0.0.0', '8.8.8.8', '1.1.1.1',
                   '100.64.0.1', '198.18.0.1', '224.0.0.1',
                   '172.17.5.4', '192.168.56.3', '::1', 'fe80::1',
                   ' 10.9.9.9'):
            self.assertFalse(lanip._is_valid_for_route(ip), ip)

    def test_hostname_filters_docker_span(self):
        for ip in ('172.17.0.2', '172.18.0.2', '172.21.3.253',
                   '172.25.112.1', '172.31.0.9', '192.168.56.7'):
            self.assertFalse(lanip._is_valid_for_hostname(ip), ip)
        for ip in ('192.168.1.5', '10.9.9.9', '172.16.0.9'):
            self.assertTrue(lanip._is_valid_for_hostname(ip), ip)

    def test_normalize(self):
        self.assertEqual(lanip._normalize_candidate(' 1.2.3.4 '), '1.2.3.4')
        self.assertIsNone(lanip._normalize_candidate('   '))
        self.assertIsNone(lanip._normalize_candidate(''))
        self.assertIsNone(lanip._normalize_candidate(None))
        self.assertIsNone(lanip._normalize_candidate(('1.2.3.4', 0)))


class KodiPriorityCase(helpers.AddonTestCase):
    def test_kodi_hit_wins_over_hijacked_route(self):
        # the Dropbox-auth bug: UDP winner is a WSL virtual, Kodi knows
        # the physical interface - Kodi must win.
        xbmc._ip_address = '192.168.201.32'
        with mock.patch.object(lanip, '_get_ip_from_udp_route',
                               return_value='172.21.3.253'):
            with mock.patch.object(lanip, '_get_ips_from_hostname',
                                   return_value=[]):
                self.assertEqual(lanip.get_physical_lan_ip(), '192.168.201.32')
                self.assertEqual(lanip.get_all_valid_lan_ips(),
                                 ['192.168.201.32', '172.21.3.253'])

    def test_kodi_virtual_falls_through(self):
        xbmc._ip_address = '172.17.0.5'  # docker default: rejected
        with mock.patch.object(lanip, '_get_ip_from_udp_route',
                               return_value='10.1.2.3'):
            with mock.patch.object(lanip, '_get_ips_from_hostname',
                                   return_value=[]):
                self.assertEqual(lanip.get_physical_lan_ip(), '10.1.2.3')

    def test_kodi_failure_falls_through(self):
        with mock.patch.object(xbmc, 'getIPAddress', side_effect=OSError('down')):
            with mock.patch.object(lanip, '_get_ip_from_udp_route',
                                   return_value='10.1.2.3'):
                with mock.patch.object(lanip, '_get_ips_from_hostname',
                                       return_value=[]):
                    self.assertEqual(lanip.get_physical_lan_ip(), '10.1.2.3')

    def test_kodi_missing_api_falls_through(self):
        # xbmc without getIPAddress (backport/fork): AttributeError must
        # fall through, never crash the auth dialog
        with mock.patch.object(xbmc, 'getIPAddress',
                               side_effect=AttributeError('gone')):
            with mock.patch.object(lanip, '_get_ip_from_udp_route',
                                   return_value='10.1.2.3'):
                with mock.patch.object(lanip, '_get_ips_from_hostname',
                                       return_value=[]):
                    self.assertEqual(lanip.get_physical_lan_ip(), '10.1.2.3')

    def test_kodi_vpn_address_wins_downstream_copes(self):
        # Kaspersky WG case: priority 1 legitimately returns the VPN
        # address (it passes the route filter) - the relay self-check,
        # per-IP choice and relayhost override downstream must cope
        xbmc._ip_address = '172.21.3.253'
        with mock.patch.object(lanip, '_get_ip_from_udp_route',
                               return_value='192.168.201.32'):
            with mock.patch.object(lanip, '_get_ips_from_hostname',
                                   return_value=[]):
                self.assertEqual(lanip.get_physical_lan_ip(), '172.21.3.253')
                self.assertEqual(lanip.get_all_valid_lan_ips(),
                                 ['172.21.3.253', '192.168.201.32'])

    def test_kodi_garbage_falls_through(self):
        for garbage in ('', '0.0.0.0', '127.0.0.1', 'not-an-ip'):
            xbmc._ip_address = garbage
            with mock.patch.object(lanip, '_get_ip_from_udp_route',
                                   return_value='10.1.2.3'):
                with mock.patch.object(lanip, '_get_ips_from_hostname',
                                       return_value=[]):
                    self.assertEqual(lanip.get_physical_lan_ip(), '10.1.2.3',
                                     garbage)

    def test_total_failure_is_empty(self):
        with mock.patch.object(lanip, '_get_ip_from_udp_route', return_value=None):
            with mock.patch.object(lanip, '_get_ips_from_hostname', return_value=[]):
                self.assertEqual(lanip.get_physical_lan_ip(), '')
                self.assertEqual(lanip.get_all_valid_lan_ips(), [])

    def test_dedup_keeps_priority_order(self):
        xbmc._ip_address = '192.168.1.5'
        with mock.patch.object(lanip, '_get_ip_from_udp_route',
                               return_value='192.168.1.5'):
            with mock.patch.object(lanip, '_get_ips_from_hostname',
                                   return_value=['192.168.1.5', '10.9.9.9']):
                self.assertEqual(lanip.get_all_valid_lan_ips(),
                                 ['192.168.1.5', '10.9.9.9'])


class UdpProbeCase(helpers.AddonTestCase):
    def test_probe_uses_testnet_and_no_packets_target(self):
        fake, seen = _fake_udp('10.4.5.6')
        with mock.patch.object(lanip.socket, 'socket', fake):
            self.assertEqual(lanip._get_ip_from_udp_route(), '10.4.5.6')
        self.assertEqual(seen['target'], ('192.0.2.1', 9))
        self.assertEqual(seen['timeout'], 1.0)

    def test_probe_oserror_is_none(self):
        fake, _seen = _fake_udp(None)
        with mock.patch.object(lanip.socket, 'socket', fake):
            self.assertIsNone(lanip._get_ip_from_udp_route())

    def test_probe_virtual_winner_rejected(self):
        fake, _seen = _fake_udp('172.17.9.9')
        with mock.patch.object(lanip.socket, 'socket', fake):
            self.assertIsNone(lanip._get_ip_from_udp_route())


class HostnameCase(helpers.AddonTestCase):
    def test_filters_and_dedups(self):
        infos = [_sockaddr('192.168.1.5'), _sockaddr('192.168.1.5'),
                 _sockaddr('172.21.3.253'), _sockaddr('8.8.8.8'),
                 _sockaddr('127.0.0.1'), _sockaddr('10.9.9.9')]
        with mock.patch.object(lanip.socket, 'gethostname', return_value='box'):
            with mock.patch.object(lanip.socket, 'getaddrinfo', return_value=infos) as gai:
                self.assertEqual(lanip._get_ips_from_hostname(),
                                 ['192.168.1.5', '10.9.9.9'])
                args, kwargs = gai.call_args
                self.assertEqual(kwargs.get('family'), lanip.socket.AF_INET)

    def test_resolution_failure_is_empty(self):
        with mock.patch.object(lanip.socket, 'gethostname', return_value='box'):
            with mock.patch.object(lanip.socket, 'getaddrinfo',
                                   side_effect=OSError('dns down')):
                self.assertEqual(lanip._get_ips_from_hostname(), [])
