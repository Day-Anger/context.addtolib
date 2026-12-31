# tests/test_regressions.py
"""Regression tests for the Kodi 21 (Omega/Piers) port fixes.

Each test class targets one fix made during the rewrite:

- ``remtmp()`` — no longer crashes when TMP/TMPA are missing; splits the
  progress step between the two dirs when both exist.
- ``DOS.rmdir()`` / ``DOS.remove()`` — return True for missing paths
  instead of raising.
- ``DOS.isvfs()`` — distinguishes local (0) / registered VFS (1) / missing
  (-1); ``DOS.exists_vfs()`` works around the ``xbmcvfs.exists()`` directory
  quirk (a dir without a trailing slash "does not exist").
- ``parse_backupname()`` — detects the legacy DD-MM-YY order (v1.0.16)
  vs the current YY-MM-DD (v1.0.17+) by comparing both readings with today.
- ``_backup()`` / ``_restore_lib()`` — local library flow: zip is created
  in the profile, TMP/TMPA stay clean, restore brings the .strm back.
- ``add_mov()`` / ``TVS.os_create()`` — write .strm files; folder items are
  rejected unless ``rawadd``; uncreatable TVS folder raises ``AddonError``.
- ``join_tvs()`` — merges TV shows into a new or existing folder.

Run with:  python tests/run_all.py
"""

from __future__ import annotations

import os
import time
import unittest
from types import SimpleNamespace
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib import common  # noqa: E402  (needs sys.path + argv first)
import resources.lib.repositories.dos as DOS  # noqa: E402
from resources.lib.constants import (  # noqa: E402
    Empty, TAG_ERR_INCINPUT, TAG_ERR_NOTFILE, TAG_ERR_OK, TAG_MNU_NEW,
    TAG_PAR_TVSPACK_FILE, TAG_TTL_CLRERRD, TAG_TTL_CLRERRDT,
)
from resources.lib.exceptions import AddonError  # noqa: E402
from resources.lib.models.ctvsobj import TVS  # noqa: E402


class TestRemtmp(helpers.AddonTestCase):
    """remtmp(): TMP/TMPA cleanup with progress steps."""

    def test_remtmp_removes_both_tmp_dirs(self):
        tmp = os.path.join(self.profile, "TMP")
        tmpa = os.path.join(self.profile, "TMPA")
        os.makedirs(tmp)
        os.makedirs(tmpa)
        progress = mock.Mock()

        common.remtmp(progress, 20)

        self.assertFalse(os.path.exists(tmp))
        self.assertFalse(os.path.exists(tmpa))
        # stepv is split between the two dirs
        self.assertEqual(progress.step.call_count, 2)
        for call in progress.step.call_args_list:
            self.assertEqual(call.args[0], str(TAG_TTL_CLRERRD))
            self.assertEqual(call.args[1], 10.0)

    def test_remtmp_nothing_to_remove_steps_once(self):
        progress = mock.Mock()

        common.remtmp(progress, 20)

        progress.step.assert_called_once()
        self.assertEqual(progress.step.call_args.args[0], str(TAG_TTL_CLRERRDT))
        self.assertEqual(progress.step.call_args.args[1], 20)


class TestDOS(helpers.AddonTestCase):
    """dos.py: missing-path guards, isvfs(), exists_vfs() quirk."""

    def test_rmdir_missing_returns_true(self):
        self.assertTrue(DOS.rmdir(os.path.join(self.profile, "no_dir")))

    def test_remove_missing_returns_true(self):
        self.assertTrue(DOS.remove(os.path.join(self.profile, "no_dir")))

    def test_isvfs_local_dir_returns_0(self):
        self.assertEqual(DOS.isvfs(self.profile), 0)

    def test_isvfs_registered_vfs_returns_1(self):
        self.register_vfs("smb://server/share/")
        self.assertEqual(DOS.isvfs("smb://server/share/"), 1)

    def test_isvfs_missing_returns_minus1(self):
        self.assertEqual(DOS.isvfs("smb://missing/share/"), -1)

    def test_existsvfs_finds_dir_without_trailing_slash(self):
        import xbmcvfs
        # Kodi quirk: a directory without a trailing slash "does not exist"
        self.assertFalse(xbmcvfs.exists(self.profile))
        # exists_vfs() tries the slash variants and finds it
        self.assertTrue(DOS.exists_vfs(self.profile))

    def test_existsvfs_finds_file(self):
        fpath = os.path.join(self.profile, "f.txt")
        with open(fpath, "w", encoding="utf-8") as f:
            f.write("x")
        self.assertTrue(DOS.exists_vfs(fpath))

    def test_existsvfs_missing_returns_false(self):
        self.assertFalse(DOS.exists_vfs(os.path.join(self.profile, "nope")))


class TestParseBackupname(helpers.AddonTestCase):
    """parse_backupname(): current YY-MM-DD vs legacy DD-MM-YY order.

    Deterministic cases (no dependency on today's date beyond year >= 2026):
    the YY-MM-DD format only exists since TAG_PAR_PORTYEAR (2026, v1.0.17
    port); anything whose YY-MM-DD reading predates it or lands in the
    future must be read as legacy DD-MM-YY.
    """

    def test_current_yy_mm_dd(self):
        # today's date in the current format -> parsed as-is
        today = time.localtime()[:3]
        yy = today[0] - 2000
        name = "atl.backup.%02d-%02d-%02d.12-30-00.CN.zip" % (yy, today[1], today[2])
        self.assertEqual(
            common.parse_backupname(name),
            (str(today[0]), "%02d" % today[1], "%02d" % today[2], "12", "30", "00", "CN"),
        )

    def test_legacy_dd_mm_yy(self):
        # v1.0.16 wrote DD-MM-YY: day first. Legacy backup made TODAY
        # (the case that must not fail on days 1-26 of every month).
        today = time.localtime()[:3]
        yy = today[0] - 2000
        name = "atl.backup.%02d-%02d-%02d.12-30-00.CN.zip" % (today[2], today[1], yy)
        self.assertEqual(
            common.parse_backupname(name),
            (str(today[0]), "%02d" % today[1], "%02d" % today[2], "12", "30", "00", "CN"),
        )

    def test_legacy_future_reading(self):
        # '27-08-21': YY-MM-DD reading = 2027-08-21 (future) -> legacy 2021-08-27
        self.assertEqual(
            common.parse_backupname("atl.backup.27-08-21.12-30-00.CN.zip"),
            ("2021", "08", "27", "12", "30", "00", "CN"),
        )

    def test_legacy_pre_port_year(self):
        # '15-03-20': YY-MM-DD reading = 2015 (format did not exist) -> legacy 2020-03-15
        self.assertEqual(
            common.parse_backupname("atl.backup.15-03-20.12-30-00.CN.zip"),
            ("2020", "03", "15", "12", "30", "00", "CN"),
        )

    def test_legacy_late_2026(self):
        # '15-12-26': YY-MM-DD reading = 2015 (< PORTYEAR) -> legacy 2026-12-15
        # (old v1.0.16 install still active after the port)
        self.assertEqual(
            common.parse_backupname("atl.backup.15-12-26.12-30-00.CN.zip"),
            ("2026", "12", "15", "12", "30", "00", "CN"),
        )

    def test_current_future_impossible(self):
        # '26-12-15' read on 2026-09-04: YY-MM-DD = 2026-12-15 is in the future
        # -> impossible for the current format -> legacy 2015-12-26.
        # The probe day is fixed: the rule is about the reading against the
        # clock of the parse, so the test must not depend on the real day.
        fake_now = time.struct_time((2026, 9, 4, 12, 0, 0, 0, 0, 0))
        with mock.patch.object(common.time, 'localtime', return_value=fake_now):
            self.assertEqual(
                common.parse_backupname("atl.backup.26-12-15.12-30-00.CN.zip"),
                ("2015", "12", "26", "12", "30", "00", "CN"),
            )

    def test_malformed_returns_zeros(self):
        self.assertEqual(
            common.parse_backupname("atl.backup.xx-08-27.12-30-00.CN.zip"),
            ("2000", "00", "00", "12", "30", "00", "CN"),
        )

    def test_malformed_short_name_no_crash(self):
        # Regression: 'atl.backup.foo.zip' has too few dot-parts;
        # get_all_backups() filters only by the 'atl.backup.' prefix, so such
        # a file in the backup dir must not crash with IndexError.
        self.assertEqual(
            common.parse_backupname("atl.backup.foo.zip"),
            ("2000", "00", "00", "00", "00", "00", ""),
        )

    def test_empty_returns_empty(self):
        self.assertEqual(common.parse_backupname(""), Empty)


class TestBackupRestore(helpers.AddonTestCase):
    """_backup()/_restore_lib(): local library flow."""

    def _make_lib(self) -> str:
        lib = os.path.join(self.profile, "LIB")
        os.makedirs(lib)
        with open(os.path.join(lib, "movie.strm"), "w", encoding="utf-8") as f:
            f.write("plugin://movie")
        return lib

    def _zips(self) -> list:
        return [f for f in os.listdir(self.profile)
                if f.startswith("atl.backup.") and f.endswith(".zip")]

    def test_backup_local_creates_zip(self):
        self._make_lib()

        common._backup("", "", auto=True)

        zips = self._zips()
        self.assertEqual(len(zips), 1)
        # local flow must not leave TMP/TMPA behind
        self.assertFalse(os.path.exists(os.path.join(self.profile, "TMP")))
        self.assertFalse(os.path.exists(os.path.join(self.profile, "TMPA")))

    def test_restore_lib_local_restores_strm(self):
        lib = self._make_lib()
        common._backup("", "", auto=True)
        zips = self._zips()
        self.assertEqual(len(zips), 1)
        os.remove(os.path.join(lib, "movie.strm"))

        result = common._restore_lib(zips[0], "", "")

        self.assertEqual(result, TAG_ERR_OK)
        with open(os.path.join(lib, "movie.strm"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "plugin://movie")


class TestAddMOV(helpers.AddonTestCase):
    """add_mov(): .strm creation and the folder/rawadd guard."""

    def test_addmov_creates_strm_file(self):
        items = SimpleNamespace(vid_is_folder=False, vid_curr="My Movie", vid_link="plugin://movie")

        result = common.add_mov(items, "My Movie", "plugin://%s")

        self.assertEqual(result, TAG_ERR_OK)
        strm_path = os.path.join(self.profile, "LIB", "Movies", "my.movie.strm")
        self.assertTrue(os.path.exists(strm_path))
        with open(strm_path, encoding="utf-8") as f:
            self.assertEqual(f.read(), "plugin://my.movie.strmplugin://movie")

    def test_addmov_folder_returns_notfile_unless_rawadd(self):
        items = SimpleNamespace(vid_is_folder=True, vid_curr="Folder", vid_link="plugin://x")

        self.assertEqual(common.add_mov(items, "", "", False), TAG_ERR_NOTFILE)
        # rawadd bypasses the folder guard
        self.assertEqual(common.add_mov(items, "", "", True), TAG_ERR_OK)


class TestTVSOSCreate(helpers.AddonTestCase):
    """TVS.os_create(): writes .strm files, raises on uncreatable folder."""

    def test_os_create_writes_strm_files(self):
        show_dir = os.path.join(self.profile, "LIB", "TV Shows", "Show")
        tvs = TVS("tvs.pack", show_dir, False)
        src_id = tvs.append_source("Source", "plugin://src")
        tvs.append_episode("Ep1", "Show s01e01", "plugin://ep1", src_id, season="01")

        tvs.os_create("plugin://%s")

        self.assertTrue(os.path.exists(show_dir))
        strm_files = [f for f in os.listdir(show_dir) if f.endswith(".strm")]
        self.assertEqual(strm_files, ["Show s01e01.strm"])
        # pack file exported alongside
        self.assertTrue(os.path.exists(os.path.join(show_dir, "tvs.pack")))

    def test_os_create_raises_when_folder_uncreatable(self):
        show_dir = os.path.join(self.profile, "LIB", "TV Shows", "Show")
        tvs = TVS("tvs.pack", show_dir, False)
        self.fail_mkdirs(self.profile)

        with self.assertRaises(AddonError):
            tvs.os_create("plugin://%s")


class TestJoinTVSs(helpers.AddonTestCase):
    """join_tvs(): merges TV shows into a new or existing folder."""

    def test_join_into_new_folder(self):
        # the merged folder is created from the SANITIZED name
        # (create_name_once lowercases etc.), not the raw user input.
        main_path = os.path.join(self.profile, "LIB", "TV Shows", "show")
        join_path = os.path.join(self.profile, "LIB", "TV Shows", "Other")
        with mock.patch.object(common.CTVS, "TVS") as m_tvs, \
             mock.patch.object(common.CTVS, "CLinkTable") as m_clt:
            main_tvs = m_tvs.return_value
            main_tvs.lib_name = "Show"
            main_tvs.lib_path = main_path
            link_table = m_clt.return_value

            result = common.join_tvs([join_path], "", "Show", link_table)

        self.assertEqual(result[0], TAG_ERR_OK)
        self.assertEqual(result[1], main_path)
        self.assertEqual(result[2], "Show")
        # main TVS created with isFound=False, target with True
        self.assertEqual(m_tvs.call_args_list[0].args, (TAG_PAR_TVSPACK_FILE, main_path, False))
        self.assertEqual(m_tvs.call_args_list[1].args, (TAG_PAR_TVSPACK_FILE, join_path, True))
        main_tvs.join_tvs.assert_called_once()
        link_table.chpath.assert_called_once()
        link_table.save.assert_called_once()
        main_tvs.dexport.assert_called_once()

    def test_join_into_existing_main_path(self):
        main_path = os.path.join(self.profile, "LIB", "TV Shows", "Show")
        os.makedirs(main_path)
        with mock.patch.object(common.CTVS, "TVS") as m_tvs, \
             mock.patch.object(common.CTVS, "CLinkTable") as m_clt:
            main_tvs = m_tvs.return_value
            main_tvs.lib_name = "Show"
            main_tvs.lib_path = main_path
            link_table = m_clt.return_value

            result = common.join_tvs([main_path], main_path, "", link_table)

        self.assertEqual(result[0], TAG_ERR_OK)
        # mainPath removed from joinPaths -> no target TVS created
        m_tvs.assert_called_once_with(TAG_PAR_TVSPACK_FILE, main_path, True)
        main_tvs.join_tvs.assert_not_called()

    def test_join_with_int_main_path_returns_error(self):
        # mainTVSPath can be TAG_MNU_NEW (int) when the caller
        # picked "New TVS" but entered an empty name - must return an error
        # instead of crashing in TVS()/DOS.getdir().
        result = common.join_tvs([], TAG_MNU_NEW, "", mock.Mock())
        self.assertEqual(result[0], TAG_ERR_INCINPUT)


if __name__ == "__main__":
    unittest.main()