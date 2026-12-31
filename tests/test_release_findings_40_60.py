# tests/test_release_findings_40_60.py
"""Regression tests for release, packaging, logging, and conflict findings.

These tests intentionally exercise repository/build boundaries without
third-party YAML or XML tooling.  Run with: python tests/run_all.py
"""

from __future__ import annotations

import json
import os
import re
import unittest
from pathlib import Path
from unittest import mock
import xml.etree.ElementTree as ET

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import deb
import xbmcgui
from resources.lib import common
import resources.lib.services.sync as sync_mod


ROOT = Path(helpers.REPO_ROOT)


class ConflictHeadingCase(helpers.AddonTestCase):
    def test_same_basename_in_different_directories_is_distinguishable(self):
        def fake_tl(tag):
            if tag == sync_mod.TAG_DLG_DBXPRGSMSGS:
                return '#'.join('m%d' % index for index in range(24))
            if tag == sync_mod.TAG_DLG_MERGEC_HEAD:
                return 'Conflict: %s'
            return 'choice'

        with mock.patch.object(sync_mod, 'tl', side_effect=fake_tl):
            obj = sync_mod.DbxSync()
            root = obj.vdb_sync_dbx_dir
            keys = [
                obj._canon_dbx_rel(root + '/A/ep.strm'),
                obj._canon_dbx_rel(root + '/B/ep.strm'),
            ]
            xbmcgui._dialog_returns['select'] = 0
            result = obj._resolve_conflicts(keys)

        self.assertEqual(result, {key: 'mine' for key in keys})
        headings = [call[1] for call in xbmcgui.dialog_calls
                    if call[0] == 'Dialog.select']
        self.assertEqual(headings, ['Conflict: a/ep.strm', 'Conflict: b/ep.strm'])


class SkinAssetCase(unittest.TestCase):
    def test_all_auth_texture_references_exist(self):
        skins = ('Default', 'Simple Black', 'White Snow')
        dialogs = ('Dropbox.xml', 'GDrive.xml')
        missing = []
        for skin in skins:
            for dialog in dialogs:
                dialog_path = ROOT / 'resources' / 'skins' / skin / '720p' / dialog
                text = dialog_path.read_text(encoding='utf-8')
                for texture in re.findall(r'<texture>([^<]+)</texture>', text):
                    if not (dialog_path.parent.parent / 'media' / texture).is_file():
                        missing.append('%s/%s: %s' % (skin, dialog, texture))
        self.assertEqual(missing, [])


class RepositoryManifestCase(unittest.TestCase):
    def test_the_repository_lives_in_its_own_project(self):
        # the Kodi repository is a separate project (repository.dayanger):
        # the add-on project carries no repo artifacts and no repo workflow
        self.assertFalse((ROOT / 'repo').exists(),
                         'repository artifacts belong to the repository project')
        self.assertFalse((ROOT / '.github' / 'workflows' / 'repo.yml').exists(),
                         'the repository workflow belongs to the repository project')


class BuilderManifestCase(unittest.TestCase):
    def test_both_builders_share_exclusion_manifest(self):
        manifest_path = ROOT / 'build_exclusions.json'
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        self.assertIn('build_exclusions.json', manifest['files'])
        for name in ('linktable', 'tvs.pack', 'tvs.eraw'):
            self.assertIn(name, manifest['files'])
            self.assertNotIn(name, manifest['dirs'])
        # The two-way merge state files (merge.base, sync.format) are gone: the
        # live names are the format-4 marker and the portable index.
        for state in ('dropbox_access_token', 'gdrive_access_token', 'synclock',
                      'vdbsync', 'libimg', 'format4', 'index4.base',
                      'lock_started', 'li_dump', '_errors_'):
            self.assertIn(state, manifest['files'])
        for builder in ('build_zip.py', 'build_zip.ps1'):
            text = (ROOT / builder).read_text(encoding='utf-8')
            self.assertIn('build_exclusions.json', text)
        self.assertIn('-ccontains', (ROOT / 'build_zip.ps1').read_text(
            encoding='utf-8'))


class BackupDateCase(unittest.TestCase):
    def test_impossible_calendar_dates_are_rejected(self):
        for date_part in ('26-02-31', '26-04-31', '31-02-29'):
            name = 'atl.backup.%s.12-30-00.CN.zip' % date_part
            self.assertEqual(
                common.parse_backupname(name),
                ('2000', '00', '00', '12', '30', '00', 'CN'),
            )

    def test_valid_leap_day_remains_valid(self):
        self.assertEqual(
            common.parse_backupname('atl.backup.29-02-24.12-30-00.CN.zip'),
            ('2024', '02', '29', '12', '30', '00', 'CN'),
        )


class ErrorLogRotationCase(helpers.AddonTestCase):
    def test_failed_replacement_preserves_previous_log(self):
        logfile = os.path.join(self.profile, '_errors_')
        previous = b'previous diagnostic' + (b'x' * deb._MAX_LOG_SIZE)
        with open(logfile, 'wb') as stream:
            stream.write(previous)
        real_open = open

        def fail_new_file(path, mode='r', *args, **kwargs):
            if str(path).endswith('.new') and 'w' in mode:
                raise OSError('simulated replacement open failure')
            return real_open(path, mode, *args, **kwargs)

        try:
            raise ValueError('new diagnostic')
        except ValueError:
            with mock.patch('builtins.open', side_effect=fail_new_file):
                deb.addraise(logfile)

        with open(logfile, 'rb') as stream:
            self.assertEqual(stream.read(), previous)


class RawSourceCase(unittest.TestCase):
    def test_resources_initializer_has_no_bom_and_final_lf(self):
        data = (ROOT / 'resources' / '__init__.py').read_bytes()
        self.assertFalse(data.startswith(b'\xef\xbb\xbf'))
        self.assertTrue(data.endswith(b'\n'))


if __name__ == '__main__':
    unittest.main()
