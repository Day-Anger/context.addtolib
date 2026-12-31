# tests/test_dos.py
"""Unit tests for resources/lib/repositories/dos.py (DOS file ops)."""

from __future__ import annotations

import os
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib.constants import Empty, FRead, FWrite
from resources.lib.repositories import dos as DOS


class TestDOSPaths(helpers.AddonTestCase):
    def test_join_uses_os_sep(self):
        self.assertEqual(DOS.join("a", "b"), os.path.join("a", "b"))

    def test_join_forward_slash_detected(self):
        # Fixed: `any(BkSlash in j for j in jargs)` checks substrings, so a
        # forward-slash argument switches the join separator to "/".
        self.assertEqual(DOS.join("a/", "b"), "a/b")

    def test_split(self):
        self.assertEqual(DOS.split(os.path.join("a", "b")), (os.path.join("a"), "b"))

    def test_getdir(self):
        self.assertEqual(DOS.getdir(os.path.join("a", "b")), "b")

    def test_gettail(self):
        self.assertEqual(DOS.gettail(os.path.join("a", "b")), "a")

    def test_unsl(self):
        self.assertEqual(DOS.unsl("a\\"), "a")
        self.assertEqual(DOS.unsl("a"), "a")
        self.assertEqual(DOS.unsl(""), Empty)

    def test_pathsep(self):
        self.assertEqual(DOS.pathsep("a\\b"), os.sep)
        self.assertEqual(DOS.pathsep("a/b"), "/")

    def test_convpath(self):
        self.assertEqual(DOS.convpath("a\\b", "/"), "a/b")

    def test_compath_case_insensitive(self):
        self.assertTrue(DOS.compath("A\\B", "a\\b"))
        self.assertFalse(DOS.compath("A\\B", "a\\c"))

    def test_compath_start(self):
        self.assertTrue(DOS.compath_start("a\\b\\c", "a\\b"))
        self.assertFalse(DOS.compath_start("a\\c", "a\\b"))


class TestDOSFiles(helpers.AddonTestCase):
    def test_mkdirs_creates_dir(self):
        d = os.path.join(self.profile, "new", "deep")
        DOS.mkdirs(d)
        self.assertTrue(os.path.isdir(d))

    def test_copyf_and_delf(self):
        src = os.path.join(self.profile, "src.txt")
        dst = os.path.join(self.profile, "dst.txt")
        with open(src, "w", encoding="utf-8") as f:
            f.write("data")
        self.assertTrue(DOS.copyf(src, dst))
        self.assertTrue(os.path.exists(dst))
        self.assertTrue(DOS.delf(dst))
        self.assertFalse(os.path.exists(dst))

    def test_listdir(self):
        d = os.path.join(self.profile, "d")
        os.makedirs(os.path.join(d, "sub"))
        with open(os.path.join(d, "f.txt"), "w", encoding="utf-8") as f:
            f.write("x")
        dirs, files = DOS.listdir(d)
        self.assertEqual(dirs, ["sub"])
        self.assertEqual(files, ["f.txt"])

    def test_file_write_read_roundtrip(self):
        fname = "data.txt"
        fpath = self.profile
        self.assertEqual(DOS.file(fname, fpath, "content", FWrite), Empty)
        self.assertEqual(DOS.file(fname, fpath, f_type=FRead), "content")

    def test_file_no_overwrite_returns_minus1(self):
        fname = "data.txt"
        fpath = self.profile
        DOS.file(fname, fpath, "content", FWrite)
        self.assertEqual(DOS.file(fname, fpath, "new", FWrite, f_rew=False), -1)

    def test_file_read_missing_returns_minus1(self):
        self.assertEqual(DOS.file("nope.txt", self.profile, f_type=FRead), -1)

    def test_file2_fullpath(self):
        full = os.path.join(self.profile, "full.txt")
        DOS.file2(full, "x", FWrite)
        self.assertEqual(DOS.file2(full, f_type=FRead), "x")

    def test_walk(self):
        d = os.path.join(self.profile, "w")
        os.makedirs(os.path.join(d, "sub"))
        with open(os.path.join(d, "f.txt"), "w", encoding="utf-8") as f:
            f.write("x")
        result = list(DOS.walk(d))
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0][0], os.path.join(d, "sub"))
        self.assertEqual(result[1][0], d)
        self.assertEqual(result[1][2], ["f.txt"])

    def test_scan_walk(self):
        d = os.path.join(self.profile, "s")
        os.makedirs(os.path.join(d, "sub"))
        with open(os.path.join(d, "f.txt"), "w", encoding="utf-8") as f:
            f.write("x")
        with open(os.path.join(d, "sub", "g.txt"), "w", encoding="utf-8") as f:
            f.write("y")
        files = list(DOS.scan_walk(d))
        self.assertEqual(len(files), 2)
        self.assertIn(os.path.join(d, "f.txt"), files)
        self.assertIn(os.path.join(d, "sub", "g.txt"), files)

    def test_del_files_list_with_mask(self):
        d = os.path.join(self.profile, "m")
        os.makedirs(d)
        for name in ("a.strm", "b.txt"):
            with open(os.path.join(d, name), "w", encoding="utf-8") as f:
                f.write("x")
        DOS.del_files_list(
            [os.path.join(d, "a.strm"), os.path.join(d, "b.txt")],
            maskfn=lambda f: f.endswith(".strm"),
        )
        self.assertFalse(os.path.exists(os.path.join(d, "a.strm")))
        self.assertTrue(os.path.exists(os.path.join(d, "b.txt")))

    def test_copyfls_copies_and_moves(self):
        src = os.path.join(self.profile, "src")
        dst = os.path.join(self.profile, "dst")
        os.makedirs(src)
        os.makedirs(dst)  # xbmcvfs.copy does not create the target dir
        with open(os.path.join(src, "f.txt"), "w", encoding="utf-8") as f:
            f.write("x")
        DOS.copyfls(src, dst, move=True)
        self.assertTrue(os.path.exists(os.path.join(dst, "f.txt")))
        self.assertFalse(os.path.exists(src))

    def test_exists(self):
        f = os.path.join(self.profile, "Movie.strm")
        with open(f, "w", encoding="utf-8") as fh:
            fh.write("x")
        self.assertTrue(DOS.exists(f))
        self.assertFalse(DOS.exists(os.path.join(self.profile, "nope")))

    def test_file_rewrite_atomic_no_tmp_left(self):
        # Regression: a rewrite must go through .tmp + rename -
        # no .tmp remains and the content is the new one.
        fname = "state.pack"
        DOS.file(fname, self.profile, "old", FWrite)
        DOS.file(fname, self.profile, "new", FWrite, f_rew=True)
        self.assertEqual(DOS.file(fname, self.profile, f_type=FRead), "new")
        self.assertFalse(os.path.exists(os.path.join(self.profile, fname + ".tmp")))

    def test_exists_fast_path_no_parent_listing(self):
        # Regression: an existing file must be detected via a
        # single xbmcvfs.exists probe, without listing the parent directory.
        import xbmcvfs
        f = os.path.join(self.profile, "Movie.strm")
        with open(f, "w", encoding="utf-8") as fh:
            fh.write("x")
        listings = {"n": 0}
        orig_listdir = xbmcvfs.listdir
        def counting_listdir(p):
            listings["n"] += 1
            return orig_listdir(p)
        with mock.patch.object(xbmcvfs, "listdir", counting_listdir):
            self.assertTrue(DOS.exists(f))
        self.assertEqual(listings["n"], 0, "fast path must not list the parent")

    def test_a_relative_path_is_refused_and_logged(self):
        # Regression: a path without a drive and without a protocol is
        # resolved by Kodi against the running script - it becomes
        # "script://<addon id>/<file>" and the file is never read.
        # The VFS must not be asked for it at all.
        import xbmcvfs
        with mock.patch.object(xbmcvfs, "listdir") as listing:
            self.assertEqual(DOS.listdir("tvs.pack"), ([], []))
        listing.assert_not_called()

    def test_a_relative_path_is_not_written(self):
        import xbmcvfs
        with mock.patch.object(xbmcvfs, "File") as opener:
            self.assertEqual(DOS.file("tvs.pack", Empty, "x", FWrite), -1)
        opener.assert_not_called()

    def test_an_absolute_path_is_not_refused(self):
        self.assertFalse(DOS.is_relative(os.path.join(self.profile, "tvs.pack")))
        self.assertFalse(DOS.is_relative("special://home/addons/x/tvs.pack"))
        self.assertTrue(DOS.is_relative("tvs.pack"))
        self.assertTrue(DOS.is_relative(os.path.join("Show", "tvs.pack")))

    def test_jsp_path_escapes_json(self):
        # Regression: a path with quotes/backslashes must be
        # escaped for the JSON command, not silently scanned as empty.
        p = DOS._jsp_path('C:\\Movies\\My "Show"')
        import json as _json
        # embedding into the template must produce a valid JSON document
        cmd = ('{"jsonrpc": "2.0", "method": "Files.GetDirectory",'
               ' "params": {"directory":"%s"}, "id": "1"}') % p
        self.assertEqual(_json.loads(cmd)["params"]["directory"],
                         'C:\\Movies\\My "Show"')