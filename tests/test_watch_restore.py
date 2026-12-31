# tests/test_watch_restore.py
"""The watch marks of a backup are written back, and only raised.

A restore puts the files back; the checkmarks live in Kodi's database, and
on a box that was reset that database is empty.  The document the archive
carries holds them, and `apply_watch_document` writes what the library does
not have.

The archive may be weeks older than the library, so the rule is one-sided:
a row the library reports as watched is never lowered and a bookmark the
library already holds is never replaced.  The `id` a record carries is the
one of the box that wrote it - the row of THIS box is what is written.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import os
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.sync as sync_mod
from resources.lib import persistence

WRITER_ID = 1


class WatchRestoreCase(helpers.AddonTestCase):

    def _sync(self):
        canned = '#'.join('m%d' % index for index in range(24))
        with mock.patch.object(sync_mod, 'tl', return_value=canned):
            return sync_mod.DbxSync()

    def _record(self, file: str, watched: int = 0,
                position: float = 0.0, total: float = 0.0) -> dict:
        return {'id': WRITER_ID, 'file': file, 'watched': watched,
                'position': position, 'total': total}

    def _document(self, movies, episodes) -> str:
        text = persistence.encode_document(
            'WATCHSYNC', 1,
            {'stamp': '1', 'movies': movies, 'episodes': episodes})
        path = os.path.join(self.profile, 'document')
        with open(path, 'w', encoding='utf-8', newline='') as flow:
            flow.write(text)
        return path

    def _apply(self, obj, document, movies, episodes):
        with mock.patch.object(obj, '_getmovies', return_value=movies), \
                mock.patch.object(obj, '_gettvshows', return_value=episodes), \
                mock.patch.object(sync_mod, 'wait', return_value=None), \
                mock.patch.object(sync_mod, '_execute_mutation',
                                  return_value=True) as mutation:
            applied = obj.apply_watch_document(document)
        return applied, [call[0][0] for call in mutation.call_args_list]

    def test_a_mark_the_library_does_not_have_is_written(self):
        obj = self._sync()
        row = {'id': 7, 'file': '/Movies/a.strm', 'watched': 0,
               'position': 0.0, 'total': 0.0}
        document = self._document([self._record('Movies/a.strm', watched=1)], [])

        applied, commands = self._apply(obj, document, [row], [])

        self.assertEqual(applied, 1)
        self.assertEqual(len(commands), 1)
        self.assertIn('"movieid":7', commands[0],
                      'the row of this box is written, not the id of the writer')
        self.assertIn('"playcount": 1', commands[0])

    def test_a_watched_row_is_never_lowered(self):
        obj = self._sync()
        row = {'id': 7, 'file': '/Movies/a.strm', 'watched': 2,
               'position': 0.0, 'total': 0.0}
        document = self._document([self._record('Movies/a.strm', watched=0)], [])

        applied, commands = self._apply(obj, document, [row], [])

        self.assertEqual(applied, 0)
        self.assertEqual(commands, [])

    def test_a_bookmark_the_library_holds_is_kept(self):
        obj = self._sync()
        row = {'id': 7, 'file': '/Movies/a.strm', 'watched': 0,
               'position': 900.0, 'total': 5000.0}
        document = self._document(
            [self._record('Movies/a.strm', position=500.0, total=5000.0)], [])

        applied, commands = self._apply(obj, document, [row], [])

        self.assertEqual(applied, 0)
        self.assertEqual(commands, [])

    def test_a_bookmark_the_library_lost_is_written(self):
        obj = self._sync()
        row = {'id': 7, 'file': '/Movies/a.strm', 'watched': 0,
               'position': 0.0, 'total': 0.0}
        document = self._document(
            [self._record('Movies/a.strm', position=500.0, total=5000.0)], [])

        applied, commands = self._apply(obj, document, [row], [])

        self.assertEqual(applied, 1)
        self.assertEqual(len(commands), 1)
        self.assertIn('"position":500', commands[0])

    def test_a_record_without_a_row_is_skipped(self):
        obj = self._sync()
        document = self._document([self._record('Movies/gone.strm', watched=1)], [])

        applied, commands = self._apply(obj, document, [], [])

        self.assertEqual(applied, 0)
        self.assertEqual(commands, [])

    def test_an_episode_is_matched_by_its_show_and_file(self):
        obj = self._sync()
        row = {'id': 11, 'file': '/TV Shows/probe/probe.s01e01.strm',
               'watched': 0, 'position': 0.0, 'total': 0.0}
        document = self._document(
            [], [self._record('TV Shows/probe/probe.s01e01.strm', watched=1)])

        applied, commands = self._apply(obj, document, [], [row])

        self.assertEqual(applied, 1)
        self.assertIn('"episodeid":11', commands[0])
        self.assertIn('"playcount": 1', commands[0])

    def test_a_document_that_cannot_be_read_writes_nothing(self):
        obj = self._sync()
        path = os.path.join(self.profile, 'broken')
        with open(path, 'w', encoding='utf-8', newline='') as flow:
            flow.write('not a document')

        applied, commands = self._apply(obj, path, [], [])

        self.assertEqual(applied, -1)
        self.assertEqual(commands, [])
