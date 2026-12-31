# tests/test_context_ex_logging.py
"""context_ex must never NameError on its diagnostic paths.

the work box crashed with
  NameError: name 'xbmc' is not defined
  File context_ex.py, line 2234, in act_sync -> xbmc.log(...)
context_ex.py had no `import xbmc` anywhere, so the remote-lock warning added
to make -2 visible raised instead of logging - and the pre-existing
`xbmc.log` in release_lock_if_owned was a live landmine on the same cause.
"""
from __future__ import annotations

import os
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import context_ex
import xbmc


class _DbxStub:
    def __init__(self, sync_mode):
        self.sync_mode = sync_mode
        self.progress_show_always = False
        self.last_removed = []
        self.last_added = []

    def sync(self, upload=False, download=False, confirmed=False):
        return self.sync_mode


class ContextExLoggingCase(helpers.AddonTestCase):
    def _plg(self, sync_mode):
        obj = object.__new__(context_ex.PlgMain)
        obj.dbx = _DbxStub(sync_mode)
        obj.use_changer = False
        obj.background = True
        obj.lock_owner_token = ''
        return obj

    def test_xbmc_is_imported_at_module_level(self):
        # the guard itself: context_ex logs from several places
        self.assertTrue(hasattr(context_ex, 'xbmc'))
        self.assertTrue(hasattr(context_ex.xbmc, 'log'))

    def test_remote_lock_background_run_logs_instead_of_raising(self):
        obj = self._plg(-2)
        with mock.patch.object(context_ex, 'errord') as errord:
            obj.act_sync(allreports=False)
        errord.assert_not_called()      # background: no dialog
        self.assertTrue(context_ex.xbmc.__dict__.get('log') is not None)

    def test_remote_lock_foreground_still_reports_through_the_dialog(self):
        obj = self._plg(-2)
        with mock.patch.object(context_ex, 'errord') as errord:
            obj.act_sync(allreports=True)
        errord.assert_called_once_with(context_ex.TAG_ERR_DBXISLOCK,
                                       context_ex.Empty)

    def test_no_sync_foreground_reports_ok(self):
        obj = self._plg(0)
        with mock.patch.object(context_ex, 'errord') as errord:
            obj.act_sync(allreports=True)
        errord.assert_called_once_with(context_ex.TAG_ERR_OK,
                                       context_ex.TAG_ERR_OK_DBXSMAC)

    def test_release_lock_sidecar_cleanup_failure_does_not_raise(self):
        lock = os.path.join(self.profile, 'lock_started')
        owner = os.path.join(self.profile, 'lock_started.owner')
        for path in (lock, owner):
            with open(path, 'w', encoding='utf-8') as stream:
                stream.write('token')
        # the lock file goes away but the owner sidecar refuses to
        with mock.patch.object(context_ex.DOS, 'delf', return_value=False):
            with mock.patch.object(context_ex.DOS, 'exists', return_value=True):
                result = context_ex.PlgMain.release_lock_if_owned(lock, owner,
                                                                  'token')
        self.assertFalse(result)
        self.assertTrue(xbmc is context_ex.xbmc)
