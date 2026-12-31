# tests/test_persistence_residuals_batch.py
"""Regression coverage for persistence, rollback, and raw-state residuals."""

from __future__ import annotations

import os
import unittest
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmc
from resources.lib import common
from resources.lib.constants import (
    FRead,
    FWrite,
    TAG_ERR_LIBACT,
    TAG_PAR_TVSPACK_FILE,
    TAG_PAR_TVSRAWFILE,
)
import resources.lib.repositories.dos as DOS
from resources.lib.models.ctvsobj import TVS


class DosResultCase(helpers.AddonTestCase):
    def test_failed_rollback_keeps_original_and_staged_content(self):
        path = os.path.join(self.profile, 'state.txt')
        backup = path + '.bak'
        staged = path + '.tmp'
        with open(path, 'w', encoding='utf-8') as stream:
            stream.write('old')

        def rename(src, dst):
            if src == path:
                os.rename(src, dst)
                return True
            return False

        with mock.patch.object(DOS, 'rename', side_effect=rename):
            result = DOS.file('state.txt', self.profile, 'new', FWrite)

        self.assertEqual(result, -1)
        self.assertEqual(DOS.file('state.txt.bak', self.profile, f_type=FRead), 'old')
        self.assertEqual(DOS.file('state.txt.tmp', self.profile, f_type=FRead), 'new')
        self.assertTrue(any('.bak' in message and '.tmp' in message
                            for message, _level in xbmc.log_calls))

    def test_an_undeletable_stale_backup_is_moved_aside_not_lost(self):
        # The old rule refused here, and a box whose run was killed between
        # the two renames then never wrote that file again (live `laactt`).
        # The copy is now moved aside instead of destroyed: the rewrite goes
        # through and the stale content is still on disk under its own name.
        path = os.path.join(self.profile, 'state.txt')
        backup = path + '.bak'
        with open(path, 'w', encoding='utf-8') as stream:
            stream.write('old')
        with open(backup, 'w', encoding='utf-8') as stream:
            stream.write('stale')

        real_delf = DOS.delf

        def delete(path):
            return False if path == backup else real_delf(path)

        with mock.patch.object(DOS, 'delf', side_effect=delete):
            result = DOS.file('state.txt', self.profile, 'new', FWrite)

        self.assertNotEqual(result, -1, 'the file must stay writable')
        self.assertEqual(DOS.file('state.txt', self.profile, f_type=FRead), 'new')
        stale = [name for name in os.listdir(self.profile)
                 if name.startswith('state.txt.bak.stale-')]
        self.assertEqual(len(stale), 1, os.listdir(self.profile))
        with open(os.path.join(self.profile, stale[0]), encoding='utf-8') as stream:
            self.assertEqual(stream.read(), 'stale', 'the only copy is kept')

    def test_del_files_list_reports_refused_delete(self):
        with mock.patch.object(DOS, 'delf', return_value=False):
            self.assertFalse(DOS.del_files_list(['a', 'b']))

    def test_copyfls_move_reports_source_delete_failure(self):
        source = os.path.join(self.profile, 'src')
        target = os.path.join(self.profile, 'dst')
        os.makedirs(source)
        with open(os.path.join(source, 'a.strm'), 'w', encoding='utf-8') as stream:
            stream.write('x')
        with mock.patch.object(DOS, 'delf', return_value=False):
            result = DOS.copyfls(source, target, move=True)
        self.assertFalse(result)


class RawStateCase(helpers.AddonTestCase):
    def _tvs(self):
        path = os.path.join(self.profile, 'Show')
        os.makedirs(path, exist_ok=True)
        return TVS(TAG_PAR_TVSPACK_FILE, path)

    def test_torn_raw_file_is_visible_but_not_writable(self):
        tvs = self._tvs()
        raw_path = os.path.join(tvs.lib_path, TAG_PAR_TVSRAWFILE)
        valid = 'plugin://a' + tvs._sep_lst + 'ep1'
        malformed = 'plugin://b' + tvs._sep_lst
        with open(raw_path, 'w', encoding='utf-8') as stream:
            stream.write(valid + tvs._sep_eps + malformed)

        tvs.os_getraw()
        self.assertEqual(tvs._rawlist, [['plugin://a', 'ep1']])
        self.assertFalse(tvs._raw_readable)
        with open(raw_path, encoding='utf-8') as stream:
            before = stream.read()
        self.assertEqual(tvs.os_addraw('plugin://c', ['ep2']), -1)
        with open(raw_path, encoding='utf-8') as stream:
            self.assertEqual(stream.read(), before)

    def test_loaded_rows_cannot_overwrite_a_later_truncation(self):
        tvs = self._tvs()
        raw_path = os.path.join(tvs.lib_path, TAG_PAR_TVSRAWFILE)
        valid = 'plugin://a' + tvs._sep_lst + 'ep1'
        with open(raw_path, 'w', encoding='utf-8') as stream:
            stream.write(valid)
        tvs.os_getraw()
        with open(raw_path, 'w', encoding='utf-8') as stream:
            stream.write('torn' + tvs._sep_lst)
        self.assertEqual(tvs.os_addraw('plugin://b', ['ep2']), -1)

    def test_missing_raw_file_does_not_create_false_update_signal(self):
        tvs = self._tvs()
        tvs.os_getraw()
        self.assertFalse(tvs._raw_present)
        self.assertEqual(tvs.check_new_eps(), ([], [], [], []))

    def test_empty_raw_file_can_be_initialized(self):
        tvs = self._tvs()
        raw_path = os.path.join(tvs.lib_path, TAG_PAR_TVSRAWFILE)
        with open(raw_path, 'w', encoding='utf-8'):
            pass
        self.assertEqual(tvs.os_addraw('plugin://a', ['ep1']), 0)
        self.assertEqual(tvs.get_raw_eps_for_link('plugin://a'), ['ep1'])


class RenameRollbackCase(helpers.AddonTestCase):
    def _tvs(self):
        path = os.path.join(self.profile, 'Old')
        os.makedirs(path, exist_ok=True)
        tvs = TVS(TAG_PAR_TVSPACK_FILE, path)
        tvs.lib_name = 'Old'
        return tvs

    def test_rename_tvs_rolls_back_folder_when_export_fails(self):
        tvs = self._tvs()
        with mock.patch.object(common.CMP, 'create_name_once', return_value='New'):
            with mock.patch.object(tvs, 'os_create', return_value=-1):
                result = common.rename_tvs('ignored', tvs, '')
        self.assertEqual(result, TAG_ERR_LIBACT)
        self.assertTrue(os.path.isdir(tvs.lib_path))
        self.assertEqual(tvs.lib_name, 'Old')
        self.assertFalse(os.path.exists(os.path.join(self.profile, 'New')))

    def test_rename_tvs_converts_os_create_exception_to_library_error(self):
        tvs = self._tvs()
        with mock.patch.object(common.CMP, 'create_name_once', return_value='New'):
            with mock.patch.object(tvs, 'os_create', side_effect=RuntimeError('no write')):
                result = common.rename_tvs('ignored', tvs, '')
        self.assertEqual(result, TAG_ERR_LIBACT)
        self.assertTrue(os.path.isdir(tvs.lib_path))
        self.assertEqual(tvs.lib_name, 'Old')

    def test_restore_tvs_converts_exception_to_library_error(self):
        tvs = self._tvs()
        with mock.patch.object(tvs, 'os_create', side_effect=RuntimeError('no write')):
            self.assertEqual(common.restore_tvs(tvs, ''), TAG_ERR_LIBACT)


if __name__ == '__main__':
    unittest.main()
