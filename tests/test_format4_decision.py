# tests/test_format4_decision.py
"""Format 4: the index-driven decision.

The decision is the same shape as the legacy merge - changed here, changed
there, changed on both - but it is driven by the index, so no cloud listing
is needed and a content-identical difference is settled by the hash
without a download.
"""

from __future__ import annotations

import os
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.sync_format4 as fmt4
from resources.lib.repositories.pack import PackManifest

DIR = 'tvshows/the.ark'
NAME = 'the.ark.s03e01.strm'
REL = DIR + '/' + NAME


def _fp(mtime, size, md5=''):
    return (float(mtime), int(size), md5)


def _hash_of(text):
    """The portable hash - the way the merge computes the digests."""
    from resources.lib.repositories.pack import portable_digest
    return portable_digest(text.encode('utf-8', 'replace'))


def _index(files=None, generation=1):
    """files: {bare name: fingerprint} of the one directory under test."""
    manifest = PackManifest(generation=generation)
    manifest.set_dir(DIR, 'sha1:stub', files or {})
    return manifest


class DecisionCase(helpers.AddonTestCase):

    def _sync(self):
        obj = object.__new__(fmt4.Format4Sync)
        obj.dbx = mock.Mock()
        obj.lib_dir = os.path.join(self.profile, 'LIB')
        obj.profile_dir = self.profile
        obj.template = None
        obj.lib_prefix = 'lib'
        return obj

    def _local(self, files=None):
        """files: {bare name: fingerprint}"""
        meta = {}
        digests = {}
        for name, fp in (files or {}).items():
            key = 'lib/' + DIR + '/' + name
            meta[key] = (fp[0], fp[1], os.path.join(self.profile, DIR, name))
            if fp[2]:
                digests[key] = fp[2]
        return meta, digests

    def test_a_box_without_a_baseline_keeps_what_the_cloud_does_not_know(self):
        # The box has no baseline: the file it holds and the cloud does not
        # know may be a show the other box deleted.  Uploading it would
        # undo that deletion - deleting it would lose the data of this
        # box.  So it stays where it is, and the next sync (with a
        # baseline) tells the two apart.
        obj = self._sync()
        files = {NAME: _fp(100, 5, 'aa')}
        meta, digests = self._local(files)

        decision = obj.decide(meta, digests, None, _index({}))

        self.assertEqual(decision.upload_dirs, set(),
                         'the deletion of the other box must not be undone')
        self.assertEqual(decision.kept_local,
                         [DIR + '/' + NAME])

    def test_a_new_show_reaches_the_cloud_once_the_baseline_is_there(self):
        # the baseline is the cloud's index: the file is not in it, so it
        # is a local addition and it goes up
        obj = self._sync()
        files = {NAME: _fp(100, 5, 'aa')}
        meta, digests = self._local(files)

        decision = obj.decide(meta, digests, _index({}), _index({}))

        self.assertEqual(decision.upload_dirs, {DIR})
        self.assertEqual(decision.kept_local, [])

    def test_a_box_without_a_baseline_takes_the_cloud(self):
        # The first format-4 sync of a box: it has no baseline, so there
        # is nothing to arbitrate with.  A dialog per file would be a wall
        # of conflicts over a difference that is not a change at all.
        obj = self._sync()
        cloud = {NAME: _fp(200, 5, 'bb')}
        local = {NAME: _fp(100, 5, 'aa')}
        meta, digests = self._local(local)

        decision = obj.decide(meta, digests, None, _index(cloud))

        self.assertEqual(decision.conflicts, {},
                         'without a baseline the cloud decides, not a dialog')
        self.assertEqual(decision.download_dirs, {DIR})
        self.assertEqual(decision.upload_dirs, set())

    def test_an_unchanged_tree_moves_nothing(self):
        obj = self._sync()
        files = {NAME: _fp(100, 5, 'aa')}
        meta, digests = self._local(files)
        decision = obj.decide(meta, digests, _index(files), _index(files))
        self.assertEqual(decision.upload_dirs, set())
        self.assertEqual(decision.download_dirs, set())
        self.assertEqual(decision.conflicts, {})
        self.assertEqual(decision.unchanged, 1)

    def test_a_locally_changed_file_is_uploaded(self):
        obj = self._sync()
        old = {NAME: _fp(100, 5, 'aa')}
        new = {NAME: _fp(200, 5, 'bb')}
        meta, digests = self._local(new)
        decision = obj.decide(meta, digests, _index(old), _index(old))
        self.assertEqual(decision.upload_dirs, {DIR})
        self.assertEqual(decision.download_dirs, set())

    def test_a_cloud_changed_file_is_downloaded(self):
        obj = self._sync()
        old = {NAME: _fp(100, 5, 'aa')}
        new = {NAME: _fp(200, 5, 'bb')}
        meta, digests = self._local(old)
        decision = obj.decide(meta, digests, _index(old), _index(new))
        self.assertEqual(decision.download_dirs, {DIR})
        self.assertEqual(decision.upload_dirs, set())

    def test_a_new_local_file_is_uploaded(self):
        obj = self._sync()
        meta, digests = self._local({NAME: _fp(200, 5, 'bb')})
        decision = obj.decide(meta, digests, _index(), _index())
        self.assertEqual(decision.upload_dirs, {DIR})
        self.assertEqual(decision.added, [REL])

    def test_a_file_only_in_the_cloud_is_downloaded(self):
        obj = self._sync()
        meta, digests = self._local()
        decision = obj.decide(meta, digests, _index(), _index({NAME: _fp(200, 5, 'bb')}))
        self.assertEqual(decision.download_dirs, {DIR})
        self.assertEqual(decision.to_download, [REL])

    def test_a_local_addition_is_an_upload_not_a_deletion(self):
        # the file is here and was never in the baseline: it is an addition,
        # and it must not be treated as a file the cloud dropped
        obj = self._sync()
        meta, digests = self._local({NAME: _fp(200, 5, 'bb')})
        decision = obj.decide(meta, digests, _index(), _index())
        self.assertEqual(decision.added, [REL])
        self.assertEqual(decision.to_delete_local, [])

    def test_a_file_the_cloud_dropped_is_deleted_locally(self):
        # the baseline had it, the cloud no longer has it, the local copy
        # is still there: the cloud's deletion wins
        obj = self._sync()
        meta, digests = self._local({NAME: _fp(100, 5, 'aa')})
        decision = obj.decide(meta, digests, _index({NAME: _fp(100, 5, 'aa')}), _index())
        self.assertEqual(decision.to_delete_local, [REL])
        self.assertEqual(decision.added, [])

    def test_a_file_deleted_on_both_sides_is_nothing(self):
        obj = self._sync()
        meta, digests = self._local()
        decision = obj.decide(meta, digests, _index({NAME: _fp(100, 5, 'aa')}), _index())
        self.assertEqual(decision.to_delete_local, [])
        self.assertEqual(decision.added, [])
        self.assertEqual(decision.to_download, [])

    def test_both_sides_changed_differently_is_a_conflict(self):
        obj = self._sync()
        base = {NAME: _fp(100, 5, 'aa')}
        meta, digests = self._local({NAME: _fp(200, 5, 'bb')})
        decision = obj.decide(meta, digests, _index(base), _index({NAME: _fp(300, 5, 'cc')}))
        self.assertEqual(decision.conflicts, {REL: 'both'})

    def test_both_sides_changed_but_the_content_matches_is_not_a_conflict(self):
        # different mtime, same content: the hash settles it without a
        # download - the legacy path had to fetch the file to learn this
        obj = self._sync()
        base = {NAME: _fp(100, 5, 'aa')}
        meta, digests = self._local({NAME: _fp(200, 5, 'aa')})
        decision = obj.decide(meta, digests, _index(base), _index({NAME: _fp(300, 5, 'aa')}))
        self.assertEqual(decision.conflicts, {})
        self.assertEqual(decision.unchanged, 1)

    def test_the_root_directory_is_its_own_group(self):
        decision = fmt4.Format4Decision()
        self.assertEqual(decision.dir_of('linktable'), '')
        self.assertEqual(decision.dir_of('a/b/c.strm'), 'a/b')

    def test_the_local_key_strips_the_library_prefix(self):
        obj = self._sync()
        self.assertEqual(obj.local_key('lib/tv shows/x.strm'), 'tvshows/x.strm')
        self.assertEqual(obj.local_key('other/x.strm'), 'other/x.strm')


    def test_the_local_files_of_a_directory_are_found(self):
        # the keys of the scan are case folded and the directory of the
        # index keeps its own spelling - the files have to be found
        # anyway, or the directory looks deleted and the index loses it
        obj = self._sync()
        meta = {
            'lib/tv shows/the.rookie/tvs.pack': (1.0, 10, '/x/tvs.pack'),
            'lib/tv shows/the.rookie/s01e01.strm': (2.0, 20, '/x/s01e01.strm'),
        }
        for spelling in ('tvshows/the.rookie',):
            files = obj._local_files_of(spelling, meta, {})
            self.assertEqual(sorted(files), ['s01e01.strm', 'tvs.pack'],
                             spelling)
        # a directory that holds only the folders of the shows has no
        # files of its own
        self.assertEqual(obj._local_files_of('tvshows', meta, {}), {})

    def test_the_local_files_do_not_depend_on_the_library_folder(self):
        # the folder of the library is a setting and differs from box to
        # box - the files are found by their path inside the library
        obj = self._sync()
        obj.lib_prefix = '1234'
        meta = {
            '1234/tv shows/the.rookie/tvs.pack': (1.0, 10, '/x/tvs.pack'),
        }
        files = obj._local_files_of('tvshows/the.rookie', meta, {})
        self.assertEqual(list(files), ['tvs.pack'])

    def test_the_background_scan_is_not_a_change_of_the_library(self):
        # The background scan rewrites the files of a show: the same
        # meaning, a new mtime.  Judging by the time alone made the guard
        # throw away the cloud's version of sixty directories and left the
        # two boxes apart.
        obj = self._sync()
        path = os.path.join(self.profile, 'show.strm')
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write('the same content')
        meta = {'lib/' + DIR + '/show.strm': (100.0, 16, path)}
        digests = {'lib/' + DIR + '/show.strm': _hash_of('the same content')}
        os.utime(path, (200.0, 200.0))

        changed = obj.locally_changed_dirs({DIR}, meta, digests)

        self.assertEqual(changed, set(),
                         'a new mtime with the same content is not a change')

    def test_a_real_change_is_still_caught(self):
        # the content differs - that is a change and the guard must hold
        obj = self._sync()
        path = os.path.join(self.profile, 'show.strm')
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write('other content')
        meta = {'lib/' + DIR + '/show.strm': (100.0, 16, path)}
        digests = {'lib/' + DIR + '/show.strm': _hash_of('the same content')}
        os.utime(path, (200.0, 200.0))

        changed = obj.locally_changed_dirs({DIR}, meta, digests)

        self.assertEqual(changed, {DIR.casefold()})

    def test_a_changed_size_is_caught_without_a_hash(self):
        obj = self._sync()
        path = os.path.join(self.profile, 'show.strm')
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write('a much longer content')
        meta = {'lib/' + DIR + '/show.strm': (100.0, 5, path)}

        changed = obj.locally_changed_dirs({DIR}, meta, {})

        self.assertEqual(changed, {DIR.casefold()})

    def test_the_names_of_the_folders_are_portable(self):
        # the index is shared by the boxes: it names the folders of the
        # library in a fixed way, whatever they are called on disk
        obj = self._sync()
        obj.mov_folder = 'Фильмы'
        obj.tvs_folder = 'Сериалы'
        self.assertEqual(obj._portable_dir('Фильмы/the.ark'), 'movies/the.ark')
        self.assertEqual(obj._portable_dir('Сериалы/the.ark'), 'tvshows/the.ark')
        self.assertEqual(obj._local_dir('movies/the.ark'), 'Фильмы/the.ark')
        self.assertEqual(obj._local_dir('tvshows/the.ark'), 'Сериалы/the.ark')
        # a directory that is not one of them keeps its name
        self.assertEqual(obj._portable_dir('Other/x'), 'Other/x')


class FingerprintRuleCase(helpers.AddonTestCase):

    def test_a_different_mtime_alone_is_not_a_change(self):
        # the index is shared by both boxes, so the mtime in it is a
        # baseline - judging by it marked hundreds of unchanged files as
        # changed and made every sync re-upload them
        self.assertFalse(fmt4._changed(_fp(100, 5), _fp(200, 5)))

    def test_a_different_size_is_a_change(self):
        self.assertTrue(fmt4._changed(_fp(100, 5), _fp(100, 6)))

    def test_the_same_pair_is_not_a_change(self):
        self.assertFalse(fmt4._changed(_fp(100, 5), _fp(100, 5)))

    def test_a_missing_baseline_is_a_change(self):
        self.assertTrue(fmt4._changed(_fp(100, 5), None))

    def test_the_hash_breaks_the_tie(self):
        self.assertTrue(fmt4._changed(_fp(100, 5, 'aa'), _fp(100, 5, 'bb')))
        self.assertFalse(fmt4._changed(_fp(100, 5, 'aa'), _fp(100, 5, 'aa')))
