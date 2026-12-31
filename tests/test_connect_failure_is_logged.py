# tests/test_connect_failure_is_logged.py
r"""A failed connect has to name its cause and its outcome in the log.

the user saw the toast
"Can't connect to sync", and the log held the provider exception but nothing
that said the run was aborted -

    11:51:49.008 [sync] 0% Подключение к синхронизации ...
    11:52:00.251 [dropboxapi] Connect err: [network error: <urlopen error
                 [Errno 11001] getaddrinfo failed>]
    11:52:00.297 Window Init (DialogNotification.xml)

and the next line of that thread was already the next run.  Scanning the log by
[sync] lines, the run looks like it vanished.

Two separate gaps:

- `Connect()` logged only the exception branch.  "No stored token" returned
  False silently, so the log could not tell apart a missing token (re-authorize)
  from a failed call (network) - those are two different fixes.
- `_connect()` logged nothing on failure; the caller shows a toast and returns
  -1, so the outcome of the run was never written.

Run with:  python tests/run_all.py
"""

from __future__ import annotations

import time
import unittest

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmc  # noqa: E402
from resources.lib.constants import TAG_PAR_SCRIPT_ID  # noqa: E402
from resources.lib.services import dropboxapi, gdriveapi  # noqa: E402
from resources.lib.services import sync as sync_mod  # noqa: E402


def _warnings():
    return [msg for msg, level in xbmc.log_calls if level == xbmc.LOGWARNING]


class _FakeV2:
    """Provider client that answers, or throws the wire error the test wants."""

    def __init__(self, error=None):
        self._error = error

    def account_info(self, token):
        if self._error:
            raise self._error
        return {'account_id': 'a'}

    def about(self, token):
        if self._error:
            raise self._error
        return {'id': 'root'}


class _FakeDbx:
    def __init__(self, connected, raises=None):
        self._connected = connected
        self._raises = raises

    def Connect(self):
        if self._raises:
            raise self._raises
        return self._connected


def _dbx(error=None, token=None):
    """Transport with no token file, or with a grant already loaded.

    The access token is pre-set so `_auth_token()` answers without asking the
    provider to refresh: the test is about Connect(), not about the refresh path.
    """
    obj = dropboxapi.DropboxConnect(0, 2, lambda: None)
    obj._v2 = _FakeV2(error)
    obj._refresh = token or ''
    if token:
        obj._access = 'access-1'
        obj._access_expires_at = time.time() + 3600
    return obj


def _gd(error=None, token=None):
    """Google transport, same shape as `_dbx`."""
    obj = gdriveapi.GDriveConnect(0, 2, lambda: None)
    obj._v2 = _FakeV2(error)
    obj._refresh = token or ''
    if token:
        obj._access = 'access-1'
        obj._access_expires_at = time.time() + 3600
    return obj


def _sync(dbx):
    obj = sync_mod.DbxSync.__new__(sync_mod.DbxSync)
    obj.progress = None          # _progress_step returns early, no dialog
    obj.prog_msgs = ['m%d' % i for i in range(24)]
    obj.dbx = dbx
    return obj


class ConnectCauseCase(helpers.AddonTestCase):
    def test_a_missing_token_names_itself_in_the_log(self):
        # No token file: load_refresh_token answers Empty, Connect returns False.
        obj = _dbx()
        self.assertFalse(obj.Connect())
        self.assertEqual(len(_warnings()), 1, f'log: {xbmc.log_calls}')
        self.assertIn('no stored token', _warnings()[0])

    def test_a_failed_call_names_the_exception(self):
        obj = _dbx(error=OSError('network error: getaddrinfo failed'), token='refresh-1')
        self.assertFalse(obj.Connect())
        self.assertEqual(len(_warnings()), 1, f'log: {xbmc.log_calls}')
        self.assertIn('getaddrinfo failed', _warnings()[0])

    def test_the_google_transport_holds_the_same_contract(self):
        obj = _gd()
        self.assertFalse(obj.Connect())
        self.assertEqual(len(_warnings()), 1, f'log: {xbmc.log_calls}')
        self.assertIn('no stored token', _warnings()[0])

    def test_a_successful_connect_leaves_no_warning(self):
        obj = _dbx(token='refresh-1')
        self.assertTrue(obj.Connect())
        self.assertEqual(_warnings(), [], f'log: {xbmc.log_calls}')


class ConnectOutcomeCase(helpers.AddonTestCase):
    def test_the_run_that_died_at_connect_says_it_was_aborted(self):
        obj = _sync(_FakeDbx(connected=False))
        self.assertFalse(obj._connect())
        self.assertEqual(len(_warnings()), 1, f'log: {xbmc.log_calls}')
        self.assertIn('run aborted', _warnings()[0])

    def test_the_abort_line_is_not_written_when_the_connect_succeeds(self):
        obj = _sync(_FakeDbx(connected=True))
        self.assertTrue(obj._connect())
        self.assertEqual(_warnings(), [], f'log: {xbmc.log_calls}')

    def test_the_cause_and_the_outcome_are_two_distinct_lines(self):
        # The exception names the cause, the abort line names the outcome; a
        # reader has to be able to tell them apart.
        obj = _dbx(error=OSError('getaddrinfo failed'), token='refresh-1')
        self.assertFalse(obj.Connect())
        obj = _sync(_FakeDbx(connected=False))
        self.assertFalse(obj._connect())
        self.assertEqual(len(_warnings()), 2, f'log: {xbmc.log_calls}')
        self.assertIn('getaddrinfo failed', _warnings()[0])
        self.assertIn('run aborted', _warnings()[1])

    def test_both_lines_carry_the_script_prefix(self):
        obj = _sync(_FakeDbx(connected=False))
        self.assertFalse(obj._connect())
        self.assertTrue(all(msg.startswith(f'[{TAG_PAR_SCRIPT_ID}]') for msg in _warnings()),
                        f'log: {xbmc.log_calls}')


if __name__ == '__main__':
    unittest.main()
