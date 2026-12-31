# tests/test_dropbox_refresh_findings_30.py
"""Regression test for concurrent Dropbox access-token refresh."""

from __future__ import annotations

import threading
import time
import unittest

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib.services.dropboxapi import DropboxConnect


class _RefreshTransport:
    def __init__(self):
        self.calls = 0
        self.started = threading.Event()
        self.release = threading.Event()

    def refresh(self, refresh_token):
        self.calls += 1
        self.started.set()
        self.release.wait(2)
        return {'access_token': 'access', 'expires_in': 3600}


class DropboxRefreshLockCase(unittest.TestCase):
    def test_concurrent_expiry_refreshes_once(self):
        transport = _RefreshTransport()
        client = object.__new__(DropboxConnect)
        client._v2 = transport
        client._refresh = 'refresh'
        client._access = ''
        client._access_expires_at = 0.0
        client._refresh_lock = threading.Lock()
        workers = [threading.Thread(target=client._refresh_access)
                   for _ in range(2)]
        for worker in workers:
            worker.start()
        self.assertTrue(transport.started.wait(1))
        time.sleep(0.01)
        transport.release.set()
        for worker in workers:
            worker.join(2)
            self.assertFalse(worker.is_alive())
        self.assertEqual(transport.calls, 1)


if __name__ == '__main__':
    unittest.main()
