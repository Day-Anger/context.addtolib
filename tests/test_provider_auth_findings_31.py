# tests/test_provider_auth_findings_31.py
"""Provider-keyed authorization regression tests."""

from __future__ import annotations

import json
import os

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib.kodi.addon import CAddon
import resources.lib.services.srv as srv
from resources.lib.constants import (
    SYNC_PROVIDER_DROPBOX, SYNC_PROVIDER_GOOGLE,
    TAG_PAR_DBXACCESSTOKEN_FILE, TAG_PAR_GDACCESSTOKEN_FILE,
)


class ProviderAuthCase(helpers.AddonTestCase):
    def _write_token(self, filename, payload):
        with open(os.path.join(self.profile, filename), 'w', encoding='utf-8') as stream:
            json.dump(payload, stream)

    def test_dropbox_token_authorizes_selected_dropbox_provider(self):
        self.set_setting('acsstkn', True)
        self.set_setting('syncprovider', SYNC_PROVIDER_DROPBOX)
        self.set_setting('DBXAPPKEY', 'byok-dropbox')
        self._write_token(TAG_PAR_DBXACCESSTOKEN_FILE, {
            'app_key': 'byok-dropbox',
            'refresh_token': 'dummy-refresh',
        })
        self.assertTrue(CAddon().PROVIDER_AUTHORIZED)
        self.assertTrue(srv.provider_authorized())

    def test_dropbox_token_does_not_authorize_selected_google_provider(self):
        self.set_setting('acsstkn', True)
        self.set_setting('syncprovider', SYNC_PROVIDER_GOOGLE)
        self.set_setting('DBXAPPKEY', 'byok-dropbox')
        self._write_token(TAG_PAR_DBXACCESSTOKEN_FILE, {
            'app_key': 'byok-dropbox',
            'refresh_token': 'dummy-refresh',
        })
        self.assertFalse(CAddon().PROVIDER_AUTHORIZED)
        self.assertFalse(srv.provider_authorized())

    def test_malformed_selected_token_fails_closed(self):
        self.set_setting('acsstkn', True)
        self.set_setting('syncprovider', SYNC_PROVIDER_GOOGLE)
        with open(os.path.join(self.profile, TAG_PAR_GDACCESSTOKEN_FILE),
                  'w', encoding='utf-8') as stream:
            stream.write('not-json')
        self.assertFalse(CAddon().PROVIDER_AUTHORIZED)
        self.assertFalse(srv.provider_authorized())

    def test_legacy_profile_without_token_keeps_flag_compatibility(self):
        self.set_setting('acsstkn', True)
        self.assertTrue(srv.provider_authorized())


if __name__ == '__main__':
    import unittest
    unittest.main()
