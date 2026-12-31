# tests/test_provider_findings_25_27.py
"""Regression coverage for provider overwrite, OAuth status, and retry policy."""
from __future__ import annotations

from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.dbxv2 as dbxv2
import resources.lib.services.dropboxapi as dropboxapi
import resources.lib.services.gdrive as gdrive
import resources.lib.services.gdriveapi as gdriveapi


class ProviderFindingCase(helpers.AddonTestCase):
    def test_drive_upload_updates_existing_file_id(self):
        obj = object.__new__(gdriveapi.GDriveConnect)
        obj._resolve_file = mock.Mock(return_value=('parent-id', 'same.strm'))
        obj._v2 = mock.Mock()
        obj._v2.find_by_name.return_value = [{'id': 'existing-id'}]
        obj._v2.update_content.return_value = {'id': 'existing-id'}

        result = obj._upload_path('token', 'LIB/same.strm', b'new')

        self.assertEqual(result['id'], 'existing-id')
        obj._v2.update_content.assert_called_once_with('token', 'existing-id', b'new')
        obj._v2.upload.assert_not_called()

    def test_drive_mkdir_reuses_resolved_folder(self):
        obj = object.__new__(gdriveapi.GDriveConnect)
        obj._resolve_dir = mock.Mock(return_value='folder-id')
        obj._v2 = mock.Mock()

        result = obj._mkdir_path('token', 'LIB/existing')

        self.assertEqual(result['id'], 'folder-id')
        obj._v2.mkdir.assert_not_called()

    def test_oauth_http_429_is_retryable(self):
        client = gdrive.GdClient('client', 'secret')
        body = b'{"error": "temporarily_unavailable"}'
        error = gdrive.urllib.error.HTTPError(
            gdrive.GD_TOKEN_URL, 429, 'rate', {'Retry-After': '9'}, None)
        with mock.patch.object(gdrive, 'urlopen', side_effect=error):
            with self.assertRaises(gdrive.GdError) as ctx:
                client.poll_token('device')

        self.assertTrue(ctx.exception.retryable)
        self.assertEqual(ctx.exception.retry_after, 9.0)

    def test_oauth_http_500_is_retryable(self):
        client = gdrive.GdClient('client', 'secret')
        error = gdrive.urllib.error.HTTPError(
            gdrive.GD_TOKEN_URL, 500, 'server', {}, None)
        with mock.patch.object(gdrive, 'urlopen', side_effect=error):
            with self.assertRaises(gdrive.GdError) as ctx:
                client.refresh('refresh')

        self.assertTrue(ctx.exception.retryable)

    def test_dropbox_permanent_error_is_not_retried(self):
        client = object.__new__(dropboxapi.DropboxConnect)
        client.limit_time = 0
        client.limit_count = 3
        client.raise_report = mock.Mock()
        calls = []

        def fail():
            calls.append(1)
            raise dbxv2.DbxError(404, 'path/not_found', 'missing')

        with mock.patch.object(dropboxapi, 'wait') as wait:
            with self.assertRaises(dbxv2.DbxError):
                client._retry_call(fail)

        self.assertEqual(len(calls), 1)
        wait.assert_not_called()

    def test_google_permanent_error_is_not_retried(self):
        client = mock.Mock()
        client.limit_time = 0
        client.limit_count = 3
        client.raise_report = mock.Mock()
        calls = []

        @gdriveapi.limit_decorator
        def fail(self):
            calls.append(1)
            raise gdrive.GdError(404, 'not_found', 'missing')

        with mock.patch.object(gdriveapi, 'wait') as wait:
            with self.assertRaises(gdrive.GdError):
                fail(client)

        self.assertEqual(len(calls), 1)
        wait.assert_not_called()
