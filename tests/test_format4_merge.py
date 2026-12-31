# tests/test_format4_merge.py
"""Format 4: the whole merge, end to end.

The orchestrator keeps the locks and the conflict dialog; the branch does
the decision, the packs and the commit.  This drives the branch with a
provider double and checks the observable result: the files on disk, the
mtime the manifest carries, and the index that was committed.
"""

from __future__ import annotations

import json
import os
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.sync_format4 as fmt4
from resources.lib.constants import STYPE_MERGED, STYPE_NO_SYNC, STYPE_UPLOAD
from resources.lib.repositories.pack import PackManifest

DIR = 'tvshows/the.rookie'
NAME = 'the.rookie.s07e01.strm'
TEXT = 'plugin://context.addtolib//?#strmtype=#10003&#strmfile=#x&#strmurl=#plugin://x'
MTIME = 1790447335.0


class _Transport:
    """A provider double: text objects and binary packs."""

    def __init__(self, text_objects=None, binary_objects=None):
        self.text = dict(text_objects or {})
        self.binary = dict(binary_objects or {})
        self.uploaded_text: list = []
        self.uploaded_binary: list = []
        self.deleted: list = []
        self.revisions: dict = {}
        self.get_file_calls: list = []

    def exists(self, path):
        return path.lstrip('/') in self.text or path.lstrip('/') in self.binary

    def file_revision(self, dbx_file):
        """The revision the sync asks for before downloading a document."""
        key = dbx_file.lstrip('/')
        if key not in self.text and key not in self.binary:
            return ''
        return self.revisions.setdefault(key, 'rev-1')

    def get_file(self, dbx_file, local_file):
        key = dbx_file.lstrip('/')
        self.get_file_calls.append(key)
        if key not in self.text:
            return ''
        with open(local_file, 'w', encoding='utf-8') as out:
            out.write(self.text[key])
        return {'name': dbx_file}

    def send_file(self, local_file, dbx_file):
        with open(local_file, 'r', encoding='utf-8') as fh:
            self.text[dbx_file.lstrip('/')] = fh.read()
        self.uploaded_text.append(dbx_file)
        # every write is a new revision
        self.revisions[dbx_file.lstrip('/')] = 'rev-%d' % (len(self.uploaded_text) + 1)

    def put_binary(self, dbx_file, data):
        self.binary[dbx_file.lstrip('/')] = data
        self.uploaded_binary.append(dbx_file)

    def get_binary(self, dbx_file, local_file):
        key = dbx_file.lstrip('/')
        if key not in self.binary:
            raise OSError('missing: %s' % dbx_file)
        with open(local_file, 'wb') as out:
            out.write(self.binary[key])
        return len(self.binary[key])

    def listdir(self, dbx_path):
        # the provider gives the paths of the account - 'packs/sha1_x.zip',
        # not the bare name.  The code has to cope with that.
        prefix = dbx_path.strip('/') + '/'
        dirs = []
        files = []
        for key in list(self.text) + list(self.binary):
            if not key.startswith(prefix):
                continue
            name = key[len(prefix):]
            if '/' in name:
                dirs.append(name.split('/')[0])
            else:
                files.append(key)
        return dirs, files

    def delete(self, dbx_path):
        key = dbx_path.lstrip('/')
        self.text.pop(key, None)
        self.binary.pop(key, None)
        self.deleted.append(dbx_path)


class MergeCase(helpers.AddonTestCase):

    def _sync(self, transport, stage=None, step=None):
        obj = object.__new__(fmt4.Format4Sync)
        obj.dbx = transport
        obj.lib_dir = os.path.join(self.profile, 'LIB')
        obj.profile_dir = self.profile
        obj.template = None
        obj.lib_prefix = 'lib'
        obj._current_index = None
        obj.stage = stage
        obj.step = step
        return obj

    def _local_tree(self, files):
        lib = os.path.join(self.profile, 'LIB', 'TV Shows', 'the.rookie')
        os.makedirs(lib, exist_ok=True)
        for name, text in files.items():
            path = os.path.join(lib, name)
            with open(path, 'w', encoding='utf-8') as fh:
                fh.write(text)
            os.utime(path, (MTIME, MTIME))
        return lib

    def _scan(self, lib):
        meta = {}
        digests = {}
        for name in os.listdir(lib):
            path = os.path.join(lib, name)
            st = os.stat(path)
            key = 'lib/' + DIR + '/' + name
            meta[key] = (st.st_mtime, st.st_size, path)
            digests[key] = 'md5-' + name
        return meta, digests

    def _cloud_index(self, generation=1, **dirs):
        manifest = PackManifest(generation=generation)
        for rel, files in dirs.items():
            manifest.set_dir(rel, 'sha1:stub', files)
        return manifest

    def test_a_changed_cloud_file_is_downloaded_and_the_index_committed(self):
        cloud = self._cloud_index(**{DIR: {NAME: (MTIME, len(TEXT), 'md5')}})
        transport = _Transport(text_objects={'index4.base': cloud.to_document()})
        obj = self._sync(transport)

        # the local copy is the old one, the baseline says so, the cloud
        # has the new content: the cloud is ahead
        lib = self._local_tree({NAME: 'old'})
        meta, digests = self._scan(lib)
        index_local = self._cloud_index(
            **{DIR: {NAME: (MTIME, len('old'), 'md5-' + NAME)}})
        with open(os.path.join(self.profile, 'index4.base'), 'w',
                  encoding='utf-8') as fh:
            fh.write(index_local.to_document())
        self._make_pack(transport, {NAME: TEXT})

        mode = obj.merge(meta, digests)

        self.assertEqual(mode, STYPE_MERGED)
        with open(os.path.join(lib, NAME), 'r', encoding='utf-8') as fh:
            self.assertEqual(fh.read(), TEXT)
        self.assertAlmostEqual(os.path.getmtime(os.path.join(lib, NAME)), MTIME, delta=0.5)
        # the index was committed locally and to the cloud
        self.assertIn('/index4.base', transport.uploaded_text)
        self.assertTrue(os.path.exists(os.path.join(self.profile, 'index4.base')))

    def test_the_stages_of_the_merge_are_reported(self):
        # the progress bar must show what the merge is doing - without it
        # the bar keeps the message of the step before the merge and looks
        # stuck for the whole run
        stages = []
        cloud = self._cloud_index(**{DIR: {NAME: (MTIME, len(TEXT), 'md5')}})
        transport = _Transport(text_objects={'index4.base': cloud.to_document()})
        obj = self._sync(transport, stage=lambda name, count=0: stages.append(name))
        # the local copy is the old one, the baseline says so, the cloud
        # has the new content: the cloud is ahead - it has to be fetched
        lib = self._local_tree({NAME: 'old'})
        meta, digests = self._scan(lib)
        index_local = self._cloud_index(
            **{DIR: {NAME: (MTIME, len('old'), 'md5-' + NAME)}})
        with open(os.path.join(self.profile, 'index4.base'), 'w',
                  encoding='utf-8') as fh:
            fh.write(index_local.to_document())
        self._make_pack(transport, {NAME: TEXT})

        obj.merge(meta, digests)

        self.assertIn('download', stages)

    def test_the_upload_stage_is_reported(self):
        # the local copy is the new one and the baseline says it was the
        # old one: the pack has to go up
        stages = []
        cloud = self._cloud_index(
            **{DIR: {NAME: (MTIME, len('old'), 'md5-' + NAME)}})
        transport = _Transport(text_objects={'index4.base': cloud.to_document()})
        obj = self._sync(transport, stage=lambda name, count=0: stages.append(name))
        lib = self._local_tree({NAME: TEXT})
        meta, digests = self._scan(lib)
        index_local = self._cloud_index(
            **{DIR: {NAME: (MTIME, len('old'), 'md5-' + NAME)}})
        with open(os.path.join(self.profile, 'index4.base'), 'w',
                  encoding='utf-8') as fh:
            fh.write(index_local.to_document())

        obj.merge(meta, digests)

        self.assertIn('upload', stages)

    def test_the_stage_knows_how_many_items_it_has(self):
        # the bar needs the number of items of the stage to walk through
        # it - without it the stage message is all the user sees and the
        # bar stands at 0%
        seen = []
        cloud = self._cloud_index(**{DIR: {NAME: (MTIME, len(TEXT), 'md5')}})
        transport = _Transport(text_objects={'index4.base': cloud.to_document()})
        obj = self._sync(transport,
                         stage=lambda name, count=0: seen.append((name, count)))
        lib = self._local_tree({NAME: 'old'})
        meta, digests = self._scan(lib)
        index_local = self._cloud_index(
            **{DIR: {NAME: (MTIME, len('old'), 'md5-' + NAME)}})
        with open(os.path.join(self.profile, 'index4.base'), 'w',
                  encoding='utf-8') as fh:
            fh.write(index_local.to_document())
        self._make_pack(transport, {NAME: TEXT})

        obj.merge(meta, digests)

        stages = dict(seen)
        self.assertIn('download', stages)
        self.assertEqual(stages['download'], 1, 'one directory to fetch')

    def test_every_item_of_a_stage_is_a_step(self):
        steps = []
        current = [None]

        def stage(name, count=0):
            current[0] = name

        def step():
            steps.append(current[0])

        cloud = self._cloud_index(**{DIR: {NAME: (MTIME, len(TEXT), 'md5')}})
        transport = _Transport(text_objects={'index4.base': cloud.to_document()})
        obj = self._sync(transport, stage=stage, step=step)
        lib = self._local_tree({NAME: 'old'})
        meta, digests = self._scan(lib)
        index_local = self._cloud_index(
            **{DIR: {NAME: (MTIME, len('old'), 'md5-' + NAME)}})
        with open(os.path.join(self.profile, 'index4.base'), 'w',
                  encoding='utf-8') as fh:
            fh.write(index_local.to_document())
        self._make_pack(transport, {NAME: TEXT})

        obj.merge(meta, digests)

        # the fetched directory is one item of the download stage, and the index
        # the run writes is one item of the commit stage
        self.assertEqual(steps, ['download', 'commit'],
                         'a stage item did not get its step: %s' % (steps,))

    def test_a_show_the_user_deleted_is_a_deletion_not_a_loss(self):
        # The user deleted the show: the folder is still there but empty.
        # The base held it, the cloud does not know it any more.  The
        # merge must not read that as a loss of the library and refuse to
        # commit - the deletion is the point.
        base = self._cloud_index(**{DIR: {NAME: (MTIME, len(TEXT), 'md5')}})
        cloud = self._cloud_index()
        transport = _Transport(text_objects={'index4.base': cloud.to_document()})
        obj = self._sync(transport)
        # the local tree holds the directory, but no file of it
        lib = self._local_tree({})
        meta, digests = self._scan(lib)
        with open(os.path.join(self.profile, 'index4.base'), 'w',
                  encoding='utf-8') as fh:
            fh.write(base.to_document())

        mode = obj.merge(meta, digests)

        self.assertEqual(mode, STYPE_MERGED,
                         'a deleted show is a deletion, not a lost library')

    def test_a_show_the_cloud_dropped_still_refuses_to_commit(self):
        # The cloud does not have the show any more, this box does.  The
        # two situations - a broken upload and a cloud that dropped the
        # show - look the same at the moment of the decision, so the
        # merge refuses to commit: nothing is applied and the next sync
        # plays the difference again.
        base = self._cloud_index(**{DIR: {NAME: (MTIME, len(TEXT), 'md5')}})
        cloud = self._cloud_index()
        transport = _Transport(text_objects={'index4.base': cloud.to_document()})
        obj = self._sync(transport)
        lib = self._local_tree({NAME: TEXT})
        meta, digests = self._scan(lib)
        with open(os.path.join(self.profile, 'index4.base'), 'w',
                  encoding='utf-8') as fh:
            fh.write(base.to_document())

        mode = obj.merge(meta, digests)

        self.assertEqual(mode, -3)
        self.assertNotIn('/index4.base', transport.uploaded_text,
                         'an index that would lose the library is not written')

    def test_the_stages_are_silent_without_a_caller(self):
        # a branch without a progress (the tests, the context menu) must
        # not break
        cloud = self._cloud_index(**{DIR: {NAME: (MTIME, len(TEXT), 'md5')}})
        transport = _Transport(text_objects={'index4.base': cloud.to_document()})
        obj = self._sync(transport)
        lib = self._local_tree({NAME: 'old'})
        meta, digests = self._scan(lib)
        index_local = self._cloud_index(
            **{DIR: {NAME: (MTIME, len('old'), 'md5-' + NAME)}})
        with open(os.path.join(self.profile, 'index4.base'), 'w',
                  encoding='utf-8') as fh:
            fh.write(index_local.to_document())
        self._make_pack(transport, {NAME: TEXT})

        self.assertEqual(obj.merge(meta, digests), STYPE_MERGED)

    def test_a_directory_that_could_not_be_downloaded_is_not_committed(self):
        # a fresh box that could not materialise a single directory committed
        # an index naming all 81 anyway, and the next run read their absence
        # as a local deletion - it emptied the index
        # and deleted the 82 packs of the account.  A run that applied
        # nothing must stop before the commit point.
        cloud = self._cloud_index(**{DIR: {NAME: (MTIME, len(TEXT), 'md5')}})
        transport = _Transport(text_objects={'index4.base': cloud.to_document()})
        obj = self._sync(transport)
        lib = os.path.join(self.profile, 'LIB', 'TV Shows', 'the.rookie')
        os.makedirs(lib, exist_ok=True)
        meta, digests = self._scan(lib)  # this box holds nothing
        # the transport carries no pack: the only directory cannot be fetched

        mode = obj.merge(meta, digests)

        self.assertEqual(mode, -3)
        self.assertNotIn('/index4.base', transport.uploaded_text)
        self.assertFalse(os.path.exists(os.path.join(self.profile, 'index4.base')))
        self.assertFalse(obj.local_changed)

    def test_an_empty_index_never_cleans_the_packs_of_the_cloud(self):
        # an empty index names no pack, so a sweep would delete every pack
        # of the account - which is what the damaged run did
        transport = _Transport(binary_objects={'packs/sha1_other.zip': b'x'})
        obj = self._sync(transport)

        obj._discard_unused_packs(PackManifest(generation=2))

        self.assertEqual(transport.deleted, [])

    def test_a_download_that_landed_is_reported_as_a_local_change(self):
        # the caller has to rescan the library: Kodi shows what it scanned,
        # and the .strm the run just wrote are invisible without the scan
        cloud = self._cloud_index(**{DIR: {NAME: (MTIME, len(TEXT), 'md5')}})
        transport = _Transport(text_objects={'index4.base': cloud.to_document()})
        obj = self._sync(transport)
        lib = self._local_tree({NAME: 'old'})
        meta, digests = self._scan(lib)
        index_local = self._cloud_index(
            **{DIR: {NAME: (MTIME, len('old'), 'md5-' + NAME)}})
        with open(os.path.join(self.profile, 'index4.base'), 'w',
                  encoding='utf-8') as fh:
            fh.write(index_local.to_document())
        self._make_pack(transport, {NAME: TEXT})

        obj.merge(meta, digests)

        self.assertTrue(obj.local_changed)

    def test_a_run_that_changed_nothing_reports_no_local_change(self):
        cloud = self._cloud_index(
            **{DIR: {NAME: (MTIME, len(TEXT), 'md5-' + NAME)}})
        transport = _Transport(text_objects={'index4.base': cloud.to_document()})
        obj = self._sync(transport)
        lib = self._local_tree({NAME: TEXT})
        meta, digests = self._scan(lib)
        with open(os.path.join(self.profile, 'index4.base'), 'w',
                  encoding='utf-8') as fh:
            fh.write(cloud.to_document())
        # the pack the index names is in the cloud: nothing is missing
        self._make_pack(transport, {NAME: TEXT})

        mode = obj.merge(meta, digests)

        self.assertEqual(mode, STYPE_NO_SYNC)
        self.assertFalse(obj.local_changed)

    def _make_pack(self, transport, files):
        import io
        import zipfile
        from resources.lib.repositories.zip import PACK_STAMP
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
            for name, text in files.items():
                info = zipfile.ZipInfo(name, PACK_STAMP)
                info.compress_type = zipfile.ZIP_DEFLATED
                zf.writestr(info, text)
        # the transport addresses the pack by the sanitised name
        transport.binary['packs/sha1_stub.zip'] = buf.getvalue()
        return buf.getvalue()

    def test_the_temporaries_of_the_transfer_are_removed(self):
        # the pack copies and the staging directory are temporaries: left
        # behind, every sync leaves another copy of the library in the
        # profile
        pack = os.path.join(self.profile, 'sha1_abc123.zip')
        with open(pack, 'w', encoding='utf-8') as fh:
            fh.write('pack')
        staging = os.path.join(self.profile, 'packstage', 'tvshows', 'x')
        os.makedirs(staging, exist_ok=True)
        with open(os.path.join(staging, 'f.txt'), 'w', encoding='utf-8') as fh:
            fh.write('x')

        obj = self._sync(_Transport())
        obj.cleanup_temporaries(self.profile)

        self.assertFalse(os.path.exists(pack))
        self.assertFalse(os.path.exists(os.path.join(self.profile, 'packstage')))

    def test_the_old_packs_stay_while_a_box_runs_the_old_format(self):
        # a box that still names the folders locally uploads its own
        # packs and drops ours - the two would chase each other
        transport = _Transport()
        transport.binary['packs/sha1_old.zip'] = b'old'
        obj = self._sync(transport)
        index = PackManifest(generation=1)
        index.set_dir('TV Shows/the.rookie', 'sha1:new',
                      {NAME: (MTIME, len(TEXT), 'md5')})

        obj._commit(index)

        self.assertNotIn('/packs/sha1_old.zip', transport.deleted)

    def test_the_old_packs_leave_the_cloud(self):
        # every change of a directory writes a new pack - the old ones
        # stay in the cloud and only take space there
        transport = _Transport()
        transport.binary['packs/sha1_old.zip'] = b'old'
        transport.binary['packs/sha1_new.zip'] = b'new'
        obj = self._sync(transport)
        index = PackManifest(generation=1)
        index.set_dir(DIR, 'sha1:new', {NAME: (MTIME, len(TEXT), 'md5')})

        obj._commit(index)

        # the list of the provider gives the paths of the account - the
        # pack of the index has to be recognised by its name, and it has
        # to stay.  Only the old one goes, and it goes by its own path.
        self.assertEqual(transport.deleted, ['/packs/sha1_old.zip'])

    def test_an_index_that_would_lose_the_library_is_not_written(self):
        # a bug that made the local files unfindable emptied the index
        # once - and an empty index keeps itself empty.  Such an index
        # must never be committed.
        # the cloud holds nothing, the baseline of this box holds the
        # directory, and the upload of the packs fails
        cloud = self._cloud_index()
        transport = _Transport(text_objects={'index4.base': cloud.to_document()})
        obj = self._sync(transport)

        index_local = self._cloud_index(
            **{DIR: {NAME: (MTIME, len(TEXT), 'md5-' + NAME)}})
        with open(os.path.join(self.profile, 'index4.base'), 'w',
                  encoding='utf-8') as fh:
            fh.write(index_local.to_document())
        self._make_pack(transport, {NAME: TEXT})
        lib = self._local_tree({NAME: TEXT})
        meta, digests = self._scan(lib)

        with mock.patch.object(obj, 'content_upload') as up:
            up.return_value = PackManifest(generation=1)
            mode = obj.merge(meta, digests)

        self.assertEqual(mode, -3)
        self.assertNotIn('/index4.base', transport.uploaded_text,
                         'the index must not reach the cloud')

    def test_a_deleted_directory_is_not_a_loss(self):
        # the user deleted the show here - the deletion goes to the
        # cloud, that is not a loss
        cloud = self._cloud_index(**{DIR: {NAME: (MTIME, len(TEXT), 'md5')}})
        transport = _Transport(text_objects={'index4.base': cloud.to_document()})
        obj = self._sync(transport)

        index_local = self._cloud_index(
            **{DIR: {NAME: (MTIME, len(TEXT), 'md5-' + NAME)}})
        with open(os.path.join(self.profile, 'index4.base'), 'w',
                  encoding='utf-8') as fh:
            fh.write(index_local.to_document())

        mode = obj.merge({}, {})

        self.assertEqual(mode, STYPE_MERGED)
        with open(os.path.join(self.profile, 'index4.base'), 'r',
                  encoding='utf-8') as fh:
            index = PackManifest.from_document(fh.read())
        self.assertNotIn(DIR, index.dirs)

    def test_a_locally_deleted_show_is_not_restored(self):
        # the user deleted the show here - the cloud still holds it, but
        # the deletion goes up to the cloud, the show does not come back
        cloud = self._cloud_index(**{DIR: {NAME: (MTIME, len(TEXT), 'md5')}})
        transport = _Transport(text_objects={'index4.base': cloud.to_document()})
        obj = self._sync(transport)

        # the baseline of this box holds the file, the cloud holds it, the
        # local copy is gone
        index_local = self._cloud_index(
            **{DIR: {NAME: (MTIME, len(TEXT), 'md5-' + NAME)}})
        with open(os.path.join(self.profile, 'index4.base'), 'w',
                  encoding='utf-8') as fh:
            fh.write(index_local.to_document())
        self._make_pack(transport, {NAME: TEXT})

        mode = obj.merge({}, {})

        self.assertEqual(mode, STYPE_MERGED)
        lib = os.path.join(self.profile, 'LIB', 'TV Shows', 'the.rookie')
        self.assertFalse(os.path.exists(os.path.join(lib, NAME)),
                         'the deleted show must not be restored')
        # and it must be gone from the index - otherwise the next sync
        # brings it back from the cloud
        with open(os.path.join(self.profile, 'index4.base'), 'r',
                  encoding='utf-8') as fh:
            index = PackManifest.from_document(fh.read())
        self.assertNotIn(DIR, index.dirs,
                         'the deleted show must be gone from the index')
        self.assertNotIn('/' + DIR, transport.uploaded_text,
                         'the index without the show must reach the cloud')

    def test_a_local_change_during_the_sync_is_not_thrown_away(self):
        # the user works on the library while the sync runs: the cloud's
        # version of that directory must not overwrite the new work
        cloud = self._cloud_index(**{DIR: {NAME: (MTIME, len(TEXT), 'md5')}})
        transport = _Transport(text_objects={'index4.base': cloud.to_document()})
        obj = self._sync(transport)

        lib = self._local_tree({NAME: 'old'})
        meta, digests = self._scan(lib)
        index_local = self._cloud_index(
            **{DIR: {NAME: (MTIME, len('old'), 'md5-' + NAME)}})
        with open(os.path.join(self.profile, 'index4.base'), 'w',
                  encoding='utf-8') as fh:
            fh.write(index_local.to_document())
        self._make_pack(transport, {NAME: TEXT})

        # the user edits the file after the scan of the sync
        with open(os.path.join(lib, NAME), 'w', encoding='utf-8') as fh:
            fh.write('mine')

        mode = obj.merge(meta, digests)

        self.assertEqual(mode, STYPE_MERGED)
        with open(os.path.join(lib, NAME), 'r', encoding='utf-8') as fh:
            self.assertEqual(fh.read(), 'mine')

    def test_a_cloud_without_an_index_is_not_format4(self):
        transport = _Transport()
        obj = self._sync(transport)
        self.assertFalse(obj.cloud_has_format4())

    def test_an_unchanged_library_writes_nothing(self):
        # A run that decided nothing keeps the index it already has: writing a
        # new generation and uploading ~170 KB every ten minutes is a cloud
        # write, a transfer and a lock hold for no change at all (box 3, ten
        # days: 1241 index writes, 10 real uploads).
        cloud = self._cloud_index(
            **{DIR: {NAME: (MTIME, len(TEXT), 'md5-' + NAME)}})
        transport = _Transport(text_objects={'index4.base': cloud.to_document()})
        # the pack the index names is in the cloud - otherwise it is
        # missing and has to be uploaded again
        transport.binary['packs/sha1_stub.zip'] = b'pack'
        obj = self._sync(transport)
        lib = self._local_tree({NAME: TEXT})
        meta, digests = self._scan(lib)
        with open(os.path.join(self.profile, 'index4.base'), 'w',
                  encoding='utf-8') as fh:
            fh.write(cloud.to_document())

        mode = obj.merge(meta, digests)

        self.assertEqual(mode, STYPE_NO_SYNC)
        self.assertEqual(transport.uploaded_binary, [],
                         'nothing changed, nothing should be uploaded')
        self.assertNotIn('/index4.base', transport.uploaded_text)

    def test_a_generation_bump_alone_writes_nothing(self):
        # The index is compared by what it names, not by its generation: both
        # boxes bump the generation on every timer run, and that is exactly
        # the write this check removes.
        cloud = self._cloud_index(
            generation=7,
            **{DIR: {NAME: (MTIME, len(TEXT), 'md5-' + NAME)}})
        transport = _Transport(text_objects={'index4.base': cloud.to_document()})
        transport.binary['packs/sha1_stub.zip'] = b'pack'
        obj = self._sync(transport)
        lib = self._local_tree({NAME: TEXT})
        meta, digests = self._scan(lib)
        with open(os.path.join(self.profile, 'index4.base'), 'w',
                  encoding='utf-8') as fh:
            fh.write(cloud.to_document())

        self.assertEqual(obj.merge(meta, digests), STYPE_NO_SYNC)
        self.assertNotIn('/index4.base', transport.uploaded_text)

    def test_the_index_is_not_downloaded_while_its_revision_is_the_same(self):
        # Every run downloaded the 165 KB index.  The remote revision is asked
        # first: the copy this box already holds is read from the profile when
        # the cloud copy did not change.
        cloud = self._cloud_index(
            **{DIR: {NAME: (MTIME, len(TEXT), 'md5-' + NAME)}})
        transport = _Transport(text_objects={'index4.base': cloud.to_document()})
        transport.binary['packs/sha1_stub.zip'] = b'pack'
        obj = self._sync(transport)
        lib = self._local_tree({NAME: TEXT})
        meta, digests = self._scan(lib)
        with open(os.path.join(self.profile, 'index4.base'), 'w',
                  encoding='utf-8') as fh:
            fh.write(cloud.to_document())

        obj.merge(meta, digests)          # first run: the copy is fetched
        self.assertIn('index4.base', transport.get_file_calls)

        transport.get_file_calls.clear()
        obj.merge(meta, digests)          # second run: the same revision
        self.assertNotIn('index4.base', transport.get_file_calls,
                         'the index was downloaded again for no change')

    def test_a_new_revision_downloads_the_index(self):
        cloud = self._cloud_index(
            **{DIR: {NAME: (MTIME, len(TEXT), 'md5-' + NAME)}})
        transport = _Transport(text_objects={'index4.base': cloud.to_document()})
        transport.binary['packs/sha1_stub.zip'] = b'pack'
        obj = self._sync(transport)
        lib = self._local_tree({NAME: TEXT})
        meta, digests = self._scan(lib)
        with open(os.path.join(self.profile, 'index4.base'), 'w',
                  encoding='utf-8') as fh:
            fh.write(cloud.to_document())
        obj.merge(meta, digests)

        transport.revisions['index4.base'] = 'rev-99'   # the other box wrote
        transport.get_file_calls.clear()
        obj.merge(meta, digests)
        self.assertIn('index4.base', transport.get_file_calls)

    def test_a_transport_without_a_revision_still_downloads(self):
        cloud = self._cloud_index(
            **{DIR: {NAME: (MTIME, len(TEXT), 'md5-' + NAME)}})
        transport = _Transport(text_objects={'index4.base': cloud.to_document()})
        transport.binary['packs/sha1_stub.zip'] = b'pack'
        transport.file_revision = None      # an older transport
        obj = self._sync(transport)
        lib = self._local_tree({NAME: TEXT})
        meta, digests = self._scan(lib)
        with open(os.path.join(self.profile, 'index4.base'), 'w',
                  encoding='utf-8') as fh:
            fh.write(cloud.to_document())

        transport.get_file_calls.clear()
        obj.merge(meta, digests)
        self.assertIn('index4.base', transport.get_file_calls)

    def test_a_broken_cached_index_is_downloaded_again(self):
        cloud = self._cloud_index(
            **{DIR: {NAME: (MTIME, len(TEXT), 'md5-' + NAME)}})
        transport = _Transport(text_objects={'index4.base': cloud.to_document()})
        transport.binary['packs/sha1_stub.zip'] = b'pack'
        obj = self._sync(transport)
        lib = self._local_tree({NAME: TEXT})
        meta, digests = self._scan(lib)
        with open(os.path.join(self.profile, 'index4.base'), 'w',
                  encoding='utf-8') as fh:
            fh.write(cloud.to_document())
        obj.merge(meta, digests)
        with open(os.path.join(self.profile, 'index4.cloud'), 'w',
                  encoding='utf-8') as fh:
            fh.write('not a document')

        transport.get_file_calls.clear()
        obj.merge(meta, digests)
        self.assertIn('index4.base', transport.get_file_calls,
                      'a copy that cannot be read costs the download')

    def test_a_commit_remembers_the_index_it_wrote(self):
        # After an upload the cloud holds exactly what this box wrote, so the
        # next run must not download it back.
        cloud = self._cloud_index(
            **{DIR: {NAME: (MTIME, len(TEXT), 'md5-' + NAME)}})
        transport = _Transport(text_objects={'index4.base': cloud.to_document()})
        obj = self._sync(transport)
        lib = self._local_tree({NAME: TEXT})       # a new file: an upload
        meta, digests = self._scan(lib)
        with open(os.path.join(self.profile, 'index4.base'), 'w',
                  encoding='utf-8') as fh:
            fh.write(PackManifest(generation=1).to_document())
        transport.get_file_calls.clear()
        # the cloud names the pack of the directory: without it the run
        # would fetch the pack and stop (nothing is committed then)
        self._make_pack(transport, {NAME: TEXT})

        self.assertEqual(obj.merge(meta, digests), STYPE_MERGED)
        self.assertIn('/index4.base', transport.uploaded_text)

        transport.get_file_calls.clear()
        obj.merge(meta, digests)
        self.assertNotIn('index4.base', transport.get_file_calls,
                         'the index was downloaded right after being written')

    def test_a_directory_without_a_pack_in_the_cloud_is_uploaded_again(self):        # the index names the pack of every directory - when the pack is
        # not there, the other box has nothing to fetch
        cloud = self._cloud_index(
            **{DIR: {NAME: (MTIME, len(TEXT), 'md5-' + NAME)}})
        cloud.set_dir(DIR, 'sha1:absent',
                      {NAME: (MTIME, len(TEXT), 'md5-' + NAME)})
        transport = _Transport(text_objects={'index4.base': cloud.to_document()})
        obj = self._sync(transport)
        lib = self._local_tree({NAME: TEXT})
        meta, digests = self._scan(lib)
        with open(os.path.join(self.profile, 'index4.base'), 'w',
                  encoding='utf-8') as fh:
            fh.write(cloud.to_document())
        # the cloud holds the index, but not the pack it names
        self._make_pack(transport, {NAME: TEXT})

        mode = obj.merge(meta, digests)

        self.assertEqual(mode, STYPE_MERGED)
        self.assertTrue(transport.uploaded_binary,
                        'the missing pack has to be uploaded again')

    # -- a pack that differs only by the cached series link --------------
    PACK = 'tvs.pack'

    @staticmethod
    def _pack_text(slink='', episodes=(('the.rookie.s07e01',
                                        'the.rookie.s07e01'),)):
        """A pack of one season, with or without the cached series link."""
        payload = {
            'episodes': [[original, new_name,
                          'plugin://episode/' + new_name, '1', '']
                         for original, new_name in episodes],
            'folders': [],
            'seq': 0,
            'sources': [['LostFilm * Season: 01', 'plugin://season',
                         '1', 'True', '', str(len(episodes)), 'False', slink]],
        }
        return 'ATL-JSON\t1\tTVS_PACK\t10017\n' + json.dumps(
            payload, ensure_ascii=False)

    def _two_boxes(self, local_pack, cloud_pack, base_pack):
        """The cloud index, the transport and the local tree of both boxes."""
        cloud = self._cloud_index(
            **{DIR: {NAME: (MTIME, len(TEXT), 'md5-' + NAME),
                     self.PACK: (MTIME, len(cloud_pack), 'cloud-pack')}})
        transport = _Transport(text_objects={'index4.base': cloud.to_document()})
        obj = self._sync(transport)
        lib = self._local_tree({NAME: TEXT, self.PACK: local_pack})
        meta, digests = self._scan(lib)
        base = self._cloud_index(
            **{DIR: {NAME: (MTIME, len(TEXT), 'md5-' + NAME),
                     self.PACK: (MTIME, len(base_pack), 'base-pack')}})
        with open(os.path.join(self.profile, 'index4.base'), 'w',
                  encoding='utf-8') as fh:
            fh.write(base.to_document())
        self._make_pack(transport, {NAME: TEXT, self.PACK: cloud_pack})
        return obj, lib, meta, digests, transport

    def test_a_pack_that_differs_only_by_the_series_link_is_not_a_conflict(self):
        # The same show was added on both boxes; the box whose user opened
        # the source first filled the cached link of the series.  The dialog
        # would ask to choose between two identical shows, and the answer
        # would not hold: the next sync reads the same difference again.
        obj, lib, meta, digests, _transport = self._two_boxes(
            local_pack=self._pack_text(slink=''),
            cloud_pack=self._pack_text(slink='plugin://series/the.rookie/'),
            base_pack=self._pack_text(episodes=()))

        mode = obj.merge(meta, digests)

        self.assertEqual(mode, STYPE_MERGED, 'the dialog was asked for nothing')
        with open(os.path.join(lib, self.PACK), encoding='utf-8') as fh:
            self.assertIn('plugin://series/the.rookie/', fh.read(),
                          'the pack that carries the hint was not taken')

    def test_a_pack_that_differs_in_its_records_still_needs_a_person(self):
        # A real disagreement: the other box has an episode this one does not.
        # Nothing may be chosen on the user's behalf here.
        obj, _lib, meta, digests, _transport = self._two_boxes(
            local_pack=self._pack_text(),
            cloud_pack=self._pack_text(
                episodes=(('the.rookie.s07e01', 'the.rookie.s07e01'),
                          ('the.rookie.s07e02', 'the.rookie.s07e02'))),
            base_pack=self._pack_text(episodes=()))

        self.assertEqual(obj.merge(meta, digests), -3,
                         'a real disagreement was resolved without the user')

    def test_the_local_hint_wins_when_the_cloud_has_none(self):
        # the other side of the same rule: the pack of this box carries the
        # hint and the cloud does not - the hint is not thrown away
        obj, _lib, meta, digests, transport = self._two_boxes(
            local_pack=self._pack_text(slink='plugin://series/the.rookie/'),
            cloud_pack=self._pack_text(slink=''),
            base_pack=self._pack_text(episodes=()))

        mode = obj.merge(meta, digests)

        self.assertEqual(mode, STYPE_MERGED)
        self.assertTrue(transport.uploaded_binary,
                        'the pack of this box was not uploaded')

