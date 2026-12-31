# tests/test_backup_members.py
"""The archive carries what the library alone cannot bring back.

`pttable` names the play method of every provider prefix and lives at the
root of `libpath`, not in `LIB`: the walk of the library never saw it, so a
restored box had to learn the table again from sources it no longer has.

The settings and the watched-state document are not library data either.
They travel under `_atl/` in the same archive: the secrets stay out of the
document, and the watched-state document is applied by an explicit action,
never unpacked into the library.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import json
import os
import shutil
import zipfile
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib import common
from resources.lib.constants import (TAG_ERR_NORESTCFG, TAG_ERR_OK,
                                     TAG_PAR_ATL_DIR, TAG_PAR_PTYPETABLE_FILE,
                                     TAG_PAR_SETTINGS_FILE, TAG_PAR_WS_FILE)
from resources.lib.kodi.un import addon

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MEMBERS = TAG_PAR_ATL_DIR + '/'


class _Base(helpers.AddonTestCase):

    def setUp(self) -> None:
        super().setUp()
        # a real install ships settings.xml next to the code; the harness
        # points `addon.path` at an empty directory, so put the file there
        # instead of mocking the document away
        self.addon_dir = addon.path
        os.makedirs(os.path.join(self.addon_dir, 'resources'), exist_ok=True)
        shutil.copy(os.path.join(ROOT, 'resources', 'settings.xml'),
                    os.path.join(self.addon_dir, 'resources', 'settings.xml'))

        self.lib = os.path.join(self.profile, 'LIB')
        os.makedirs(self.lib, exist_ok=True)
        with open(os.path.join(self.lib, 'movie.strm'), 'w', encoding='utf-8',
                  newline='') as flow:
            flow.write('plugin://movie')

    def _pttable(self, text: str = 'plugin://probe\t1\n') -> str:
        path = os.path.join(self.profile, TAG_PAR_PTYPETABLE_FILE)
        with open(path, 'w', encoding='utf-8', newline='') as flow:
            flow.write(text)
        return path

    def _backup(self) -> str:
        self.assertEqual(common._backup('', '', auto=True), TAG_ERR_OK)
        names = [name for name in os.listdir(self.profile)
                 if name.startswith('atl.backup.') and name.endswith('.zip')]
        self.assertEqual(len(names), 1)
        return names[0]

    def _read(self, name: str, member: str) -> str:
        with zipfile.ZipFile(os.path.join(self.profile, name)) as archive:
            return archive.read(member).decode('utf-8')


class BackupMembersCase(_Base):

    def test_the_provider_table_travels_with_the_archive(self):
        self._pttable()
        name = self._backup()

        self.assertEqual(self._read(name, MEMBERS + TAG_PAR_PTYPETABLE_FILE),
                         'plugin://probe\t1\n')

    def test_the_watched_document_travels_with_the_archive(self):
        document = 'ATL-JSON\t1\tWATCHSYNC\t1\n{"movies":[],"episodes":[]}'
        with open(os.path.join(self.lib, TAG_PAR_WS_FILE), 'w',
                  encoding='utf-8', newline='') as flow:
            flow.write(document)
        name = self._backup()

        self.assertEqual(self._read(name, MEMBERS + TAG_PAR_WS_FILE), document)

    def test_the_settings_travel_without_secrets(self):
        self.set_setting('bkupnum', 7)
        self.set_setting('GDCLIENTSECRET', 'top-secret-value')
        name = self._backup()

        raw = self._read(name, MEMBERS + TAG_PAR_SETTINGS_FILE)
        document = json.loads(raw)
        self.assertEqual(document['bkupnum'], '7')
        self.assertNotIn('GDCLIENTSECRET', document)
        self.assertNotIn('top-secret-value', raw,
                         'a secret must not travel in the archive at all')

    def test_a_runscript_button_is_not_a_setting_value(self):
        # `type="action"` settings hold a RunScript command, not a user
        # value, and Kodi rejects a setSetting() on them
        name = self._backup()

        document = json.loads(self._read(name, MEMBERS + TAG_PAR_SETTINGS_FILE))
        self.assertNotIn('actbackup', document)
        self.assertNotIn('actrestlib', document)
        self.assertIn('bkuppath', document)

    def test_a_state_the_code_writes_is_not_restored(self):
        # `srvstatusv` / `acsstkn` describe this box right now: a restored
        # `true` would claim a service or a token this box does not have
        name = self._backup()

        document = json.loads(self._read(name, MEMBERS + TAG_PAR_SETTINGS_FILE))
        for key in ('srvstatus', 'srvstatusv', 'acsstkn'):
            self.assertNotIn(key, document)

    def test_an_empty_library_does_not_produce_a_backup(self):
        # the members of `_atl` must not make an empty library look valid
        os.remove(os.path.join(self.lib, 'movie.strm'))
        self.set_setting('fastbckp', False)
        self._pttable()

        with mock.patch.object(common, 'errord') as reported:
            common._backup('', '', auto=True)

        self.assertTrue(reported.called, 'an empty library is reported, not stored')
        self.assertEqual([name for name in os.listdir(self.profile)
                          if name.startswith('atl.backup.')], [])


class RestoreMembersCase(_Base):

    def test_restore_puts_the_provider_table_back(self):
        self._pttable()
        name = self._backup()
        os.remove(os.path.join(self.profile, TAG_PAR_PTYPETABLE_FILE))
        os.remove(os.path.join(self.lib, 'movie.strm'))

        self.assertEqual(common._restore_lib(name, '', ''), TAG_ERR_OK)

        with open(os.path.join(self.profile, TAG_PAR_PTYPETABLE_FILE),
                  encoding='utf-8') as flow:
            self.assertEqual(flow.read(), 'plugin://probe\t1\n')

    def test_restore_keeps_the_table_this_box_already_has(self):
        self._pttable('plugin://old\t1\n')
        name = self._backup()
        self._pttable('plugin://new\t1\n')

        self.assertEqual(common._restore_lib(name, '', ''), TAG_ERR_OK)

        with open(os.path.join(self.profile, TAG_PAR_PTYPETABLE_FILE),
                  encoding='utf-8') as flow:
            self.assertEqual(flow.read(), 'plugin://new\t1\n',
                             'the table of this box is newer than the archive')

    def test_restore_does_not_unpack_the_folder_into_the_library(self):
        self._pttable()
        name = self._backup()

        self.assertEqual(common._restore_lib(name, '', ''), TAG_ERR_OK)

        self.assertFalse(os.path.exists(
            os.path.join(self.lib, TAG_PAR_ATL_DIR)),
            'the folder of the add-on must never appear in the library')

    def test_an_archive_without_the_extra_members_still_restores(self):
        with zipfile.ZipFile(os.path.join(
                self.profile, 'atl.backup.26-01-01.00-00-00.2.zip'), 'w') as archive:
            archive.writestr('one.strm', 'plugin://one')
            archive.writestr('two.strm', 'plugin://two')

        self.assertEqual(
            common._restore_lib('atl.backup.26-01-01.00-00-00.2.zip', '', ''),
            TAG_ERR_OK)
        self.assertTrue(os.path.exists(os.path.join(self.lib, 'one.strm')))


class RestoreSettingsCase(_Base):

    def test_the_settings_are_written_back_on_request(self):
        self.set_setting('bkupnum', 7)
        self.set_setting('GDCLIENTSECRET', 'top-secret-value')
        name = self._backup()
        self.set_setting('bkupnum', 3)
        self.set_setting('GDCLIENTSECRET', 'another-secret')

        self.assertEqual(common.restore_settings(name), TAG_ERR_OK)

        self.assertEqual(addon.addon.getSetting('bkupnum'), '7')
        self.assertEqual(addon.addon.getSetting('GDCLIENTSECRET'), 'another-secret',
                         'a secret is never restored from an archive')

    def test_an_archive_without_settings_is_reported(self):
        with zipfile.ZipFile(os.path.join(
                self.profile, 'atl.backup.26-01-01.00-00-00.1.zip'), 'w') as archive:
            archive.writestr('one.strm', 'plugin://one')

        self.assertEqual(
            common.restore_settings('atl.backup.26-01-01.00-00-00.1.zip'),
            TAG_ERR_NORESTCFG)
