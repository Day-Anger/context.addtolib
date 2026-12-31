# tests/test_persistence_batch.py
"""Focused regression tests for persistence and transactional operations."""
from __future__ import annotations

import os
from unittest import mock
from zipfile import ZipFile

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib import common
from resources.lib.constants import FWrite, TAG_ERR_BADZIP, TAG_ERR_LIB, TAG_ERR_LIBACT, TAG_PAR_TVSPACK_FILE
from resources.lib.models import ctvsobj as CTVS
from resources.lib.repositories import dos as DOS
from resources.lib.repositories import zip as ZIP_REPO


class _FailingFile:
    def __init__(self, *_args):
        pass

    def write(self, _data):
        return False

    def close(self):
        return None


class PersistenceWriteCase(helpers.AddonTestCase):
    def test_failed_existing_write_keeps_previous_file(self):
        target = os.path.join(self.profile, "state.pack")
        self.assertEqual(DOS.file2(target, "old", f_type=FWrite), "")
        with mock.patch.object(DOS.xbmcvfs, "File", return_value=_FailingFile()):
            result = DOS.file2(target, "new", f_type=FWrite, f_rew=True)
        self.assertEqual(result, -1)
        self.assertEqual(DOS.file2(target, f_type="r"), "old")

    def test_failed_new_write_returns_failure(self):
        target = os.path.join(self.profile, "new.pack")
        with mock.patch.object(DOS.xbmcvfs, "File", return_value=_FailingFile()):
            result = DOS.file2(target, "new", f_type=FWrite)
        self.assertEqual(result, -1)
        self.assertFalse(os.path.exists(target))


class CZIPTransactionCase(helpers.AddonTestCase):
    def test_zipdir_propagates_walk_error(self):
        source = os.path.join(self.profile, "source")
        os.makedirs(source)
        archive_path = os.path.join(self.profile, "backup.zip")
        archive = ZIP_REPO.CZIP(archive_path, FWrite)
        self.addCleanup(archive.close)

        def broken_walk(_path, onerror=None):
            onerror(OSError("inaccessible child"))
            return []

        with mock.patch.object(ZIP_REPO.os, "walk", side_effect=broken_walk):
            with self.assertRaises(OSError):
                archive.zipdir(source, mock.Mock())

    def test_empty_restore_keeps_live_library(self):
        library = os.path.join(self.profile, "LIB")
        os.makedirs(library)
        marker = os.path.join(library, "keep.strm")
        with open(marker, "w", encoding="utf-8") as stream:
            stream.write("plugin://keep")

        backup_dir = os.path.join(self.profile, "backups")
        os.makedirs(backup_dir)
        backup_name = "atl.backup.26-01-01-00-00-00-000000.zip"
        backup_path = os.path.join(backup_dir, backup_name)
        with ZipFile(backup_path, "w"):
            pass

        result = common._restore_lib(backup_name, library, backup_dir)

        self.assertEqual(result, TAG_ERR_BADZIP)
        self.assertTrue(os.path.exists(marker))
        self.assertFalse(os.path.exists(library + ".restore-old"))


class JoinTransactionCase(helpers.AddonTestCase):
    def _make_source(self) -> str:
        source = common.LIB.tvs("Source")
        os.makedirs(source)
        source_tvs = CTVS.TVS(TAG_PAR_TVSPACK_FILE, source, False)
        source_tvs.append_source("Source", "plugin://source")
        self.assertEqual(source_tvs.dexport(), 0)
        return source

    def test_failed_merged_pack_keeps_source(self):
        source = self._make_source()
        destination = common.LIB.tvs("Merged")

        with mock.patch.object(CTVS.TVS, "dexport", return_value=-1):
            result = common.join_tvs([source], "", "Merged", mock.Mock())

        self.assertEqual(result[0], TAG_ERR_LIBACT)
        self.assertTrue(os.path.exists(os.path.join(source, TAG_PAR_TVSPACK_FILE)))
        self.assertFalse(os.path.exists(destination))

    def test_new_name_rejects_existing_destination(self):
        source = self._make_source()
        destination = common.LIB.tvs("Merged")
        os.makedirs(destination)
        pack_path = os.path.join(destination, TAG_PAR_TVSPACK_FILE)
        with open(pack_path, "w", encoding="utf-8") as stream:
            stream.write("keep")

        result = common.join_tvs([source], "", "Merged", mock.Mock())

        self.assertEqual(result[0], TAG_ERR_LIB)
        with open(pack_path, encoding="utf-8") as stream:
            self.assertEqual(stream.read(), "keep")
