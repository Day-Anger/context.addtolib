# tests/test_kodi_mutation_contract_batch.py
"""Regression coverage for confirmed Kodi JSON-RPC mutations."""

from __future__ import annotations

import json
import unittest
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmc
from resources.lib.constants import TAG_TYP_MOV
from resources.lib.models import call
from resources.lib.services import sync


class CMedInfoMutationCase(helpers.AddonTestCase):
    def _movie(self):
        info = object.__new__(call.CMedInfo)
        info.w = 0
        info.type = TAG_TYP_MOV
        info.fid = 7
        info.cmd_set_mov = 'SetMovieDetails resume %s %s %s'
        info.cmd_set_movw = 'SetMovieDetails playcount %s %s'
        return info

    def test_watch_and_resume_success_returns_watched(self):
        info = self._movie()
        with mock.patch.object(
            xbmc, 'executeJSONRPC',
            return_value='{"jsonrpc":"2.0","result":"OK","id":1}',
        ):
            self.assertEqual(info.setpos(90.0, 100.0, 80), 1)

    def test_watch_failure_keeps_original_resume(self):
        info = self._movie()
        calls = []

        def execute(command):
            calls.append(command)
            if 'playcount' in command:
                return json.dumps({'error': {'code': -32601, 'message': 'no'}})
            return json.dumps({'result': 'OK'})

        with mock.patch.object(xbmc, 'executeJSONRPC', side_effect=execute):
            self.assertEqual(info.setpos(90.0, 100.0, 80), 0)
        self.assertTrue(any('90.0 100.0' in command for command in calls))

    def test_watch_and_resume_failure_returns_minus_one(self):
        info = self._movie()
        with mock.patch.object(
            xbmc, 'executeJSONRPC',
            return_value=json.dumps({'error': {'code': -32601}}),
        ):
            self.assertEqual(info.setpos(90.0, 100.0, 80), -1)

    def test_watch_success_remains_authoritative_if_resume_clear_fails(self):
        info = self._movie()

        def execute(command):
            if 'playcount' in command:
                return json.dumps({'result': 'OK'})
            return json.dumps({'error': {'code': -32601}})

        with mock.patch.object(xbmc, 'executeJSONRPC', side_effect=execute):
            self.assertEqual(info.setpos(90.0, 100.0, 80), 1)

    def test_malformed_mutation_response_fails_closed(self):
        info = self._movie()
        with mock.patch.object(xbmc, 'executeJSONRPC', return_value='not-json'):
            self.assertEqual(info.setpos(10.0, 100.0, 0), -1)


class SyncMutationCase(helpers.AddonTestCase):
    def test_sync_set_info_reports_failed_kodi_mutation(self):
        obj = object.__new__(sync.DbxSync)
        obj._getmovies = mock.Mock(return_value=[{
            'id': 7, 'file': 'movie.strm', 'watched': 1,
            'position': 0.0, 'total': 100.0,
        }])
        obj._calc_progress_steps = mock.Mock()
        obj._progress_step = mock.Mock()
        obj.prog_msgs = [''] * 20
        obj.cmd_set_mov = 'SetMovieDetails resume %s %s %s'
        obj.cmd_set_movw = 'SetMovieDetails playcount %s %s'
        with mock.patch.object(
            xbmc, 'executeJSONRPC',
            return_value=json.dumps({'error': {'code': -32601}}),
        ):
            result = obj._set_info([{
                'file': 'movie.strm', 'watched': 1,
                'position': 0.0, 'total': 100.0,
            }], is_movie=True)
        self.assertFalse(result)


if __name__ == '__main__':
    unittest.main()
