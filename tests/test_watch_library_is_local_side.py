# tests/test_watch_library_is_local_side.py
"""What the user marks in the Kodi UI has to reach the other boxes (sync.py).

The watched document is what is shared.  The merge only unions the keys that
are already in the two documents, so a state the library holds and the file
does not - or an episode the library has and the file does not - never entered
the document, was never uploaded, and never reached the other boxes.  Marking
an episode watched in the Kodi UI changes the DB and nothing else, so the scan
has to join the local side of the merge the way the snapshot rebuild already
does: it can add a record and raise a flag, never lower one.
Run with: python tests/run_all.py
"""

from __future__ import annotations

import json
import os
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmc
import resources.lib.services.sync as sync_mod


def _rec(file, watched=0, position=0.0, total=0.0, ts=0.0, id=-1):
    return {'id': id, 'file': file, 'watched': watched,
            'position': position, 'total': total, 'ts': ts}


class _FakeDbx:
    def __init__(self, remote_body=None):
        self.remote_body = remote_body
        self.lock_content = None
        self.sent = []

    def Connect(self):
        return True

    def Disconnect(self):
        pass

    def exists(self, path):
        return False

    def join(self, *args):
        return '/'.join(args)

    def delete(self, path):
        pass

    def get_file(self, remote, local):
        os.makedirs(os.path.dirname(local), exist_ok=True)
        if remote.split('/')[-1] == 'synclock':
            if self.lock_content is None:
                raise IOError('no lock')
            content = self.lock_content
        else:
            content = self.remote_body
        with open(local, 'w', encoding='utf-8') as f:
            f.write(content)

    def send_file(self, local, dbx):
        with open(local, encoding='utf-8') as f:
            content = f.read()
        self.sent.append((local, dbx, content))
        if dbx.split('/')[-1] == 'synclock':
            self.lock_content = content


class LibraryIsLocalSideCase(helpers.AddonTestCase):
    def _make_sync(self):
        canned = '#'.join('m%d' % i for i in range(24))
        with mock.patch.object(sync_mod, 'tl', return_value=canned):
            obj = sync_mod.DbxSync()
        self.set_setting('jsival', '0')
        return obj

    def _local(self, obj, recs):
        """The local document, with the records in the episode part."""
        os.makedirs(os.path.dirname(obj.inf_f_path), exist_ok=True)
        body = obj.separator_ws3.join(['1.0', '', obj._pack(recs)])
        with open(obj.inf_f_path, 'w', encoding='utf-8') as f:
            f.write(body)
        return body

    def _remote(self, obj, fake, recs):
        fake.remote_body = obj.separator_ws3.join(['2.0', '', obj._pack(recs)])

    def _library_episode(self, show, name, playcount, episodeid=1):
        """One row of this box's library, as Kodi answers the scan."""
        self.jsonrpc('VideoLibrary.GetTVShows', json.dumps({
            'jsonrpc': '2.0', 'id': 1, 'result': {'tvshows': [
                {'tvshowid': 10, 'file': 'LIB/TV Shows/' + show}]}}))
        self.jsonrpc('VideoLibrary.GetEpisodes', json.dumps({
            'jsonrpc': '2.0', 'id': 1, 'result': {'episodes': [
                {'episodeid': episodeid,
                 'file': 'LIB/TV Shows/%s/%s' % (show, name),
                 'playcount': playcount,
                 'resume': {'position': 0.0, 'total': 0.0}}]}}))

    def _document(self, obj):
        _info, _mov, tvs = obj._get_unpacked(obj.inf_f_path)
        return obj._unpack(tvs)

    def _uploads(self, fake):
        return [s for s in fake.sent if not s[1].endswith('synclock')]

    def _writes(self):
        return [c for c in xbmc.jsonrpc_calls if 'SetEpisodeDetails' in c]

    def test_an_episode_the_file_does_not_hold_enters_the_document(self):
        obj = self._make_sync()
        fake = _FakeDbx()
        obj.dbx = fake
        # The file knows one show; the library knows another one, marked
        # watched in the UI.  The remote holds only what the file knows.
        other = [_rec('other/other.s01e01.strm', watched=1, ts=100.0)]
        self._local(obj, other)
        self._remote(obj, fake, other)
        self._library_episode('тверская', 'тверская.s01e01.strm', 1)

        code = obj.watch_sync()

        self.assertEqual(code, sync_mod.STYPE_MERGED)
        key = 'тверская/тверская.s01e01.strm'
        marked = [r for r in self._document(obj) if r['file'] == key]
        self.assertEqual(len(marked), 1, 'the UI marking never entered the document')
        self.assertEqual(marked[0]['watched'], 1)
        self.assertTrue(self._uploads(fake), 'the document was not uploaded')

    def test_a_state_the_library_changed_is_written_into_the_document(self):
        obj = self._make_sync()
        fake = _FakeDbx()
        obj.dbx = fake
        recs = [_rec('show/ep.strm', watched=0, ts=0.0)]
        self._local(obj, recs)
        self._remote(obj, fake, recs)
        # The UI marked this episode watched: the DB holds 1, the file still 0.
        self._library_episode('show', 'ep.strm', 1)

        code = obj.watch_sync()

        self.assertEqual(code, sync_mod.STYPE_MERGED)
        self.assertEqual(self._document(obj)[0]['watched'], 1)
        self.assertTrue(self._uploads(fake))
        # Nothing to write: the library already holds the state the document
        # now carries, so the run does not commit the row for nothing.
        self.assertFalse(self._writes())

    def test_the_scan_can_raise_a_flag_but_never_lower_one(self):
        obj = self._make_sync()
        fake = _FakeDbx()
        obj.dbx = fake
        recs = [_rec('show/ep.strm', watched=1, ts=0.0)]
        self._local(obj, recs)
        self._remote(obj, fake, recs)
        # The library lost the flag: the document must keep it and repair the
        # library, not carry the loss to the other boxes.
        self._library_episode('show', 'ep.strm', 0)

        code = obj.watch_sync()

        self.assertEqual(code, sync_mod.STYPE_MERGED)
        self.assertEqual(self._document(obj)[0]['watched'], 1)
        self.assertTrue(self._writes())

    def test_a_run_where_the_library_and_the_document_agree_uploads_nothing(self):
        obj = self._make_sync()
        fake = _FakeDbx()
        obj.dbx = fake
        recs = [_rec('show/ep.strm', watched=1, ts=100.0)]
        self._local(obj, recs)
        self._remote(obj, fake, recs)
        self._library_episode('show', 'ep.strm', 1)

        code = obj.watch_sync()

        self.assertEqual(code, sync_mod.STYPE_NO_SYNC)
        self.assertFalse(self._uploads(fake))
        self.assertFalse(self._writes())

    def test_the_local_file_is_brought_to_the_library_even_when_the_remote_agrees(self):
        """The file is a side of the merge, not only the thing being compared.

        The library holds an episode the file does not, and the other box already
        has it: the merge changes neither side, so nothing is uploaded and the
        library is not touched - but the local file still has to take the record,
        otherwise it stays behind on every run.
        """
        obj = self._make_sync()
        fake = _FakeDbx()
        obj.dbx = fake
        known = [_rec('show/ep.strm', watched=1, ts=100.0)]
        self._local(obj, known)
        self._remote(obj, fake, known + [_rec('show/ep2.strm', watched=1, ts=100.0)])
        self._library_episode('show', 'ep2.strm', 1)

        code = obj.watch_sync()

        self.assertEqual(code, sync_mod.STYPE_MERGED)
        self.assertIn('show/ep2.strm', [r['file'] for r in self._document(obj)])
        self.assertFalse(self._writes())
        self.assertFalse(self._uploads(fake))

    def test_the_document_converges_with_the_library_after_one_run(self):
        """The same run twice: the second one must find nothing to do.

        The document kept Kodi's playcount as it read it (2, 3), while the
        write always puts 1, so the same rows were committed on every run and
        the run never converged.  With the library on the local side the
        document takes the value the library holds.
        """
        obj = self._make_sync()
        fake = _FakeDbx()
        obj.dbx = fake
        recs = [_rec('show/ep.strm', watched=2, ts=0.0)]
        self._local(obj, recs)
        self._remote(obj, fake, recs)
        self._library_episode('show', 'ep.strm', 1)

        code = obj.watch_sync()

        self.assertEqual(code, sync_mod.STYPE_MERGED)
        self.assertEqual(self._document(obj)[0]['watched'], 1)

        # The second run sees the document and the library as one state.
        fake2 = _FakeDbx()
        self._remote(obj, fake2, self._document(obj))
        obj.dbx = fake2
        xbmc.jsonrpc_calls.clear()
        code = obj.watch_sync()
        self.assertEqual(code, sync_mod.STYPE_NO_SYNC)
        self.assertFalse(self._writes())


if __name__ == '__main__':
    import unittest
    unittest.main()
