# tests/test_document_revisions.py
"""The two big cloud documents are read only when they changed.

The watch statuses are 496 KB and the cards 150 KB, and the service asks for
both every few minutes.  On a box with 512 MB of RAM and a weak link that is
the whole cost of an idle run: 646 KB per cycle, 93 MB a day.  The revision is
one metadata call (a few hundred bytes) and the local copy is used while the
revision holds - the same discipline the index already uses (`index4.rev`).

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


class _FakeDbx:
    """A provider that answers a revision and counts the document reads."""

    def __init__(self, body=''):
        self.body = body
        self.revision = 'r1'
        self.reads = []
        self.sent = []
        self.lock_content = None

    def Connect(self):
        return True

    def Disconnect(self):
        pass

    def exists(self, path):
        return False

    def join(self, *args):
        return '/'.join(args)

    def delete(self, path):
        return True

    def file_revision(self, path):
        return self.revision

    def get_file(self, remote, local):
        self.reads.append(remote)
        os.makedirs(os.path.dirname(local), exist_ok=True)
        if remote.split('/')[-1] == 'synclock':
            if self.lock_content is None:
                raise IOError('no lock')
            content = self.lock_content
        else:
            content = self.body
        with open(local, 'w', encoding='utf-8') as handle:
            handle.write(content)

    def send_file(self, local, remote):
        with open(local, encoding='utf-8') as handle:
            content = handle.read()
        self.sent.append((remote, content))
        if remote.split('/')[-1] == 'synclock':
            self.lock_content = content


class _Base(helpers.AddonTestCase):
    def _sync(self, dbx):
        canned = '#'.join('m%d' % i for i in range(24))
        with mock.patch.object(sync_mod, 'tl', return_value=canned):
            obj = sync_mod.DbxSync()
        obj.dbx = dbx
        return obj

    @staticmethod
    def _reads(dbx, name):
        return [path for path in dbx.reads if path.endswith(name)]


class CardsRevisionCase(_Base):
    def _rpc(self):
        def handler(payload):
            if payload['method'] == 'VideoLibrary.GetTVShows':
                return {'result': {'tvshows': []}}
            if payload['method'] == 'VideoLibrary.GetMovies':
                return {'result': {'movies': []}}
            return {'result': 'OK'}
        return handler

    def test_an_unchanged_cards_document_is_not_downloaded_again(self):
        dbx = _FakeDbx(body='')
        obj = self._sync(dbx)
        with mock.patch.object(sync_mod.library_meta, '_rpc',
                               side_effect=self._rpc()):
            obj._sync_cards()
            obj._sync_cards()
        self.assertEqual(len(self._reads(dbx, 'showmeta')), 1,
                         'the second run downloaded the same document again')

    def test_a_new_revision_downloads_the_cards_again(self):
        dbx = _FakeDbx(body='')
        obj = self._sync(dbx)
        with mock.patch.object(sync_mod.library_meta, '_rpc',
                               side_effect=self._rpc()):
            obj._sync_cards()
            dbx.revision = 'r2'
            obj._sync_cards()
        self.assertEqual(len(self._reads(dbx, 'showmeta')), 2)

    def test_a_new_title_in_the_library_is_published_without_a_download(self):
        # the cloud did not change, but this box has a new title: the export
        # has to run and the document has to go up
        dbx = _FakeDbx(body='')
        obj = self._sync(dbx)
        card = {'title': 'Склиф', 'plot': 'Врачи.', 'premiered': '2025-12-02',
                'ids': {'tmdb': '307454'}}

        def handler(payload):
            method = payload['method']
            if method == 'VideoLibrary.GetTVShows':
                return {'result': {'tvshows': []}}
            if method == 'VideoLibrary.GetMovies':
                return {'result': {'movies': []}}
            return {'result': 'OK'}

        with mock.patch.object(sync_mod.library_meta, '_rpc',
                               side_effect=handler):
            obj._sync_cards()
        def fake_list(method, properties):
            if method == 'VideoLibrary.GetTVShows':
                return [{'tvshowid': 5, 'file': '/lib/TV Shows/склиф/',
                         'title': 'Склиф', 'plot': 'Врачи.',
                         'premiered': '2025-12-02',
                         'uniqueid': {'tmdb': '307454'}}]
            return []

        with mock.patch.object(sync_mod.library_meta, 'export_cards',
                               return_value={'shows': {'tvshows/склиф': card},
                                             'movies': {}}), \
                mock.patch.object(sync_mod.library_meta, '_list',
                                  side_effect=fake_list):
            obj._sync_cards()

        self.assertEqual(len(self._reads(dbx, 'showmeta')), 1,
                         'the unchanged document was downloaded again')
        uploaded = [content for path, content in dbx.sent
                    if path.endswith('showmeta')]
        self.assertTrue(uploaded, 'the new title was never published')
        self.assertIn('307454', uploaded[-1])


class StateLocationCase(_Base):
    """The state belongs to the box, the library belongs to the setting.

    The state must not be written to `libpath` - the library root.  A library
    copied to another box carried the merge baseline with it, and the merge
    reads a baseline it did not write as its own memory: the files it names
    are "deleted here" and the deletion goes to the cloud.
    """

    def _library(self):
        path = os.path.join(self.profile, 'library_root')
        os.makedirs(path, exist_ok=True)
        self.set_setting('libpath', path + os.sep)
        return path

    def test_the_state_does_not_live_in_the_library(self):
        library = self._library()
        obj = self._sync(_FakeDbx())
        self.assertEqual(os.path.normcase(obj.vdb_sync_loacal_dir),
                         os.path.normcase(os.path.join(library, 'LIB')),
                         'the library must stay where the setting points')
        self.assertNotEqual(os.path.normcase(obj.vdb_sync_loacal_pr_dir),
                            os.path.normcase(library),
                            'the state must not live in the library')

    def test_the_state_of_an_old_box_is_moved_out_of_the_library(self):
        library = self._library()
        with open(os.path.join(library, 'index4.base'), 'w', encoding='utf-8') as handle:
            handle.write('ATL-JSON\t1\tATL-PACK\t1\n{}')
        with open(os.path.join(library, 'uid'), 'w', encoding='utf-8') as handle:
            handle.write('17956803028888286')

        obj = self._sync(_FakeDbx())

        profile = obj.vdb_sync_loacal_pr_dir
        self.assertTrue(os.path.exists(os.path.join(profile, 'index4.base')))
        self.assertFalse(os.path.exists(os.path.join(library, 'index4.base')))
        self.assertTrue(os.path.exists(os.path.join(profile, 'uid')))
        self.assertFalse(os.path.exists(os.path.join(library, 'uid')))
        self.assertEqual(obj.addon_uid, '17956803028888286',
                         'the id of the box must survive the move')

    def test_the_id_in_the_library_wins_over_a_leftover_in_the_profile(self):
        # the box used the library id for every run before the move; a profile
        # id from an older install is not the identity the fleet knows
        library = self._library()
        with open(os.path.join(library, 'uid'), 'w', encoding='utf-8') as handle:
            handle.write('16516962689485684')
        with open(os.path.join(self.profile, 'uid'), 'w', encoding='utf-8') as handle:
            handle.write('16516921183010441')

        obj = self._sync(_FakeDbx())

        self.assertEqual(obj.addon_uid, '16516962689485684')
        with open(os.path.join(self.profile, 'uid'), encoding='utf-8') as handle:
            self.assertEqual(handle.read(), '16516962689485684')
        self.assertFalse(os.path.exists(os.path.join(library, 'uid')),
                         'the duplicate must not be left in the library')

    def test_the_same_id_in_both_places_is_only_deduplicated(self):
        library = self._library()
        for path in (os.path.join(library, 'uid'), os.path.join(self.profile, 'uid')):
            with open(path, 'w', encoding='utf-8') as handle:
                handle.write('17956803028888286')

        obj = self._sync(_FakeDbx())

        self.assertEqual(obj.addon_uid, '17956803028888286')
        self.assertFalse(os.path.exists(os.path.join(library, 'uid')))


class WatchRevisionCase(_Base):
    def _local(self, obj, recs):
        os.makedirs(os.path.dirname(obj.inf_f_path), exist_ok=True)
        body = obj.separator_ws3.join(['1.0', '', obj._pack(recs)])
        with open(obj.inf_f_path, 'w', encoding='utf-8') as handle:
            handle.write(body)

    def test_an_unchanged_watch_document_is_not_downloaded_again(self):
        dbx = _FakeDbx()
        obj = self._sync(dbx)
        recs = [{'id': -1, 'file': 'show/ep.strm', 'watched': 0,
                 'position': 0.0, 'total': 0.0, 'ts': 0.0}]
        self._local(obj, recs)
        dbx.body = obj.separator_ws3.join(['2.0', '', obj._pack(recs)])

        obj.watch_sync()
        obj.watch_sync()

        self.assertEqual(len(self._reads(dbx, 'watchsync')), 1,
                         'the second run downloaded the same document again')

    def test_a_new_revision_downloads_the_watch_document_again(self):
        dbx = _FakeDbx()
        obj = self._sync(dbx)
        recs = [{'id': -1, 'file': 'show/ep.strm', 'watched': 0,
                 'position': 0.0, 'total': 0.0, 'ts': 0.0}]
        self._local(obj, recs)
        dbx.body = obj.separator_ws3.join(['2.0', '', obj._pack(recs)])

        obj.watch_sync()
        dbx.revision = 'r2'
        obj.watch_sync()

        self.assertEqual(len(self._reads(dbx, 'watchsync')), 2)
