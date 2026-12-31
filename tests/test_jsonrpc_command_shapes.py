# tests/test_jsonrpc_command_shapes.py
"""The JSON-RPC commands must parse, and the item id must be inside params.

the episodes command of the watch path closed
"params" before "tvshowid", so Kodi answered
  JSONRPC: Failed to parse '{"jsonrpc": "2.0", "method": "VideoLibrary.GetEpisodes", ...}'
the scan returned nothing, every comparison found nothing, and the watched sync
reported "statuses are actual" while the library kept its old flags - the box
looked self-consistent and was not repaired.  A malformed command cannot be
seen from the code: it is indistinguishable from an empty library, so the shape
of each command is checked here.
Run with: python tests/run_all.py
"""

from __future__ import annotations

import json
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.sync as sync_mod

COMMANDS = ('cmd_mov', 'cmd_tvs_tvs', 'cmd_tvs_eps_page', 'cmd_mov_w', 'cmd_tvs_w',
            'cmd_set_mov', 'cmd_set_tvs', 'cmd_set_movw', 'cmd_set_tvsw')

ID_KEYS = (('cmd_mov_w', 'movieid'),
           ('cmd_tvs_w', 'episodeid'), ('cmd_set_mov', 'movieid'),
           ('cmd_set_tvs', 'episodeid'), ('cmd_set_movw', 'movieid'),
           ('cmd_set_tvsw', 'episodeid'))


def _shape(command: str) -> dict:
    """The command as JSON with its placeholders filled in."""
    return json.loads(command.replace('%s', '1').replace('%d', '1'))


class CommandShapeCase(helpers.AddonTestCase):
    def _obj(self):
        canned = '#'.join('m%d' % i for i in range(24))
        with mock.patch.object(sync_mod, 'tl', return_value=canned):
            return sync_mod.DbxSync()

    def test_every_command_parses_as_json(self):
        obj = self._obj()
        for name in COMMANDS:
            payload = _shape(getattr(obj, name))
            self.assertEqual(payload.get('jsonrpc'), '2.0', name)
            self.assertTrue(str(payload.get('method', '')).startswith('VideoLibrary.'),
                            name)

    def test_the_item_id_is_inside_params(self):
        # Kodi reads params only: an id outside it is not an error in the code,
        # it is "Failed to parse" in the log and an empty scan in the run.
        obj = self._obj()
        for name, key in ID_KEYS:
            payload = _shape(getattr(obj, name))
            self.assertIn(key, payload.get('params', {}),
                          f'{name}: {key} is outside params')

    def test_the_episode_listing_pages_inside_params(self):
        # The watch path lists the whole library in pages instead of a call per
        # show: the page lives in `limits`, inside `params`, formatted with two
        # numbers.
        payload = _shape(self._obj().cmd_tvs_eps_page)
        self.assertEqual(payload['method'], 'VideoLibrary.GetEpisodes')
        self.assertEqual(payload['params']['limits'], {'start': 1, 'end': 1})
        self.assertNotIn('tvshowid', payload['params'])

    def test_the_scan_commands_ask_for_the_fields_the_compare_needs(self):
        # The watch path compares (playcount, resume), so the listing must
        # carry them - without "file" there is no key, without the state
        # fields there is nothing to compare and the fallback detail call runs
        # for every item, which is the cost this path was built to avoid.
        # lastplayed and dateadded are what tells a row this box really played
        # from a row Kodi stamped at add time, so the scan cannot be built
        # without them either.
        obj = self._obj()
        for name in ('cmd_mov', 'cmd_tvs_eps_page'):
            properties = _shape(getattr(obj, name))['params']['properties']
            for field in ('file', 'playcount', 'resume', 'lastplayed', 'dateadded'):
                self.assertIn(field, properties, f'{name}: {field} not requested')

    def test_no_command_carries_a_field_the_watch_path_cannot_use(self):
        # cast/art/plot/writer multiply the response of one show for nothing:
        # the watch path reads only the state.
        obj = self._obj()
        for name in ('cmd_mov', 'cmd_tvs_eps_page'):
            properties = _shape(getattr(obj, name))['params']['properties']
            for field in ('cast', 'art', 'plot', 'writer', 'director', 'thumbnail'):
                self.assertNotIn(field, properties, f'{name}: {field} is dead weight here')


class EmptyScanIsNotNothingToDoCase(helpers.AddonTestCase):
    """The failure above must be visible somewhere the user can find it.

    The run that reported "statuses are actual" had 1817 records in the document
    and 265 watched flags in the library, so it did repair nothing - but an
    unparseable command and a genuinely empty library look the same to the
    caller, and the message the user got was the innocent one.
    """

    def _obj(self):
        canned = '#'.join('m%d' % i for i in range(24))
        with mock.patch.object(sync_mod, 'tl', return_value=canned):
            return sync_mod.DbxSync()

    def test_an_empty_scan_with_records_is_named(self):
        obj = self._obj()
        recs = [{'file': 'the.rookie/ep.strm', 'watched': 1,
                 'position': 0.0, 'total': 100.0, 'ts': 0.0}]
        import xbmc
        with mock.patch.object(xbmc, 'log') as log:
            obj._warn_empty_scan('episodes', [], recs)
        warned = [c for c in log.call_args_list if len(c.args) > 1 and c.args[1] == xbmc.LOGWARNING]
        self.assertTrue(warned, 'the empty scan was not reported')
        self.assertIn('episodes', warned[0].args[0])
        self.assertIn('1', warned[0].args[0])

    def test_a_genuinely_empty_document_is_not_reported_as_a_failure(self):
        obj = self._obj()
        import xbmc
        with mock.patch.object(xbmc, 'log') as log:
            obj._warn_empty_scan('episodes', [], [])
            obj._warn_empty_scan('movies', [{'id': 1, 'file': 'a.strm'}], [{'file': 'a.strm'}])
        self.assertFalse([c for c in log.call_args_list
                          if len(c.args) > 1 and c.args[1] == xbmc.LOGWARNING])

    def test_the_apply_path_warns_for_both_sides(self):
        import inspect
        source = inspect.getsource(sync_mod.DbxSync._watch_sync_locked)
        self.assertIn("self._warn_empty_scan('movies', mov_items, merged_mov)", source)
        self.assertIn("self._warn_empty_scan('episodes', tvs_items, merged_tvs)", source)


if __name__ == '__main__':
    import unittest
    unittest.main()
