# tests/test_sync_flag_follows_token.py
"""The flag the settings screen shows has to follow the token record.

the settings section of the sync
shows two items - the provider and the connect button - although that box
synchronizes. The section is gated on `acsstkn`, a boolean that is hidden in
the UI and written by the connect and the disconnect actions only. The box got
its token another way, so the flag stayed false: the sync runs there through
the gate of a library change (`USESYNC and is_authorize()` - the token), while
the settings screen and the timed sync of the service read the flag. A box in
that state works with settings it can neither see nor change, and its timed
sync never starts.

So the flag has to be derived from the record: the file is there, it is the
record of THIS app, and it holds a refresh token. What the provider thinks of
a stored token is only known by a request, so the flag says no more than the
record says - and it is written only when it differs.
Run with: python tests/run_all.py
"""

from __future__ import annotations

import json
import os
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmcaddon

import context_ex
from resources.lib.kodi.addon import CAddon
import resources.lib.services.srv as srv
from resources.lib.constants import (
    SYNC_PROVIDER_DROPBOX, SYNC_PROVIDER_GOOGLE,
    TAG_MNU_CANCEL, TAG_PAR_DBXACCESSTOKEN_FILE, TAG_PAR_GDACCESSTOKEN_FILE,
)


def _written_flag():
    return [value for key, value in xbmcaddon.set_setting_calls if key == 'acsstkn']


class SyncFlagCase(helpers.AddonTestCase):

    def _token(self, filename: str, payload: dict) -> None:
        with open(os.path.join(self.profile, filename), 'w', encoding='utf-8') as stream:
            json.dump(payload, stream)

    def test_a_valid_token_with_a_false_flag_authorizes_and_is_written_back(self):
        # The case of the second box: a valid record, a flag that was never
        # set on this box. The state is the record, and the screen has to show it.
        self.set_setting('acsstkn', False)
        self.set_setting('syncprovider', SYNC_PROVIDER_DROPBOX)
        self.set_setting('DBXAPPKEY', 'byok-dropbox')
        self._token(TAG_PAR_DBXACCESSTOKEN_FILE, {
            'app_key': 'byok-dropbox', 'refresh_token': 'dummy-refresh'})
        self.assertTrue(srv.provider_authorized())
        self.assertIn('true', _written_flag(), f'written: {_written_flag()}')

    def test_a_flag_that_already_matches_the_record_is_not_written(self):
        # The service evaluates this on every tick - an unconditional write
        # would rewrite the settings file on every one of them.
        self.set_setting('acsstkn', True)
        self.set_setting('syncprovider', SYNC_PROVIDER_DROPBOX)
        self.set_setting('DBXAPPKEY', 'byok-dropbox')
        self._token(TAG_PAR_DBXACCESSTOKEN_FILE, {
            'app_key': 'byok-dropbox', 'refresh_token': 'dummy-refresh'})
        self.assertTrue(srv.provider_authorized())
        self.assertEqual(_written_flag(), [], 'the settings were rewritten')

    def test_a_record_of_another_app_fails_the_flag_closed(self):
        self.set_setting('acsstkn', True)
        self.set_setting('syncprovider', SYNC_PROVIDER_DROPBOX)
        self.set_setting('DBXAPPKEY', 'byok-dropbox')
        self._token(TAG_PAR_DBXACCESSTOKEN_FILE, {
            'app_key': 'another-app', 'refresh_token': 'dummy-refresh'})
        self.assertFalse(srv.provider_authorized())
        self.assertIn('false', _written_flag(), f'written: {_written_flag()}')

    def test_a_malformed_token_fails_the_flag_closed(self):
        self.set_setting('acsstkn', True)
        self.set_setting('syncprovider', SYNC_PROVIDER_GOOGLE)
        with open(os.path.join(self.profile, TAG_PAR_GDACCESSTOKEN_FILE),
                  'w', encoding='utf-8') as stream:
            stream.write('not-json')
        self.assertFalse(srv.provider_authorized())
        self.assertIn('false', _written_flag(), f'written: {_written_flag()}')

    def test_a_token_of_the_other_provider_does_not_authorize_this_one(self):
        self.set_setting('acsstkn', True)
        self.set_setting('syncprovider', SYNC_PROVIDER_GOOGLE)
        self._token(TAG_PAR_DBXACCESSTOKEN_FILE, {
            'app_key': 'byok-dropbox', 'refresh_token': 'dummy-refresh'})
        self.assertFalse(srv.provider_authorized())
        self.assertIn('false', _written_flag(), f'written: {_written_flag()}')

    def test_no_record_anywhere_keeps_the_stored_flag(self):
        # Nothing to check - the flag is all a legacy profile has, so it is
        # neither invented nor overwritten.
        self.set_setting('acsstkn', False)
        self.assertFalse(srv.provider_authorized())
        self.assertEqual(_written_flag(), [], 'the flag of a legacy profile was written')
        self.set_setting('acsstkn', True)
        self.assertTrue(srv.provider_authorized())
        self.assertEqual(_written_flag(), [], 'the flag of a legacy profile was written')

    def test_the_settings_and_the_service_agree_after_the_step(self):
        # PROVIDER_AUTHORIZED keeps its contract (the flag AND the record):
        # once the flag follows the record, the two say the same thing.
        self.set_setting('acsstkn', False)
        self.set_setting('syncprovider', SYNC_PROVIDER_DROPBOX)
        self.set_setting('DBXAPPKEY', 'byok-dropbox')
        self._token(TAG_PAR_DBXACCESSTOKEN_FILE, {
            'app_key': 'byok-dropbox', 'refresh_token': 'dummy-refresh'})
        self.assertFalse(CAddon().PROVIDER_AUTHORIZED, 'before the step')
        srv.provider_authorized()
        self.assertTrue(CAddon().PROVIDER_AUTHORIZED, 'after the step')

    def test_a_sync_run_steps_the_flag_without_the_service(self):
        # A box with the service off syncs through the change gate, which reads
        # the token, so the flag would never be corrected there - the run
        # itself has to step it.
        obj = object.__new__(context_ex.PlgMain)
        obj.dbx = mock.Mock()
        obj.sync_alred = False
        obj.dbx.watch_sync.return_value = -1
        self.set_setting('acsstkn', False)
        self.set_setting('syncprovider', SYNC_PROVIDER_DROPBOX)
        self.set_setting('DBXAPPKEY', 'byok-dropbox')
        self._token(TAG_PAR_DBXACCESSTOKEN_FILE, {
            'app_key': 'byok-dropbox', 'refresh_token': 'dummy-refresh'})
        # the run itself is not under test here: only that it steps the flag
        with mock.patch.object(context_ex, 'errord', mock.Mock()):
            self.assertEqual(obj.act_watchsync(), TAG_MNU_CANCEL)
        self.assertIn('true', _written_flag(), f'written: {_written_flag()}')


if __name__ == '__main__':
    import unittest
    unittest.main()
