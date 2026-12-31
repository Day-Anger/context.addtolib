# tests/test_sync_waits_for_the_scan.py
"""A status sync must not run while Kodi is scanning the video library.

the scan
was adding ~5 episodes a minute, the service started its watch sync at 12:59,
and from that moment the scan and the sync shared one SQLite file and one SD
card - the scan dropped to ~2.5 episodes a minute and the sync itself crawled
through the apply phase.  Turning the scraper's episode stills off changed
nothing (2.5/min), which is what proved the artwork was not the limiter.

The wait is not a refusal: `timer` stays untouched, so the action is due again
on the next tick and starts the moment the scan ends.  The request a sync was
answering is kept by the sync itself until a run finishes (`syncdone`).

Run with: python tests/run_all.py
"""
from __future__ import annotations

from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.srv as srv


class SyncWaitsForScanCase(helpers.AddonTestCase):
    def _act(self, act_id=10213):
        act = srv.CAction(act_id, False, lambda: False, lambda: 10, 'sync')
        act.timer = 0.0
        return act

    def _run(self, act, scanning):
        plg = mock.Mock(last_run=True)
        with mock.patch.object(srv, '_library_is_scanning', return_value=scanning), \
                mock.patch.object(srv, 'log') as log, \
                mock.patch.object(srv.context, 'PlgMain', plg):
            act()
        return plg, log

    def test_a_due_sync_waits_while_the_library_is_scanned(self):
        act = self._act()
        plg, log = self._run(act, True)
        plg.assert_not_called()
        self.assertEqual(act.timer, 0.0, 'a wait must not spend the action cadence')
        self.assertEqual(log.call_count, 1)
        self.assertIn('waits for the video library scan', log.call_args[0][0])

    def test_the_watch_sync_waits_too(self):
        act = self._act(10214)
        plg, _log = self._run(act, True)
        plg.assert_not_called()

    def test_a_backup_is_not_held_by_a_scan(self):
        # art and the library are not involved; the backup only reads the tree
        act = self._act(10209)
        plg, _log = self._run(act, True)
        plg.assert_called_once_with(10209)

    def test_the_sync_starts_as_soon_as_the_scan_ends(self):
        act = self._act()
        plg, _log = self._run(act, True)
        plg.assert_not_called()
        plg, _log = self._run(act, False)
        plg.assert_called_once_with(10213)

    def test_the_wait_is_logged_once_per_scan(self):
        act = self._act()
        with mock.patch.object(srv, '_library_is_scanning', return_value=True), \
                mock.patch.object(srv, 'log') as log, \
                mock.patch.object(srv.context, 'PlgMain', mock.Mock(last_run=True)):
            for _ in range(5):
                act.timer = 0.0
                act()
        self.assertEqual(log.call_count, 1, 'a tick every 10 s must not spam the log')

    def test_a_broken_condition_does_not_stop_the_sync(self):
        # the guard must fail open: an API that cannot answer is not a scan
        act = self._act()
        plg = mock.Mock(last_run=True)
        with mock.patch.object(srv.xbmc, 'getCondVisibility',
                               side_effect=RuntimeError('boom')), \
                mock.patch.object(srv, 'log'), \
                mock.patch.object(srv.context, 'PlgMain', plg):
            act()
        plg.assert_called_once_with(10213)
