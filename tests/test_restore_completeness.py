# tests/test_restore_completeness.py
"""Regression tests for restore archive count validation."""
from __future__ import annotations

import os
from zipfile import ZipFile

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib import common
from resources.lib.constants import TAG_ERR_BADZIP, TAG_ERR_OK


class RestoreCompletenessCase(helpers.AddonTestCase):
    def _setup(self):
        library = os.path.join(self.profile, "LIB")
        os.makedirs(library, exist_ok=True)
        with open(os.path.join(library, "old.strm"), "w", encoding="utf-8") as stream:
            stream.write("plugin://old")
        backup_dir = os.path.join(self.profile, "BACKUPS")
        os.makedirs(backup_dir, exist_ok=True)
        self.set_setting("saveonrest", False)
        return library, backup_dir

    def _archive(self, backup_dir, name, members):
        path = os.path.join(backup_dir, name)
        with ZipFile(path, "w") as archive:
            for member, content in members:
                archive.writestr(member, content)
        return name

    def test_underfilled_archive_keeps_live_library(self):
        library, backup_dir = self._setup()
        name = self._archive(
            backup_dir,
            "atl.backup.26-01-01.00-00-00.2.zip",
            [("new.strm", "plugin://new")],
        )

        result = common._restore_lib(name, library, backup_dir)

        self.assertEqual(result, TAG_ERR_BADZIP)
        self.assertTrue(os.path.exists(os.path.join(library, "old.strm")))
        self.assertFalse(os.path.exists(os.path.join(library, "new.strm")))
        self.assertFalse(os.path.exists(library + ".restore-old"))

    def test_placeholder_count_archive_is_rejected(self):
        library, backup_dir = self._setup()
        name = self._archive(
            backup_dir,
            "atl.backup.26-01-01.00-00-00.CN.zip",
            [("new.strm", "plugin://new")],
        )

        result = common._restore_lib(name, library, backup_dir)

        self.assertEqual(result, TAG_ERR_BADZIP)
        self.assertTrue(os.path.exists(os.path.join(library, "old.strm")))
        self.assertFalse(os.path.exists(os.path.join(library, "new.strm")))

    def test_duplicate_archive_members_are_rejected(self):
        library, backup_dir = self._setup()
        name = self._archive(
            backup_dir,
            "atl.backup.26-01-01.00-00-00.2.zip",
            [("same.strm", "plugin://one"), ("same.strm", "plugin://two")],
        )

        result = common._restore_lib(name, library, backup_dir)

        self.assertEqual(result, TAG_ERR_BADZIP)
        self.assertTrue(os.path.exists(os.path.join(library, "old.strm")))

    def test_matching_count_archive_restores(self):
        library, backup_dir = self._setup()
        name = self._archive(
            backup_dir,
            "atl.backup.26-01-01.00-00-00.2.zip",
            [("one.strm", "plugin://one"), ("two.strm", "plugin://two")],
        )

        result = common._restore_lib(name, library, backup_dir)

        self.assertEqual(result, TAG_ERR_OK)
        self.assertTrue(os.path.exists(os.path.join(library, "one.strm")))
        self.assertTrue(os.path.exists(os.path.join(library, "two.strm")))
