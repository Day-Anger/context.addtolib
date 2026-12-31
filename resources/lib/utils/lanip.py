# resources/lib/utils/lanip.py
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
########## LAN IP:
#
# Physical LAN IPv4 of this box for the auth relay dialog (Dropbox auth
# relay over LAN): the address shown to the phone must belong to the
# physical Ethernet/Wi-Fi interface, not to a virtual adapter (WSL, Docker,
# VirtualBox, VPN) that may hijack the default route.
#
# Priority: Kodi API (xbmc.getIPAddress) -> UDP route probe (connect() sends
# no packets, the OS only picks the outgoing interface) -> hostname
# resolution via getaddrinfo (AF_INET only: v4-only by design, IPv6 link-local
# with scope ids and bracketed URLs are unusable for the phone page).
#
# All candidates are filtered: strictly RFC 1918 private (10/8, 172.16/12,
# 192.168/16 - plain is_private is wider and also matches CGNAT 100.64/10),
# never loopback/link-local/unspecified/multicast. Priorities 1-2 additionally
# drop the default virtual subnets (Docker 172.17/16, VirtualBox
# 192.168.56/24); priority 3 drops the whole Docker span (172.17-172.31)
# because getaddrinfo enumerates every interface. Ranges 172.18-172.31 stay
# allowed in priorities 1-2 on purpose: a physical LAN may legitimately live
# there, and a route-selected address is stronger evidence than a list scan.
# Full virtual-vs-physical disambiguation inside 10/8 is impossible by IP
# alone (no interface names in stdlib) - the relay's self-check plus the
# manual relayhost override cover that corner.

import ipaddress
import socket
from typing import Final

import xbmc
from resources.lib.constants import Empty, TAG_PAR_SCRIPT_ID

__all__: Final[tuple[str, ...]] = (
    "get_all_valid_lan_ips",
    "get_physical_lan_ip",
)

#: UDP route-probe target: TEST-NET-1 (RFC 5737, guaranteed unroutable,
#: connect() sends no packets - the kernel only does a route lookup).
_UDP_PROBE_TARGET_IP: Final[str] = "192.0.2.1"

#: UDP route-probe port (discard: no service connotation).
_UDP_PROBE_TARGET_PORT: Final[int] = 9

#: Safety timeout for the probe socket (UDP connect returns instantly;
#: this only bounds pathological stacks on weak boxes).
_SOCKET_TIMEOUT_SECONDS: Final[float] = 1.0

#: Private networks strictly per RFC 1918. Plain is_private is wider
#: (CGNAT 100.64.0.0/10, benchmark 198.18.0.0/15, ...) and must not pass:
#: those addresses are unreachable from the phone's LAN.
_RFC1918_NETWORKS: Final[tuple[ipaddress.IPv4Network, ...]] = (
    ipaddress.IPv4Network("10.0.0.0/8"),
    ipaddress.IPv4Network("172.16.0.0/12"),
    ipaddress.IPv4Network("192.168.0.0/16"),
)

#: Default virtual-adapter subnets (priorities 1-2: route-selected).
#: 172.17.0.0/16 is the Docker bridge default, 192.168.56.0/24 the
#: VirtualBox host-only default.
_DEFAULT_VIRTUAL_NETWORKS: Final[tuple[ipaddress.IPv4Network, ...]] = (
    ipaddress.IPv4Network("172.17.0.0/16"),
    ipaddress.IPv4Network("192.168.56.0/24"),
)

#: Extended virtual-adapter subnets (priority 3 only: getaddrinfo lists
#: every interface, so the whole Docker span must go). The aggregate
#: covers 172.17-172.31 (17/16 + 18/15 + 20/14 + 24/13).
_EXTENDED_VIRTUAL_NETWORKS: Final[tuple[ipaddress.IPv4Network, ...]] = (
    ipaddress.IPv4Network("172.17.0.0/16"),
    ipaddress.IPv4Network("172.18.0.0/15"),
    ipaddress.IPv4Network("172.20.0.0/14"),
    ipaddress.IPv4Network("172.24.0.0/13"),
    ipaddress.IPv4Network("192.168.56.0/24"),
)


def _log_debug(message: str) -> None:
    xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][lanip] {message}', xbmc.LOGDEBUG)


def _normalize_candidate(raw_value: object) -> str | None:
    """Strip a raw address value down to a usable string, if possible."""
    if not isinstance(raw_value, str):
        return None
    candidate = raw_value.strip()
    return candidate or None


def _is_rfc1918_private(address: ipaddress.IPv4Address) -> bool:
    """True only inside the three RFC 1918 networks (not just is_private)."""
    return any(address in network for network in _RFC1918_NETWORKS)


def _is_base_valid(address: ipaddress.IPv4Address) -> bool:
    """Base check for every priority: RFC 1918 and not a special address."""
    if not address.is_private:
        return False
    if address.is_loopback or address.is_link_local:
        return False
    if address.is_unspecified or address.is_multicast:
        return False
    return _is_rfc1918_private(address)


def _is_valid_for_route(candidate: str) -> bool:
    """Validity for priorities 1-2 (Kodi API, UDP route): base check plus
    the default virtual subnets that may hijack the default route."""
    try:
        address = ipaddress.IPv4Address(candidate)
    except ValueError:
        return False
    if not _is_base_valid(address):
        return False
    return not any(
        address in network for network in _DEFAULT_VIRTUAL_NETWORKS
    )


def _is_valid_for_hostname(candidate: str) -> bool:
    """Validity for priority 3 (hostname resolution): base check plus the
    extended virtual list, since every interface may be enumerated."""
    try:
        address = ipaddress.IPv4Address(candidate)
    except ValueError:
        return False
    if not _is_base_valid(address):
        return False
    return not any(
        address in network for network in _EXTENDED_VIRTUAL_NETWORKS
    )


def _get_ip_from_kodi() -> str | None:
    """Priority 1: the address Kodi itself reports for this box."""
    try:
        raw_ip = xbmc.getIPAddress()
    except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
        # AttributeError: running under an xbmc without getIPAddress
        # (older backport, fork) - fall through, never crash the dialog
        _log_debug('xbmc.getIPAddress() failed')
        return None
    candidate = _normalize_candidate(raw_ip)
    if candidate is None:
        return None
    if _is_valid_for_route(candidate):
        return candidate
    _log_debug(f'Kodi API address rejected: {candidate!r}')
    return None


def _get_ip_from_udp_route() -> str | None:
    """Priority 2: address of the default route (sends no packets)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(_SOCKET_TIMEOUT_SECONDS)
            sock.connect((_UDP_PROBE_TARGET_IP, _UDP_PROBE_TARGET_PORT))
            sockname = sock.getsockname()
    except OSError as exc:
        _log_debug(f'UDP route probe failed: {exc}')
        return None
    if not sockname:
        return None
    candidate = _normalize_candidate(sockname[0])
    if candidate is None:
        return None
    if _is_valid_for_route(candidate):
        return candidate
    _log_debug(f'UDP route address rejected: {candidate!r}')
    return None


def _get_ips_from_hostname() -> list[str]:
    """Priority 3: addresses bound to the host name (unique, OS order).

    getaddrinfo has no timeout parameter; the call is local (no network
    I/O in practice), so it stays last and runs only when 1-2 fail.
    """
    try:
        addr_infos = socket.getaddrinfo(
            socket.gethostname(),
            None,
            family=socket.AF_INET,
            type=socket.SOCK_DGRAM,
        )
    except (OSError, UnicodeError) as exc:
        _log_debug(f'hostname resolution failed: {exc}')
        return []
    valid_ips: list[str] = []
    for _family, _type, _proto, _canonname, sockaddr in addr_infos:
        if not sockaddr:
            continue
        candidate = _normalize_candidate(sockaddr[0])
        if (candidate is not None
                and candidate not in valid_ips
                and _is_valid_for_hostname(candidate)):
            valid_ips.append(candidate)
    return valid_ips


def get_physical_lan_ip() -> str:
    """Best physical LAN IPv4 of this box, or Empty when offline.

    Order: Kodi API -> UDP route probe -> hostname resolution. The caller
    must handle Empty (relay degrades to manual-entry mode).
    """
    kodi_ip = _get_ip_from_kodi()
    if kodi_ip is not None:
        xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][lanip] IP from Kodi API: {kodi_ip}',
                 xbmc.LOGINFO)
        return kodi_ip
    udp_ip = _get_ip_from_udp_route()
    if udp_ip is not None:
        xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][lanip] IP from UDP route: {udp_ip}',
                 xbmc.LOGINFO)
        return udp_ip
    hostname_ips = _get_ips_from_hostname()
    if hostname_ips:
        xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][lanip] IP from hostname: {hostname_ips[0]}',
                 xbmc.LOGINFO)
        return hostname_ips[0]
    xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][lanip] no valid physical LAN IP found',
             xbmc.LOGWARNING)
    return Empty


def get_all_valid_lan_ips() -> list[str]:
    """Every valid physical LAN IPv4, source-priority order, deduplicated.

    Note: priorities 1-2 allow 172.18-172.31 (a physical LAN may live
    there) while priority 3 filters that span (interface enumeration) -
    the same address can pass early and be dropped late. By design: the
    late path is only a fallback.
    """
    result: list[str] = []
    kodi_ip = _get_ip_from_kodi()
    if kodi_ip is not None:
        result.append(kodi_ip)
    udp_ip = _get_ip_from_udp_route()
    if udp_ip is not None and udp_ip not in result:
        result.append(udp_ip)
    for hostname_ip in _get_ips_from_hostname():
        if hostname_ip not in result:
            result.append(hostname_ip)
    return result
