# tests/test_watch_episodes_paging.py
"""The watch sync reads the episodes in pages, not one show at a time.

The old `_gettvshows` asked `VideoLibrary.GetTVShows`, then one
`GetEpisodes` per show: 77 shows were 79 requests on every ten-minute run
(the owner box logged 550 GetEpisodes in two hours), and a weak box spent
10-12 s of the run on that path.  One paged listing is 2-3 requests for a
normal library, and the page bounds the memory of a 100k-episode one.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import json
import os
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.sync as sync_mod


def _make_sync():
    canned = '#'.join('m%d' % i for i in range(24))
    with mock.patch.object(sync_mod, 'tl', return_value=canned):
        return sync_mod.DbxSync()


def _episode(eid, show, name, **extra):
    record = {
        'episodeid': eid,
        'file': '/lib/TV Shows/%s/%s' % (show, name),
        'showtitle': show,
        'season': 1,
        'episode': eid,
        'playcount': 0,
        'resume': {'position': 0.0, 'total': 0.0},
    }
    record.update(extra)
    return record


class _Server:
    """A JSON-RPC endpoint that serves the episode listing by `limits`."""

    def __init__(self, episodes, limit_total=True):
        self.episodes = episodes
        self.limit_total = limit_total
        self.calls = []

    def __call__(self, command: str) -> str:
        self.calls.append(command)
        if 'VideoLibrary.GetEpisodes' not in command:
            return json.dumps({'result': {}})
        params = json.loads(command)['params']
        limits = params.get('limits') or {}
        start = int(limits.get('start') or 0)
        end = int(limits.get('end') or len(self.episodes))
        result = {'episodes': self.episodes[start:end]}
        if self.limit_total:
            result['limits'] = {'start': start, 'end': end,
                                'total': len(self.episodes)}
        return json.dumps({'result': result})


class PagingCase(helpers.AddonTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.obj = _make_sync()
        self.obj.addon_uid = 'uid'

    def _run(self, server, page=None):
        patcher = mock.patch.object(sync_mod.xbmc, 'executeJSONRPC',
                                    side_effect=server)
        with patcher:
            if page:
                with mock.patch.object(type(self.obj), '_EPISODES_PAGE', page):
                    return self.obj._gettvshows()
            return self.obj._gettvshows()

    def test_the_library_is_listed_without_a_call_per_show(self):
        server = _Server([
            _episode(1, 'a.show', 'a.show.s01e01.strm'),
            _episode(2, 'b.show', 'b.show.s01e01.strm'),
            _episode(3, 'c.show', 'c.show.s01e01.strm'),
        ])
        records = self._run(server)
        self.assertEqual(len(server.calls), 1)
        self.assertNotIn('GetTVShows', server.calls[0])
        self.assertEqual([r['id'] for r in records], [1, 2, 3])
        # the row keeps the library-relative form the watch document uses
        self.assertEqual(records[0]['file'],
                         'a.show' + os.sep + 'a.show.s01e01.strm')

    def test_pages_are_asked_until_the_total(self):
        episodes = [_episode(i, 'show', 'show.s01e%02d.strm' % i)
                    for i in range(1, 6)]
        server = _Server(episodes)
        records = self._run(server, page=2)
        self.assertEqual(len(server.calls), 3)
        self.assertEqual([r['id'] for r in records], [1, 2, 3, 4, 5])

    def test_a_missing_total_stops_on_a_short_page(self):
        episodes = [_episode(i, 'show', 'show.s01e%02d.strm' % i)
                    for i in range(1, 4)]
        server = _Server(episodes, limit_total=False)
        records = self._run(server, page=2)
        # a full page, then the short one - and no endless asking
        self.assertEqual(len(server.calls), 2)
        self.assertEqual(len(records), 3)

    def test_an_empty_library_asks_once(self):
        server = _Server([])
        self.assertEqual(self._run(server), [])
        self.assertEqual(len(server.calls), 1)

    def test_a_broken_response_ends_the_loop(self):
        def broken(command):
            return json.dumps({'error': {'code': -32601}})

        patcher = mock.patch.object(sync_mod.xbmc, 'executeJSONRPC',
                                    side_effect=broken)
        with patcher:
            self.assertEqual(self.obj._gettvshows(), [])

    def test_the_detail_fallback_fills_the_state(self):
        listing = {'episodeid': 7,
                   'file': '/lib/TV Shows/show/show.s01e07.strm',
                   'showtitle': 'show', 'season': 1, 'episode': 7}
        detail = {'playcount': 1, 'resume': {'position': 0.0, 'total': 0.0},
                  'lastplayed': '2026-11-20 20:00:00',
                  'dateadded': '2026-11-01 10:00:00'}

        def serve(command):
            if 'GetEpisodeDetails' in command:
                return json.dumps({'result': {'episodedetails': detail}})
            return json.dumps({'result': {'episodes': [listing],
                                          'limits': {'total': 1}}})

        patcher = mock.patch.object(sync_mod.xbmc, 'executeJSONRPC',
                                    side_effect=serve)
        with patcher:
            records = self.obj._gettvshows()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]['watched'], 1)

    def test_the_semantic_key_is_kept_for_provider_urls(self):
        server = _Server([
            _episode(1, 'show',
                     'plugin://plugin.video.x/?episode_id=1&season_id=1.strm'),
        ])
        records = self._run(server)
        self.assertEqual(len(records), 1)
        self.assertIn('sem', records[0])

    def test_the_page_size_reaches_the_request(self):
        server = _Server([_episode(1, 'show', 'show.s01e01.strm')])
        self._run(server, page=500)
        params = json.loads(server.calls[0])['params']
        self.assertEqual(params['limits'], {'start': 0, 'end': 500})
