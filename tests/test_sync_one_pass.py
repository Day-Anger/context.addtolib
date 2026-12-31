# tests/test_sync_one_pass.py
"""The library sync and the status sync are one pass.

Both take the run guard and the cloud transport.  Run as two actions, the
second loses the guard to the first and comes back 20-40 s later with
nothing to do but two metadata calls.  The library sync now runs the status
sync in the same run when the timed status sync is enabled, and the service
does not start a status action of its own in that case.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import os
from unittest import mock
from xml.etree import ElementTree

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import context_ex
import resources.lib.services.srv as srv


class OnePassCase(helpers.AddonTestCase):

    def _sync(self, mode: int):
        obj = object.__new__(context_ex.PlgMain)
        obj.use_changer = False
        obj.dbx = mock.Mock()
        obj.dbx.sync.return_value = mode
        obj.dbx.last_removed = []
        obj.dbx.is_authorize.return_value = True
        obj.act_watchsync = mock.Mock()
        return obj

    def test_a_sync_run_also_syncs_the_statuses(self):
        self.set_setting('autows', True)
        obj = self._sync(0)

        with mock.patch.object(context_ex, 'library_writes', return_value=[]), \
                mock.patch.object(context_ex, 'clean_orphan_strm_tree'):
            obj.act_sync()

        obj.act_watchsync.assert_called_once_with(
            upload=False, download=False, hide=True)

    def test_a_run_without_a_connection_does_not_sync_the_statuses(self):
        self.set_setting('autows', True)
        obj = self._sync(-1)

        with mock.patch.object(context_ex, 'library_writes', return_value=[]), \
                mock.patch.object(context_ex, 'errord'):
            obj.act_sync()

        obj.act_watchsync.assert_not_called()

    def test_a_run_that_lost_the_cloud_lock_does_not_sync_the_statuses(self):
        self.set_setting('autows', True)
        obj = self._sync(-2)

        with mock.patch.object(context_ex, 'library_writes', return_value=[]):
            obj.act_sync()

        obj.act_watchsync.assert_not_called()

    def test_the_timed_status_sync_off_means_no_status_pass(self):
        self.set_setting('autows', False)
        obj = self._sync(0)

        with mock.patch.object(context_ex, 'library_writes', return_value=[]), \
                mock.patch.object(context_ex, 'clean_orphan_strm_tree'):
            obj.act_sync()

        obj.act_watchsync.assert_not_called()


class SettingsCase(helpers.AddonTestCase):
    """One switch, not three: the statuses have no schedule of their own."""

    def _settings(self) -> set:
        path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            'resources', 'settings.xml')
        root = ElementTree.parse(path).getroot()
        return {element.get('id') for element in root.iter('setting')}

    def test_the_status_sync_is_one_switch(self):
        settings = self._settings()

        self.assertIn('autows', settings)
        for retired in ('autowstime', 'strtupws'):
            self.assertNotIn(retired, settings,
                             'the statuses follow the library sync schedule')
