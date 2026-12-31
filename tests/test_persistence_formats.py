# tests/test_persistence_formats.py
"""Tests for the versioned persistence container."""

from __future__ import annotations

import os
import unittest
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib import common
from resources.lib.constants import (
    TAG_PAR_LIBPLACEHOLDER,
    TAG_PAR_STL_FILE,
    TAG_PAR_TVSPACK_FILE,
)
from resources.lib.models.call import PlayersTable
from resources.lib.models.ctvsobj import CLinkTable, TVS
from resources.lib.persistence import (
    PersistenceFormatError,
    UnsupportedPersistenceVersion,
    decode_document,
    encode_document,
    has_document_header,
)
from resources.lib.services.sync import DbxSync


class PersistenceCodecCase(unittest.TestCase):
    def test_round_trip_preserves_separator_and_control_characters(self):
        payload = {
            'rows': [
                ['left<**LSTSEP**>right', 'line\r\nbreak\\slash'],
                ['|pipe|', 'quote"'],
            ],
        }
        encoded = encode_document('TEST', 1, payload)
        self.assertTrue(has_document_header(encoded))
        self.assertEqual(
            decode_document(encoded, 'TEST', frozenset((1,))),
            (1, payload),
        )

    def test_encoding_is_deterministic_and_header_knows_kind(self):
        first = encode_document('TEST', 1, {'b': 2, 'a': 1})
        second = encode_document('TEST', 1, {'a': 1, 'b': 2})
        self.assertEqual(first, second)
        with self.assertRaises(PersistenceFormatError):
            decode_document(first, 'OTHER', frozenset((1,)))

    def test_current_corruption_never_falls_back_to_legacy(self):
        encoded = encode_document('TEST', 1, {'value': 'ok'})
        broken = encoded[:encoded.index('\n') + 1] + '{bad\n'
        with self.assertRaises(PersistenceFormatError):
            decode_document(broken, 'TEST', frozenset((1,)))

    def test_duplicate_keys_and_nonfinite_numbers_are_rejected(self):
        duplicate = 'ATL-JSON\t1\tTEST\t1\n{"a":1,"a":2}\n'
        with self.assertRaises(PersistenceFormatError):
            decode_document(duplicate, 'TEST', frozenset((1,)))
        with self.assertRaises(PersistenceFormatError):
            decode_document(
                encode_document('TEST', 1, {'value': float('nan')}),
                'TEST', frozenset((1,)),
            )
        with self.assertRaises(PersistenceFormatError):
            decode_document(
                'ATL-JSON\t1\tTEST\t1\n{"value":1e10000}\n',
                'TEST', frozenset((1,)),
            )

    def test_unsupported_version_is_explicit(self):
        encoded = encode_document('TEST', 2, {})
        with self.assertRaises(UnsupportedPersistenceVersion):
            decode_document(encoded, 'TEST', frozenset((1,)))


class PersistenceIntegrationCase(helpers.AddonTestCase):
    def test_tvs_pack_round_trips_arbitrary_field_values(self):
        path = os.path.join(self.profile, 'Show')
        os.makedirs(path, exist_ok=True)
        tvs = TVS(TAG_PAR_TVSPACK_FILE, path)
        marker = '<**LSTSEP**>'
        tvs.append_source('Source', 'plugin://s|' + marker, src_season='S<**SRCSEP**>')
        tvs.append_episode('Original' + marker, 'Show s01e01', 'plugin://e|F', 0, season='01')
        self.assertEqual(tvs.dexport(), 0)
        loaded = TVS(TAG_PAR_TVSPACK_FILE, path, True)
        self.assertEqual(loaded._sources[0]['src_link'], 'plugin://s|' + marker)
        self.assertEqual(loaded._episodes[0]['original_name'], 'Original' + marker)

    def test_raw_and_linktable_use_current_format_for_risky_values(self):
        path = os.path.join(self.profile, 'Show')
        os.makedirs(path, exist_ok=True)
        tvs = TVS(TAG_PAR_TVSPACK_FILE, path)
        marker = '<**EPSSEP**>'
        self.assertEqual(tvs.os_addraw('plugin://s|' + marker, ['ep|F']), 0)
        loaded = TVS(TAG_PAR_TVSPACK_FILE, path, True)
        loaded.os_getraw()
        self.assertEqual(loaded.get_raw_eps_for_link('plugin://s|' + marker), ['ep|F'])

        table = CLinkTable(TAG_PAR_STL_FILE, self.profile, load=False)
        table.add(os.path.join(self.profile, 'A|B'), 'plugin://a|' + marker)
        table.save()
        loaded_table = CLinkTable(TAG_PAR_STL_FILE, self.profile, True)
        self.assertEqual(loaded_table.find('plugin://a|' + marker), os.path.join(self.profile, 'A|B'))



    def test_watchsync_and_libimg_current_documents_round_trip(self):
        obj = object.__new__(DbxSync)
        obj.separator_ws1 = '<**LSTSEP**>'
        obj.separator_ws2 = '<**SRCSEP**>'
        obj.separator_ws3 = '<**PRTSEP**>'
        obj.separator_itm = '<**DBXTM**>'
        obj.separator_rec = '\n'
        obj.inf_f_path = os.path.join(self.profile, 'watchsync')
        # The document carries both facts of a state - the count and the bookmark -
        # so a counted row with a position round-trips unchanged. The delimiter in
        # the name is what this test is about, and it has to survive on both sides.
        records = [
            {'id': 1, 'file': 'Movie|S<**SRCSEP**>',
             'watched': 1, 'position': 0.0, 'total': 0.0, 'ts': 2.0},
            {'id': 2, 'file': 'Movie|T<**SRCSEP**>',
             'watched': 0, 'position': 1200.0, 'total': 3600.0, 'ts': 2.0},
        ]
        with open(obj.inf_f_path, 'w', encoding='utf-8') as stream:
            stream.write(obj._watch_document('1.0', records, []))
        stamp, movies, episodes = obj._get_unpacked(obj.inf_f_path)
        self.assertEqual(stamp, '1.0')
        self.assertEqual(obj._unpack(movies), records)
        self.assertEqual(obj._unpack(episodes), [])

        obj.vbd_lib_img_file_local = os.path.join(self.profile, 'libimg')
        obj.save_lib_img(img=[['A|S<**DBXTM**>', '123']])
        self.assertEqual(obj.load_lib_img(), ['A|S<**DBXTM**><**DBXTM**>123'])

    def test_current_watchsync_requires_nonempty_stamp(self):
        obj = object.__new__(DbxSync)
        path = os.path.join(self.profile, 'watchsync-empty-stamp')
        document = encode_document('WATCHSYNC', 1, {
            'stamp': '', 'movies': [], 'episodes': [],
        })
        with open(path, 'w', encoding='utf-8') as stream:
            stream.write(document)
        with self.assertRaises(PersistenceFormatError):
            obj._get_unpacked(path)

    def test_current_watch_records_skip_partial_rows(self):
        obj = object.__new__(DbxSync)
        obj.separator_ws1 = '<**LSTSEP**>'
        obj.separator_ws2 = '<**SRCSEP**>'
        document = encode_document('WATCH_RECORDS', 1, {'rows': [
            {'id': 1, 'file': 'a', 'watched': 1,
             'position': 0.0, 'total': 10.0, 'ts': 1.0},
            {'id': 2, 'file': 'b'},
        ]})
        # A record this build cannot use is skipped, never fatal.  The legacy
        # branch in the same function has always worked that way; raising here
        # let one partial row abort a whole sync action on a live box.
        self.assertEqual([r['id'] for r in obj._unpack(document)], [1])

    def test_watch_download_bootstraps_when_local_file_is_absent(self):
        class _Remote:
            @staticmethod
            def get_file(remote, local):
                with open(local, 'w', encoding='utf-8') as stream:
                    stream.write('remote-watch-state')

        obj = object.__new__(DbxSync)
        obj.inf_f_path = os.path.join(self.profile, 'watchsync')
        obj.inf_f_path_tmp = obj.inf_f_path + '.tmp'
        obj.inf_dbx = 'LIB/watchsync'
        obj.prog_msgs = ['m'] * 24
        obj.progress = None
        obj.dbx = _Remote()
        obj._calc_progress_steps = mock.Mock()
        obj._set_watched_info = mock.Mock()
        obj._watch_download_force()
        with open(obj.inf_f_path, encoding='utf-8') as stream:
            self.assertEqual(stream.read(), 'remote-watch-state')
        self.assertFalse(os.path.exists(obj.inf_f_path_tmp))

    def test_pttable_current_document_preserves_prefix(self):
        table = PlayersTable()
        table.set_p_type('plugin://a|<**LSTSEP**>', 2)
        self.assertEqual(PlayersTable('plugin://a|<**LSTSEP**>/x').get_p_type(), 2)

    def test_strict_legacy_tvsupd_rejects_malformed_framing(self):
        os.makedirs(common.LIB.lib, exist_ok=True)
        path = os.path.join(common.LIB.lib, 'tvsupd')
        with open(path, 'w', encoding='utf-8') as stream:
            stream.write('legacy-truncated')
        self.assertEqual(common.load_tvs_upd(), ([], []))
        with self.assertRaises(PersistenceFormatError):
            common.load_tvs_upd(strict=True)

    def test_corrupt_current_tvsupd_is_not_silently_emptied(self):
        os.makedirs(common.LIB.lib, exist_ok=True)
        path = os.path.join(common.LIB.lib, 'tvsupd')
        with open(path, 'w', encoding='utf-8') as stream:
            stream.write('ATL-JSON\t1\tTVSUPD\t1\n{"sources": []}\n')
        with self.assertRaises(PersistenceFormatError):
            common.load_tvs_upd()

    def test_zero_backup_retention_removes_every_old_archive(self):
        names = [
            'atl.backup.26-01-01.00-00-00.CN.1.zip',
            'atl.backup.26-01-02.00-00-00.CN.1.zip',
        ]
        with mock.patch.object(common, 'get_all_backups', return_value=names), \
             mock.patch.object(common, 'addon', mock.Mock(BKUPNUM=0, BKUPPATH=self.profile)), \
             mock.patch.object(common.DOS, 'delf', return_value=True) as delete:
            common.remove_old_backups()
        self.assertEqual(delete.call_count, len(names))

    def test_json_backup_transform_preserves_local_path_and_arbitrary_backslash(self):
        local = os.path.join(common.LIB.lib, 'Show\\A|B')
        document = encode_document('TEST', 1, {'path': local, 'url': 'plugin://x\\y'})
        portable = common._portable(document.encode('utf-8'))
        self.assertIn(TAG_PAR_LIBPLACEHOLDER, portable.decode('utf-8'))
        restored = common._restore(portable)
        self.assertEqual(
            decode_document(restored, 'TEST', frozenset((1,)))[1],
            {'path': local, 'url': 'plugin://x\\y'},
        )
