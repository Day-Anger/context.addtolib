# resources/lib/utils/qr.py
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
########## QR CODE (byte mode, EC level L, stdlib only):
#
# Minimal QR Code generator for short ASCII payloads (OAuth authorize URLs):
# byte mode, error correction level L, automatic version 1..15, all 8 masks
# with penalty selection, plus a grayscale PNG writer. No dependencies,
# no network, no Kodi imports - safe on every box (ARM/x86, LE/Android/Win).
#
# EC/block table: Thonky QR tutorial, "Error Correction Code Words and Block
# Information" (L column). Format/version bit order cross-checked against
# Nayuki's qrcodegen reference implementation (MIT).

import struct
import zlib


class QRError(Exception):
    """Unencodable input (empty text, over capacity, bad geometry)."""


#: Highest supported version (v15-L holds 520 bytes - far above an
#: authorize URL; bigger versions only grow the TV-screen pattern).
MAX_QR_VERSION = 15

#: (ec codewords per block, group1 blocks, group1 data codewords,
#:  group2 blocks, group2 data codewords) per version, EC level L.
_EC_L: dict[int, tuple[int, int, int, int, int]] = {
    1: (7, 1, 19, 0, 0),
    2: (10, 1, 34, 0, 0),
    3: (15, 1, 55, 0, 0),
    4: (20, 1, 80, 0, 0),
    5: (26, 1, 108, 0, 0),
    6: (18, 2, 68, 0, 0),
    7: (20, 2, 78, 0, 0),
    8: (24, 2, 97, 0, 0),
    9: (30, 2, 116, 0, 0),
    10: (18, 2, 68, 2, 69),
    11: (20, 4, 81, 0, 0),
    12: (24, 2, 92, 2, 93),
    13: (26, 4, 107, 0, 0),
    14: (30, 3, 115, 1, 116),
    15: (22, 5, 87, 1, 88),
}

#: Alignment pattern centers per version (standard locations table).
_ALIGN: dict[int, tuple[int, ...]] = {
    1: (),
    2: (6, 18),
    3: (6, 22),
    4: (6, 26),
    5: (6, 30),
    6: (6, 34),
    7: (6, 22, 38),
    8: (6, 24, 42),
    9: (6, 26, 46),
    10: (6, 28, 50),
    11: (6, 30, 54),
    12: (6, 32, 58),
    13: (6, 34, 62),
    14: (6, 26, 46, 66),
    15: (6, 26, 48, 70),
}


def _remainder_bits(version: int) -> int:
    if version == 1:
        return 0
    if version <= 6:
        return 7
    if version <= 13:
        return 0
    return 3


def _count_bits(version: int) -> int:
    return 8 if version <= 9 else 16


### Galois field GF(256) (primitive polynomial 0x11D) ...

_GF_EXP = [0] * 512
_GF_LOG = [0] * 256


def _gf_init() -> None:
    poly = 1
    for i in range(255):
        _GF_EXP[i] = poly
        _GF_LOG[poly] = i
        poly <<= 1
        if poly & 0x100:
            poly ^= 0x11D
    for i in range(255, 512):
        _GF_EXP[i] = _GF_EXP[i - 255]


_gf_init()


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_generator(degree: int) -> list[int]:
    gen = [1]
    for i in range(degree):
        nxt = [0] * (len(gen) + 1)
        for j, coef in enumerate(gen):
            nxt[j] ^= _gf_mul(coef, _GF_EXP[i])
            nxt[j + 1] ^= coef
        gen = nxt
    return gen


def _rs_remainder(data: list[int], gen: list[int]) -> list[int]:
    # gen is low-to-high ([x^0 .. x^degree]); long division consumes it
    # high-to-low, i.e. res[i+j] pairs with the x^(degree-j) coefficient
    degree = len(gen) - 1
    if degree == 0:
        return []
    res = list(data) + [0] * degree
    for i in range(len(data)):
        coef = res[i]
        if coef != 0:
            for j in range(1, degree + 1):
                res[i + j] ^= _gf_mul(gen[degree - j], coef)
    return res[-degree:]


### Data encoding ...

def _select_version(data: bytes) -> int:
    for version in range(1, MAX_QR_VERSION + 1):
        _ecc, g1n, g1d, g2n, g2d = _EC_L[version]
        if (g1n * g1d + g2n * g2d) * 8 >= 4 + _count_bits(version) + len(data) * 8:
            return version
    raise QRError('text too long for QR version %d' % MAX_QR_VERSION)


def _data_codewords(data: bytes, version: int) -> list[int]:
    _ecc, g1n, g1d, g2n, g2d = _EC_L[version]
    capacity = g1n * g1d + g2n * g2d
    bits: list[int] = [0, 1, 0, 0]  # byte mode indicator
    count = len(data)
    for i in range(_count_bits(version) - 1, -1, -1):
        bits.append((count >> i) & 1)
    for byte in data:
        for i in range(7, -1, -1):
            bits.append((byte >> i) & 1)
    room = capacity * 8 - len(bits)
    if room < 0:
        raise QRError('data over capacity')
    bits += [0] * min(4, room)  # terminator
    while len(bits) % 8:
        bits.append(0)
    words: list[int] = []
    for i in range(0, len(bits), 8):
        word = 0
        for bit in bits[i:i + 8]:
            word = (word << 1) | bit
        words.append(word)
    pad = (0xEC, 0x11)
    k = 0
    while len(words) < capacity:
        words.append(pad[k % 2])
        k += 1
    return words


def _interleave(words: list[int], version: int) -> list[int]:
    ecc, g1n, g1d, g2n, g2d = _EC_L[version]
    blocks: list[list[int]] = []
    pos = 0
    for _ in range(g1n):
        blocks.append(words[pos:pos + g1d])
        pos += g1d
    for _ in range(g2n):
        blocks.append(words[pos:pos + g2d])
        pos += g2d
    gen = _rs_generator(ecc)
    ec_blocks = [_rs_remainder(block, gen) for block in blocks]
    out: list[int] = []
    longest = max(len(block) for block in blocks)
    for i in range(longest):
        for block in blocks:
            if i < len(block):
                out.append(block[i])
    for i in range(ecc):
        for block in ec_blocks:
            out.append(block[i])
    return out


### Matrix ...

def _blank(version: int) -> tuple[list[list[int]], list[list[bool]]]:
    size = 4 * version + 17
    return [[-1] * size for _ in range(size)], [[False] * size for _ in range(size)]


def _finder(mods: list[list[int]], func: list[list[bool]], cx: int, cy: int) -> None:
    for dy in range(-4, 5):
        for dx in range(-4, 5):
            x, y = cx + dx, cy + dy
            if 0 <= x < len(mods) and 0 <= y < len(mods):
                dist = max(abs(dx), abs(dy))
                if dist == 4:
                    mods[y][x] = 0  # separator ring
                elif dist == 3 or dist <= 1:
                    mods[y][x] = 1  # outer square + center
                else:
                    mods[y][x] = 0  # inner light ring
                func[y][x] = True


def _function_patterns(mods: list[list[int]], func: list[list[bool]], version: int) -> None:
    n = len(mods)
    _finder(mods, func, 3, 3)
    _finder(mods, func, n - 4, 3)
    _finder(mods, func, 3, n - 4)
    for i in range(8, n - 8):  # timing row + column
        mods[6][i] = 1 if i % 2 == 0 else 0
        func[6][i] = True
        mods[i][6] = 1 if i % 2 == 0 else 0
        func[i][6] = True
    for cy in _ALIGN[version]:  # alignment patterns (skip finder overlaps)
        for cx in _ALIGN[version]:
            if (cx <= 8 and cy <= 8) or (cx >= n - 9 and cy <= 8) or (cx <= 8 and cy >= n - 9):
                continue
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    mods[cy + dy][cx + dx] = 1 if max(abs(dx), abs(dy)) != 1 else 0
                    func[cy + dy][cx + dx] = True
    mods[8][4 * version + 9] = 1  # dark module
    func[8][4 * version + 9] = True
    _draw_version(mods, func, version)  # mask-independent: drawn before data


def _format_bits(mask: int) -> int:
    data = (0b01 << 3) | mask  # EC level L = 01
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    return ((data << 10) | rem) ^ 0x5412


def _format_positions(n: int) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    first = [(8, i) for i in range(6)] + [(8, 7), (8, 8), (7, 8)]
    first += [(5 - i, 8) for i in range(6)]
    second = [(n - 1 - i, 8) for i in range(7)] + [(8, n - 8 + i) for i in range(8)]
    return first, second


def _draw_format(mods: list[list[int]], n: int, mask: int) -> None:
    bits = _format_bits(mask)
    first, second = _format_positions(n)
    for i in range(15):
        bit = (bits >> i) & 1
        for x, y in (first[i], second[i]):
            if not (0 <= x < n and 0 <= y < n):
                # caller bug (e.g. version passed instead of size):
                # fail loud, never wrap around like negative indices do
                raise QRError('format position out of range')
            mods[y][x] = bit


def _version_bits(version: int) -> int:
    rem = version
    for _ in range(12):
        rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
    return (version << 12) | rem


def _draw_version(mods: list[list[int]], func: list[list[bool]], version: int) -> None:
    if version < 7:
        return
    n = len(mods)
    bits = _version_bits(version)
    for i in range(18):
        bit = (bits >> i) & 1
        a = n - 11 + (i % 3)
        b = i // 3
        mods[b][a] = bit
        func[b][a] = True
        mods[a][b] = bit
        func[a][b] = True


def _place_bits(mods: list[list[int]], func: list[list[bool]], bits: list[int]) -> None:
    n = len(mods)
    idx = 0
    x = n - 1
    upward = True
    while x > 0:
        if x == 6:
            x = 5  # skip the vertical timing column
        for j in range(n):
            y = n - 1 - j if upward else j
            for xx in (x, x - 1):
                if not func[y][xx]:
                    mods[y][xx] = bits[idx] if idx < len(bits) else 0
                    idx += 1
        upward = not upward
        x -= 2
    if idx != len(bits):
        # table/capacity mismatch: fail loud, never ship a broken pattern
        raise QRError('placement consumed %d of %d bits' % (idx, len(bits)))


### Masking ...

def _mask_cond(mask: int, row: int, col: int) -> bool:
    if mask == 0:
        return (row + col) % 2 == 0
    if mask == 1:
        return row % 2 == 0
    if mask == 2:
        return col % 3 == 0
    if mask == 3:
        return (row + col) % 3 == 0
    if mask == 4:
        return (row // 2 + col // 3) % 2 == 0
    if mask == 5:
        return (row * col) % 2 + (row * col) % 3 == 0
    if mask == 6:
        return ((row * col) % 2 + (row * col) % 3) % 2 == 0
    return ((row + col) % 2 + (row * col) % 3) % 2 == 0  # mask 7


def _penalty(mods: list[list[int]]) -> int:
    n = len(mods)
    score = 0
    for y in range(n):  # N1: runs in rows
        run = 1
        for x in range(1, n):
            if mods[y][x] == mods[y][x - 1]:
                run += 1
            else:
                if run >= 5:
                    score += 3 + (run - 5)
                run = 1
        if run >= 5:
            score += 3 + (run - 5)
    for x in range(n):  # N1: runs in columns
        run = 1
        for y in range(1, n):
            if mods[y][x] == mods[y - 1][x]:
                run += 1
            else:
                if run >= 5:
                    score += 3 + (run - 5)
                run = 1
        if run >= 5:
            score += 3 + (run - 5)
    for y in range(n - 1):  # N2: 2x2 blocks
        for x in range(n - 1):
            color = mods[y][x]
            if mods[y][x + 1] == color and mods[y + 1][x] == color and mods[y + 1][x + 1] == color:
                score += 3
    pat1 = (1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0)  # N3: finder-like runs
    pat2 = (0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1)
    for y in range(n):
        for x in range(n - 10):
            window = tuple(mods[y][x + k] for k in range(11))
            if window == pat1 or window == pat2:
                score += 40
    for x in range(n):
        for y in range(n - 10):
            window = tuple(mods[y + k][x] for k in range(11))
            if window == pat1 or window == pat2:
                score += 40
    dark = sum(sum(row) for row in mods)  # N4: dark ratio vs 50%
    total = n * n
    score += (abs(dark * 100 - total * 50) // (total * 5)) * 10
    return score


def _choose_mask(mods: list[list[int]], func: list[list[bool]]) -> list[list[int]]:
    n = len(mods)
    best: list[list[int]] | None = None
    best_score = -1
    for mask in range(8):
        trial = [list(row) for row in mods]
        for y in range(n):
            for x in range(n):
                if not func[y][x] and _mask_cond(mask, y, x):
                    trial[y][x] ^= 1
        _draw_format(trial, n, mask)
        score = _penalty(trial)
        if best is None or score < best_score:
            best = trial
            best_score = score
    assert best is not None
    return best


### Public API ...

def qr_matrix(text: str) -> tuple[list[list[bool]], int]:
    """Encode text (UTF-8, byte mode) into a QR matrix. Returns (rows, version).

    Raises QRError on empty input or when the payload exceeds version 15
    (520 bytes) - the caller then falls back to the text-only dialog.
    """
    data = text.encode('utf-8')
    if not data:
        raise QRError('empty text')
    version = _select_version(data)
    final = _interleave(_data_codewords(data, version), version)
    bits: list[int] = []
    for word in final:
        for i in range(7, -1, -1):
            bits.append((word >> i) & 1)
    bits += [0] * _remainder_bits(version)
    mods, func = _blank(version)
    _function_patterns(mods, func, version)
    for x, y in _format_positions(len(mods))[0] + _format_positions(len(mods))[1]:
        func[y][x] = True  # reserve both format copies before data
    _place_bits(mods, func, bits)
    best = _choose_mask(mods, func)
    return [[bool(v) for v in row] for row in best], version


def qr_png_bytes(text: str, scale: int = 5, quiet: int = 4) -> bytes:
    """Render text as a grayscale PNG (dark=0, light=255).

    scale: pixels per module (TV screens: keep >= 3 to beat moire);
    quiet: quiet-zone width in modules (spec minimum is 4).
    """
    if scale < 1 or quiet < 0:
        raise QRError('bad geometry')
    matrix, _version = qr_matrix(text)
    n = len(matrix)
    side = n + quiet * 2
    body = bytearray()
    for my in range(side):
        cy = my - quiet
        line = bytearray()
        for mx in range(side):
            cx = mx - quiet
            dark = 0 <= cx < n and 0 <= cy < n and matrix[cy][cx]
            line += (b'\x00' if dark else b'\xff') * scale
        for _ in range(scale):
            body += b'\x00' + line  # filter type 0 (None) per row
    width = side * scale

    def chunk(typ: bytes, data: bytes) -> bytes:
        return (struct.pack('>I', len(data)) + typ + data
                + struct.pack('>I', zlib.crc32(typ + data) & 0xFFFFFFFF))

    return (b'\x89PNG\r\n\x1a\n'
            + chunk(b'IHDR', struct.pack('>IIBBBBB', width, width, 8, 0, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(bytes(body)))
            + chunk(b'IEND', b''))
