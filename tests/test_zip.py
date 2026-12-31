# tests/test_zip.py
"""Unit tests for resources/lib/repositories/zip.py (CZIP backup archive)."""

from __future__ import annotations

import os
import zipfile
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib import persistence
from resources.lib.common import _portable, _restore
from resources.lib.kodi.un import LIB
from resources.lib.repositories.zip import CZIP


class TestCZIP(helpers.AddonTestCase):
    def _make_lib(self):
        lib = os.path.join(self.profile, "LIB")
        os.makedirs(lib)
        with open(os.path.join(lib, "movie.strm"), "w", encoding="utf-8") as f:
            f.write("plugin://movie")
        return lib

    def test_zipdir_actually_compresses(self):
        """A ZipInfo defaults to ZIP_STORED, so writestr must not store every
        member uncompressed: the archive comes out bigger than the files
        it held.  The library is many tiny files, so this matters."""
        lib = self._make_lib()
        with open(os.path.join(lib, "big.strm"), "w", encoding="utf-8") as f:
            f.write("plugin://" + "a" * 4000)
        zpath = os.path.join(self.profile, "compressed.zip")
        z = CZIP(zpath)
        z.zipdir(lib, mock.Mock(), template=[".strm"])
        z.close()

        with zipfile.ZipFile(zpath) as zf:
            infos = zf.infolist()
            self.assertTrue(infos)
            for info in infos:
                self.assertEqual(info.compress_type, zipfile.ZIP_DEFLATED,
                                 'member stored uncompressed')
            raw = sum(i.file_size for i in infos)
            stored = sum(i.compress_size for i in infos)
        self.assertLess(stored, raw, 'compressible content was not compressed')

    def test_zipdir_crc_unzip_roundtrip(self):
        lib = self._make_lib()
        zpath = os.path.join(self.profile, "test.zip")
        z = CZIP(zpath)
        count = z.zipdir(lib, mock.Mock(), template=[".strm"])
        z.close()
        self.assertEqual(count, 1)
        self.assertTrue(os.path.exists(zpath))

        zr = CZIP(zpath, "r")
        self.assertTrue(zr.crc())
        out = os.path.join(self.profile, "out")
        os.makedirs(out)
        zr.unzip(out)
        zr.close()
        self.assertTrue(os.path.exists(os.path.join(out, "movie.strm")))
        with open(os.path.join(out, "movie.strm"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "plugin://movie")

    def test_is_templ(self):
        z = CZIP(os.path.join(self.profile, "x.zip"))
        self.assertTrue(z.is_templ("movie.strm", [".strm"]))
        self.assertFalse(z.is_templ("movie.txt", [".strm"]))
        z.close()

    def _make_legacy_zip(self, name_bytes, content=b"plugin://movie"):
        """Build a legacy (pre-UTF-8-flag) archive the way py2-era writers did:
        raw name bytes in the headers, flag_bits=0. zipfile always sets the
        UTF-8 flag for non-ASCII str names, so we patch raw bytes in."""
        import struct
        import zipfile as zf
        zpath = os.path.join(self.profile, "legacy.zip")
        with zf.ZipFile(zpath, "w") as z:
            z.writestr(zf.ZipInfo("x" * len(name_bytes)), content)
        data = open(zpath, "rb").read()
        assert data.count(b"x" * len(name_bytes)) == 2  # local header + central dir
        data = data.replace(b"x" * len(name_bytes), name_bytes)
        # clear the UTF-8 flag (0x800) in local header and central directory
        i = data.find(b"PK\x03\x04")
        data = data[: i + 6] + struct.pack("<H", 0) + data[i + 8 :]
        j = data.find(b"PK\x01\x02")
        data = data[: j + 8] + struct.pack("<H", 0) + data[j + 10 :]
        open(zpath, "wb").write(data)
        return zpath

    def test_unzip_legacy_utf8_noflag(self):
        # Regression: legacy archive, name is valid UTF-8 bytes
        # without the 0x800 flag -> unzip must not raise KeyError.
        zpath = self._make_legacy_zip("ТВ Шоу/эпизод.strm".encode("utf-8"))
        zr = CZIP(zpath, "r")
        out = os.path.join(self.profile, "out1")
        os.makedirs(out)
        zr.unzip(out)
        zr.close()
        target = os.path.join(out, "ТВ Шоу", "эпизод.strm")
        self.assertTrue(os.path.exists(target), "extracted file missing")
        with open(target, "rb") as f:
            self.assertEqual(f.read(), b"plugin://movie")

    def test_unzip_legacy_cp1251_noflag(self):
        # Regression: legacy py2-era archive with cp1251 name bytes
        # (lossy restore with U+FFFD, LOGWARNING) -> unzip must not crash.
        zpath = self._make_legacy_zip("малой.strm".encode("cp1251"))
        zr = CZIP(zpath, "r")
        out = os.path.join(self.profile, "out2")
        os.makedirs(out)
        zr.unzip(out)  # must not raise
        zr.close()
        # file extracted under the lossy-replaced name
        extracted = os.listdir(out)
        self.assertEqual(len(extracted), 1)
        with open(os.path.join(out, extracted[0]), "rb") as f:
            self.assertEqual(f.read(), b"plugin://movie")

    def _make_zip_with_names(self, names, content=b"x"):
        """Plain zip with arbitrary entry names (for zip-slip tests)."""
        import zipfile as zf
        zpath = os.path.join(self.profile, "slip.zip")
        with zf.ZipFile(zpath, "w") as z:
            for n in names:
                z.writestr(n, content)
        return zpath

    def test_unzip_zip_slip_rejected(self):
        # Regression: crafted entry names must not write outside
        # the target root.
        zpath = self._make_zip_with_names([
            "../evil.txt",
            "/abs.txt",
            "C:\\abs.txt",
            "smb://host/share/x",
            "ok.txt",
        ])
        zr = CZIP(zpath, "r")
        out = os.path.join(self.profile, "out3")
        os.makedirs(out)
        zr.unzip(out)
        zr.close()
        # only the safe entry extracted
        self.assertEqual(os.listdir(out), ["ok.txt"])
        # nothing written outside the target root
        self.assertFalse(os.path.exists(os.path.join(self.profile, "evil.txt")))
        self.assertFalse(os.path.exists(os.path.join(out, "..", "evil.txt")))

    def test_zipdir_empty_walk_returns_zero(self):
        # Regression: a nonexistent/empty library root must not
        # ZeroDivisionError; it returns 0.
        z = CZIP(os.path.join(self.profile, "empty.zip"))
        count = z.zipdir(os.path.join(self.profile, "no_such_dir"), mock.Mock())
        z.close()
        self.assertEqual(count, 0)

    def test_zipdir_prefix_strip_not_replace_all(self):
        # Regression: the entry name is derived by prefix-strip;
        # a path substring occurring later in a name must not be corrupted.
        lib = os.path.join(self.profile, "LIB")
        os.makedirs(os.path.join(lib, "TV Shows", "Show LIB extra"))
        with open(os.path.join(lib, "TV Shows", "Show LIB extra", "e.strm"), "w",
                  encoding="utf-8") as f:
            f.write("plugin://e")
        z = CZIP(os.path.join(self.profile, "p.zip"))
        z.zipdir(lib, mock.Mock())
        z.close()
        zr = CZIP(os.path.join(self.profile, "p.zip"), "r")
        names = [i.filename for i in zr._zipfile.infolist()]
        zr.close()
        # 'LIB' appears inside the show name too - it must survive
        self.assertIn("TV Shows/Show LIB extra/e.strm".replace("/", os.sep)
                      if os.sep in names[0] else "TV Shows/Show LIB extra/e.strm", names)


class TestPortablePaths(helpers.AddonTestCase):
    """Backup portability: LIB.lib <-> @LIB@ placeholder, cross-OS separators."""

    def test_portable_replaces_root_and_normalizes_sep(self):
        root = LIB.lib
        data = (root + os.sep + "TV Shows" + os.sep + "малой"
                + "<**LSTSEP**>" + root + os.sep + "TV Shows" + os.sep + "малой"
                + "<**SRCSEP**>").encode()
        portable = _portable(data)
        self.assertIn(("@LIB@/TV Shows/малой").encode(), portable)
        self.assertNotIn(root.encode(), portable)
        self.assertNotIn(b"\\", portable)

    def test_restore_roundtrip_same_os(self):
        root = LIB.lib
        data = (root + os.sep + "TV Shows" + os.sep + "малой"
                + "<**LSTSEP**>" + root + os.sep + "TV Shows" + os.sep + "малой"
                + "<**SRCSEP**>").encode()
        self.assertEqual(_restore(_portable(data)), data)

    def test_restore_keeps_plugin_urls_untouched(self):
        root = LIB.lib
        data = ("plugin://plugin.video.filmix/serials/1/2?x=1&y=2"
                + "<**LSTSEP**>" + root + os.sep + "TV Shows" + os.sep + "малой"
                + "<**SRCSEP**>").encode()
        restored = _restore(_portable(data))
        self.assertIn(b"plugin://plugin.video.filmix/serials/1/2?x=1&y=2", restored)
        self.assertIn((root + os.sep + "TV Shows" + os.sep + "малой").encode(), restored)

    def test_strm_callurl_path_restored(self):
        root = LIB.lib
        strm_path = root + os.sep + "TV Shows" + os.sep + "малой.strm"
        data = ("plugin://context.addtolib//?#strmtype=#tvs&#strmfile=#" + strm_path
                + "&#strmurl=#plugin://plugin.video.filmix/serials/1/2").encode()
        restored = _restore(_portable(data))
        self.assertEqual(restored, data)

    def test_cross_os_roundtrip(self):
        win_root = "D:\\Kodi\\userdata\\addon_data\\context.addtolib\\LIB"
        linux_root = "/storage/.kodi/userdata/addon_data/context.addtolib/LIB"
        data = (win_root + "\\TV Shows\\малой<**LSTSEP**>"
                + win_root + "\\TV Shows\\малой<**SRCSEP**>").encode()
        with mock.patch.object(type(LIB), "lib", new_callable=mock.PropertyMock, return_value=win_root):
            portable = _portable(data)
        self.assertEqual(portable,
                         ("@LIB@/TV Shows/малой<**LSTSEP**>@LIB@/TV Shows/малой<**SRCSEP**>").encode())
        # Simulate restore on Linux: current root is a Linux path, os.sep is '/'
        with mock.patch.object(type(LIB), "lib", new_callable=mock.PropertyMock, return_value=linux_root), \
             mock.patch("os.sep", "/"):
            restored = _restore(portable)
        self.assertEqual(restored,
                         ("/storage/.kodi/userdata/addon_data/context.addtolib/LIB/TV Shows/малой<**LSTSEP**>"
                          "/storage/.kodi/userdata/addon_data/context.addtolib/LIB/TV Shows/малой<**SRCSEP**>").encode())

    def test_old_backup_without_placeholder_passes_through(self):
        data = b"plugin://plugin.video.filmix/serials/1/2<**LSTSEP**>plugin://x<**SRCSEP**>"
        self.assertEqual(_restore(data), data)

    def test_zipdir_unzip_with_transform_roundtrip(self):
        lib = os.path.join(self.profile, "LIB")
        os.makedirs(os.path.join(lib, "TV Shows", "малой"))
        linktable = (LIB.lib + os.sep + "TV Shows" + os.sep + "малой"
                     + "<**LSTSEP**>" + LIB.lib + os.sep + "TV Shows" + os.sep + "малой"
                     + "<**SRCSEP**>")
        with open(os.path.join(lib, "linktable"), "w", encoding="utf-8") as f:
            f.write(linktable)

        zpath = os.path.join(self.profile, "test.zip")
        z = CZIP(zpath)
        z.zipdir(lib, mock.Mock(), transform=_portable)
        z.close()

        zr = CZIP(zpath, "r")
        out = os.path.join(self.profile, "out")
        os.makedirs(out)
        zr.unzip(out, transform=_restore)
        zr.close()

        with open(os.path.join(out, "linktable"), encoding="utf-8") as f:
            content = f.read()
        # The restored member is not the delimiter text any more: the restore
        # path parses it and writes the document this build writes.
        decoded = persistence.decode_document(content, "LINKTABLE", frozenset((1,)))
        self.assertIsNotNone(decoded, f"restored member is not a document: {content!r}")
        self.assertEqual(decoded[1]["rows"], [
            ["@LIB@/TV Shows/малой", "@LIB@/TV Shows/малой"],
        ])