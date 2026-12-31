# tests/test_empty_scan_names_the_real_cause.py
"""An empty scan must say WHICH kind of empty it was.

Box 3 logged "the library scan answered nothing while the document holds 2
records" every run for 10 days. Its movie library is genuinely empty
(MyVideos131.db on that box: 73 shows, 1588 episodes, 0 movies), so the run
did nothing wrong - the message read as a fault anyway, because a command Kodi
cannot parse and a library with no rows look identical to the caller.

The two are not identical in the answer: an error response carries `error`, an
empty library carries an empty `result`. So the warning names the cause instead
of asserting a failure.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import json
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmc
import resources.lib.services.sync as sync_mod

RECS = [{'file': 'the.rookie/ep.strm', 'watched': 1,
         'position': 0.0, 'total': 100.0, 'ts': 0.0}]


class EmptyScanCauseCase(helpers.AddonTestCase):
    def _obj(self):
        canned = '#'.join('m%d' % i for i in range(24))
        with mock.patch.object(sync_mod, 'tl', return_value=canned):
            return sync_mod.DbxSync()

    def test_a_rejected_command_is_reported_as_a_rejected_command(self):
        obj = self._obj()
        xbmc._jsonrpc_responses['VideoLibrary.GetTVShows'] = json.dumps({
            'jsonrpc': '2.0',
            'error': {'code': -32601, 'message': 'Failed to parse'},
            'id': 1,
        })
        with mock.patch.object(xbmc, 'log') as log:
            obj._warn_empty_scan('episodes', [], RECS)
        warned = [c for c in log.call_args_list
                  if len(c.args) > 1 and c.args[1] == xbmc.LOGWARNING]
        self.assertTrue(warned, 'the rejected command was not reported')
        self.assertIn('rejected', warned[0].args[0])

    def test_an_empty_library_is_not_reported_as_a_failure(self):
        obj = self._obj()
        # The episode side is scanned through GetTVShows (the show listing), so
        # this is the command the warning re-reads.
        xbmc._jsonrpc_responses['VideoLibrary.GetTVShows'] = json.dumps({
            'jsonrpc': '2.0', 'result': {'tvshows': []}, 'id': 1,
        })
        with mock.patch.object(xbmc, 'log') as log:
            obj._warn_empty_scan('episodes', [], RECS)
        warned = [c for c in log.call_args_list
                  if len(c.args) > 1 and c.args[1] == xbmc.LOGWARNING]
        self.assertFalse(warned,
                         'a library with no rows was reported as a fault')
        lines = [c.args[0] for c in log.call_args_list]
        self.assertTrue(any('no rows' in line for line in lines),
                        'the real cause (no rows here) was not named')

    def test_an_unparseable_answer_is_still_a_warning(self):
        obj = self._obj()
        with mock.patch.object(xbmc, 'executeJSONRPC', return_value='not json'):
            with mock.patch.object(xbmc, 'log') as log:
                obj._warn_empty_scan('movies', [], RECS)
        warned = [c for c in log.call_args_list
                  if len(c.args) > 1 and c.args[1] == xbmc.LOGWARNING]
        self.assertTrue(warned, 'an unparseable answer was not reported')
