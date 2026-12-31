# tests/test_watch_announcements.py
"""A click is heard when it happens, not inferred from a diff.

Measured on Kodi 21 (owner box): the unmark of The Good Doctor
S06E01 arrived as

    VideoLibrary.OnUpdate {"item": {"id": 1275, "type": "episode"}, "playcount": 0}

so the moment of the change is exact - the row and the new count.  The service
records it in `LIB/watch.pending`; the sync stamps the record with that moment
and the shared document carries it to every box.

These tests hold the event handler, the pending file and the sync's use of the
announced moment.

Run with: python tests/run_all.py
"""
from __future__ import annotations

import json
import os
import time
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.srv as srv
import resources.lib.services.sync as sync_mod
import resources.lib.services.watch_events as watch_events

NOW = time.time()    # relative to now: the pending file drops week-old entries
FILE = 'show/ep.strm'
OWN = 100.0
BOX_A = 'box-a'


def _rec(watched, uid=None, added=None, ts=0.0, id=-1, is_movie=False):
    rec = {'id': id, 'file': FILE, 'watched': watched, 'position': 0.0,
           'total': 0.0, 'ts': ts, 'is_movie': is_movie}
    if uid is not None:
        rec['uid'] = uid
    if added is not None:
        rec['added'] = added
    return rec


def _make_sync():
    canned = '#'.join('m%d' % i for i in range(24))
    with mock.patch.object(sync_mod, 'tl', return_value=canned):
        obj = sync_mod.DbxSync()
    obj._progress_step = mock.Mock()
    obj._calc_progress_steps = mock.Mock()
    obj.addon_uid = BOX_A
    os.makedirs(obj.vdb_sync_loacal_dir, exist_ok=True)
    return obj


class AnnouncementCase(helpers.AddonTestCase):
    def setUp(self):
        super().setUp()
        os.makedirs(os.path.dirname(watch_events.pending_path()), exist_ok=True)
        self.details = {'result': {'episodedetails': {
            'file': '/storage/tv/shows/show/ep.strm',
            'dateadded': '2026-09-26 19:51:48',
        }}}

    def test_a_click_is_recorded_with_the_row_and_the_moment(self):
        with mock.patch.object(watch_events.xbmc, 'executeJSONRPC',
                               return_value=json.dumps(self.details)):
            self.assertTrue(watch_events.observe('episode', 1275, 0, ts=NOW - 10))
        entries = watch_events.load_pending()
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['file'], FILE)
        self.assertEqual(entries[0]['watched'], 0)
        self.assertEqual(entries[0]['ts'], NOW - 10)
        self.assertGreater(entries[0]['added'], 1e9,
                           'the row stamp comes from dateadded')

    def test_the_newest_observation_replaces_the_older_one(self):
        with mock.patch.object(watch_events.xbmc, 'executeJSONRPC',
                               return_value=json.dumps(self.details)):
            watch_events.observe('episode', 1275, 0, ts=NOW - 10)
            watch_events.observe('episode', 1275, 1, ts=NOW)
        entries = watch_events.load_pending()
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['watched'], 1)
        self.assertEqual(entries[0]['ts'], NOW)

    def test_a_consumed_observation_is_dropped(self):
        with mock.patch.object(watch_events.xbmc, 'executeJSONRPC',
                               return_value=json.dumps(self.details)):
            watch_events.observe('episode', 1275, 0, ts=NOW - 10)
            watch_events.observe('episode', 1276, 0, ts=NOW + 10)
        watch_events.prune(NOW + 5)
        entries = watch_events.load_pending()
        self.assertEqual([e['ts'] for e in entries], [NOW + 10],
                         'only the run that saw the older one drops it')

    def test_a_row_that_cannot_be_named_is_not_recorded(self):
        with mock.patch.object(watch_events.xbmc, 'executeJSONRPC',
                               return_value='{"result": {}}'):
            self.assertFalse(watch_events.observe('episode', 1, 0))
        self.assertEqual(watch_events.load_pending(), [])


class MonitorCase(helpers.AddonTestCase):
    def test_an_update_with_a_playcount_is_observed(self):
        # the real shape: Kodi passes the announcement payload as JSON TEXT
        # (measured on the owner box: onNotification got the string, and a
        # dict-only filter silently dropped every click)
        monitor = srv._WatchMonitor()
        payload = json.dumps({'item': {'id': 1275, 'type': 'episode'}, 'playcount': 0})
        with mock.patch.object(srv.watch_events, 'observe') as observe:
            monitor.onNotification('xbmc', 'VideoLibrary.OnUpdate', payload)
        observe.assert_called_once_with('episode', 1275, 0)

    def test_a_dict_payload_is_still_accepted(self):
        monitor = srv._WatchMonitor()
        with mock.patch.object(srv.watch_events, 'observe') as observe:
            monitor.onNotification(
                'xbmc', 'VideoLibrary.OnUpdate',
                {'item': {'id': 7, 'type': 'movie'}, 'playcount': 1})
        observe.assert_called_once_with('movie', 7, 1)

    def test_broken_json_is_ignored(self):
        monitor = srv._WatchMonitor()
        with mock.patch.object(srv.watch_events, 'observe') as observe:
            monitor.onNotification('xbmc', 'VideoLibrary.OnUpdate', '{not json')
        observe.assert_not_called()

    def test_an_update_without_a_playcount_is_not_a_change(self):
        # a scan announces "added", not a click
        monitor = srv._WatchMonitor()
        payload = json.dumps({'item': {'id': 1275, 'type': 'episode'}, 'added': True})
        with mock.patch.object(srv.watch_events, 'observe') as observe:
            monitor.onNotification('xbmc', 'VideoLibrary.OnUpdate', payload)
        observe.assert_not_called()

    def test_another_library_event_is_ignored(self):
        monitor = srv._WatchMonitor()
        with mock.patch.object(srv.watch_events, 'observe') as observe:
            monitor.onNotification('xbmc', 'VideoLibrary.OnCleanStarted', '{}')
        observe.assert_not_called()


class SyncUseCase(helpers.AddonTestCase):
    def test_the_sync_stamps_the_announced_moment(self):
        obj = _make_sync()
        os.makedirs(os.path.dirname(watch_events.pending_path()), exist_ok=True)
        with open(watch_events.pending_path(), 'w', encoding='utf-8') as stream:
            json.dump([{'file': FILE, 'watched': 0, 'added': OWN,
                        'ts': NOW - 10, 'is_movie': False}], stream)
        changes = obj._local_watch_changes([_rec(0, uid=BOX_A, added=OWN)], {FILE: OWN})
        self.assertEqual(changes, {FILE: NOW - 10})

    def test_an_observation_for_another_row_is_ignored(self):
        obj = _make_sync()
        os.makedirs(os.path.dirname(watch_events.pending_path()), exist_ok=True)
        with open(watch_events.pending_path(), 'w', encoding='utf-8') as stream:
            json.dump([{'file': FILE, 'watched': 0, 'added': OWN + 1,
                        'ts': NOW - 10, 'is_movie': False}], stream)
        obj._watch_base_cache = {}
        self.assertEqual(
            obj._local_watch_changes([_rec(0, uid=BOX_A, added=OWN)], {FILE: OWN}), {})

    def test_an_observation_the_library_moved_past_is_ignored(self):
        obj = _make_sync()
        os.makedirs(os.path.dirname(watch_events.pending_path()), exist_ok=True)
        with open(watch_events.pending_path(), 'w', encoding='utf-8') as stream:
            json.dump([{'file': FILE, 'watched': 0, 'added': OWN,
                        'ts': NOW - 10, 'is_movie': False}], stream)
        obj._watch_base_cache = {}
        self.assertEqual(
            obj._local_watch_changes([_rec(1, uid=BOX_A, added=OWN)], {FILE: OWN}), {},
            'the row is watched now: the old unmark is not a change anymore')

    def test_the_rule_stamps_the_announced_moment_not_now(self):
        obj = _make_sync()
        winner = obj._flag_rule({FILE: OWN}, True, {FILE: NOW - 10})(
            _rec(1, uid='box-b', added=OTHER if False else OWN + 1, ts=400.0),
            _rec(0, uid=BOX_A, added=OWN))
        self.assertEqual(winner['watched'], 0)
        self.assertEqual(winner['ts'], NOW - 10)
