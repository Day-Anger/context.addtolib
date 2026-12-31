# tests/test_qr.py
"""Unit tests for resources/lib/utils/qr.py (stdlib-only QR generator).

No Kodi, no network: the module must stay importable without mocks.
Run with: python tests/run_all.py
"""

from __future__ import annotations

import ast
import hashlib
import os
import struct
import zlib

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.utils.qr as qr


class QrVectorsCase(helpers.AddonTestCase):
    def test_format_bits_known_vector(self):
        # Thonky worked example: EC level L + mask 0 -> 0x77C4
        self.assertEqual(qr._format_bits(0), 0x77C4)

    def test_format_placement_anchors(self):
        # same vector: bit0 (LSB) = 0 at (8,0); bit14 (MSB) = 1 at (0,8)
        mods, _func = qr._blank(1)
        qr._draw_format(mods, len(mods), 0)
        self.assertEqual(mods[0][8], 0)
        self.assertEqual(mods[8][0], 1)

    def test_version_bits_known_vector(self):
        # version 7 -> 0x07C94 (published BCH reference value)
        self.assertEqual(qr._version_bits(7), 0x07C94)

    def test_version_placement_anchors(self):
        # LSB-first: bit0 at (n-11, 0), bit2 at (n-9, 0); 0x07C94 = ...0100
        mods, func = qr._blank(7)
        qr._draw_version(mods, func, 7)
        n = 4 * 7 + 17
        self.assertEqual(mods[0][n - 11], 0)
        self.assertEqual(mods[0][n - 9], 1)

    def test_rs_remainder_known_vector(self):
        # Thonky error-correction worked example: 16 data codewords,
        # degree-10 generator -> fixed EC codewords (exact values, not
        # just self-consistency: a reflected generator is self-consistent
        # too but wrong on the wire)
        gen = qr._rs_generator(10)
        data = [32, 91, 11, 120, 209, 114, 220, 77, 67, 64, 236, 17, 236, 17, 236, 17]
        self.assertEqual(qr._rs_remainder(data, gen),
                         [196, 35, 39, 119, 235, 215, 231, 226, 93, 23])


class QrVersionCase(helpers.AddonTestCase):
    def test_v1_boundary(self):
        _m, v = qr.qr_matrix('A' * 17)
        self.assertEqual(v, 1)
        _m, v = qr.qr_matrix('A' * 18)
        self.assertEqual(v, 2)

    def test_authorize_url_length_lands_on_v11(self):
        _m, v = qr.qr_matrix('A' * 280)
        self.assertEqual(v, 11)

    def test_v15_cap_and_overflow(self):
        _m, v = qr.qr_matrix('A' * 520)
        self.assertEqual(v, 15)
        with self.assertRaises(qr.QRError):
            qr.qr_matrix('A' * 521)

    def test_empty_raises(self):
        with self.assertRaises(qr.QRError):
            qr.qr_matrix('')

    def test_utf8_counted_in_bytes(self):
        _m, v = qr.qr_matrix('Привет')  # 12 bytes -> fits v1 (17)
        self.assertEqual(v, 1)

    def test_bad_geometry_raises(self):
        with self.assertRaises(qr.QRError):
            qr.qr_png_bytes('A', scale=0)
        with self.assertRaises(qr.QRError):
            qr.qr_png_bytes('A', quiet=-1)


class QrStructureCase(helpers.AddonTestCase):
    def test_size_formula_and_finders(self):
        mods, v = qr.qr_matrix('A')
        self.assertEqual(v, 1)
        self.assertEqual(len(mods), 21)
        for x, y in ((0, 0), (0, 6), (6, 0), (6, 6),
                     (14, 0), (20, 0), (14, 6), (20, 6),
                     (0, 14), (0, 20), (6, 14), (6, 20)):
            self.assertTrue(mods[y][x], (x, y))
        self.assertFalse(mods[1][1])  # finder inner light ring
        self.assertTrue(mods[3][3])  # finder center

    def test_timing_and_dark_module(self):
        mods, _v = qr.qr_matrix('A')
        self.assertTrue(mods[6][8])
        self.assertFalse(mods[6][9])
        self.assertTrue(mods[8][13])  # dark module (4*1+9, 8)

    def test_no_unset_cells(self):
        mods, _v = qr.qr_matrix('https://www.dropbox.com/oauth2/authorize?client_id=test&x=' + 'y' * 200)
        for row in mods:
            for cell in row:
                self.assertIsInstance(cell, bool)

    def test_deterministic(self):
        text = 'https://www.dropbox.com/oauth2/authorize?client_id=test'
        self.assertEqual(qr.qr_png_bytes(text), qr.qr_png_bytes(text))


class QrPngCase(helpers.AddonTestCase):
    def _parse(self, blob):
        self.assertTrue(blob.startswith(b'\x89PNG\r\n\x1a\n'))
        pos = 8
        chunks = {}
        while pos < len(blob):
            (length,) = struct.unpack('>I', blob[pos:pos + 4])
            typ = blob[pos + 4:pos + 8]
            chunks.setdefault(typ, []).append(blob[pos + 8:pos + 8 + length])
            pos += 12 + length
        width, height, depth, color, _comp, _filt, _lace = struct.unpack(
            '>IIBBBBB', chunks[b'IHDR'][0])
        self.assertEqual(width, height)
        self.assertEqual(depth, 8)
        self.assertEqual(color, 0)  # grayscale
        raw = zlib.decompress(b''.join(chunks[b'IDAT']))
        rows = []
        stride = width + 1
        for i in range(height):
            self.assertEqual(raw[i * stride], 0)  # filter type 0
            rows.append(raw[i * stride + 1:(i + 1) * stride])
        return width, rows

    def test_png_shape_and_quiet_zone(self):
        width, rows = self._parse(qr.qr_png_bytes('A'))
        self.assertEqual(width, (21 + 8) * 5)
        self.assertEqual(rows[0][0], 255)  # quiet-zone corner is light
        self.assertEqual(rows[-1][-1], 255)

    def test_png_finder_pixels(self):
        width, rows = self._parse(qr.qr_png_bytes('A', scale=3, quiet=4))
        step = 3
        off = 4 * step
        self.assertEqual(rows[off][off], 0)  # finder outer corner dark
        self.assertEqual(rows[off + step][off + step], 255)  # inner ring light
        self.assertEqual(rows[off + 3 * step - 1][off + 3 * step - 1], 0)  # center dark

    def test_png_big_url(self):
        width, rows = self._parse(qr.qr_png_bytes('https://x.test/' + 'z' * 270))
        self.assertEqual(width, (4 * 11 + 17 + 8) * 5)


class QrHygieneCase(helpers.AddonTestCase):
    def test_stdlib_only_no_kodi_imports(self):
        with open(os.path.join(helpers.REPO_ROOT, 'resources', 'lib', 'utils', 'qr.py'),
                  encoding='utf-8') as f:
            tree = ast.parse(f.read())
        allowed = {'struct', 'zlib', '__future__'}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertIn(alias.name.split('.')[0], allowed)
            elif isinstance(node, ast.ImportFrom):
                self.assertIn((node.module or '').split('.')[0], allowed)

    def test_golden_regression_pin(self):
        # byte-exact pin of a decoder-verified render (OpenCV detectAndDecode
        # round-trips this payload): any encoder change must be deliberate
        digest = hashlib.sha256(qr.qr_png_bytes('HELLO-QR')).hexdigest()
        self.assertEqual(digest,
                         'c784fa75bd5457f9490d372ee231b5150e13abfa124af2f0ce2a54301a53294f')
