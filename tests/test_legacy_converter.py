# tests/test_legacy_converter.py
"""A legacy delimiter file is converted to a document on the first read.

The delimiter parsers stay - only what a box wrote before the document writers
can still be read - but the read is no longer a permanent fallback: the file is
written back as the document this build writes, so the delimiter branch is
entered once per file per box. That is what a box updating from 1.16 needs, and
it is also what an old backup member becomes when it is restored.

Conversion is best effort: a failed encode or a failed write leaves the file
exactly as it was and the caller keeps the parsed rows.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import os

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib import common, persistence  # noqa: E402
from resources.lib.constants import (  # noqa: E402
    TAG_PAR_LAACTT,
    TAG_PAR_FSET_FILE,
    TAG_PAR_STL_FILE,
    TAG_PAR_TVSRAWFILE,
    TAG_PAR_TVSPACK_FILE,
    TAG_PAR_TVSPACK_FSEP,
    TAG_PAR_TVSPACK_LSEP,
    TAG_PAR_TVSPACK_PSEP,
    TAG_PAR_TVSUPD_FILE,
    TAG_PAR_TVSPACK_SSEP,
    TAG_PAR_TVSPACK_VERSEP,
)
from resources.lib.kodi.un import LIB  # noqa: E402
from resources.lib.models import call  # noqa: E402
from resources.lib.models.ctvsobj import CLinkTable, TVS  # noqa: E402
from resources.lib.services.sync import DbxSync  # noqa: E402


def _read(path: str) -> str:
    with open(path, encoding='utf-8') as file:
        return file.read()


def _decoded(path: str, kind: str):
    return persistence.decode_document(_read(path), kind, frozenset((1,)))


class ConverterCase(helpers.AddonTestCase):

    def setUp(self) -> None:
        super().setUp()
        os.makedirs(LIB.lib, exist_ok=True)

    def test_helper_writes_the_document_and_keeps_the_rows(self) -> None:
        path = os.path.join(self.profile, 'Show')
        os.makedirs(path, exist_ok=True)
        self.assertTrue(
            common.convert_state('ERAW', 1, {'rows': [['plugin://s', 'ep1']]},
                                 TAG_PAR_TVSRAWFILE, path))
        decoded = _decoded(os.path.join(path, TAG_PAR_TVSRAWFILE), 'ERAW')
        self.assertIsNotNone(decoded)
        self.assertEqual(decoded[1]['rows'], [['plugin://s', 'ep1']])

    def test_helper_does_not_raise_when_the_write_fails(self) -> None:
        # A read that cannot write back still returns the parsed rows: the
        # conversion is a repair, not a requirement.
        self.assertFalse(common.convert_state(
            'ERAW', 1, {'rows': [['plugin://s', 'ep1']]}, '', self.profile))

    def test_helper_refuses_a_payload_that_is_not_json_data(self) -> None:
        path = os.path.join(self.profile, 'Show')
        os.makedirs(path, exist_ok=True)
        self.assertFalse(common.convert_state(
            'ERAW', 1, {'rows': [['plugin://s', float('nan')]]},
            TAG_PAR_TVSRAWFILE, path))
        self.assertFalse(os.path.exists(os.path.join(path, TAG_PAR_TVSRAWFILE)))

    def test_fset_is_converted_on_the_read(self) -> None:
        fset = os.path.join(LIB.lib, TAG_PAR_FSET_FILE)
        oldmov = os.path.join(self.profile, 'oldmov')
        oldtvs = os.path.join(self.profile, 'oldtvs')
        with open(fset, 'w', encoding='utf-8') as file:
            file.write(oldmov + TAG_PAR_TVSPACK_FSEP + oldtvs)
        # now=True rewrites the file anyway; the conversion is what the read
        # branch does, so the read is exercised on its own
        common.check_lib_folders(now=False)
        decoded = _decoded(fset, 'FSET')
        self.assertIsNotNone(decoded)
        self.assertEqual(decoded[1]['movies'], LIB.mov)

    def test_tvsupd_is_converted_on_the_read(self) -> None:
        source = [{
            'name': 'Show', 'path': 'p', 'pack': 'p/tvs.pack',
            'ups': [['Src'], ['plugin://l1']],
        }]
        common.save_tvs_upd(source, [])
        # save_tvs_upd writes a document; write the delimiter form by hand so
        # the read branch is the one being tested
        with open(os.path.join(LIB.lib, TAG_PAR_TVSUPD_FILE), 'w',
                  encoding='utf-8') as file:
            file.write(
                'Show' + TAG_PAR_TVSPACK_FSEP + 'p' + TAG_PAR_TVSPACK_FSEP
                + 'p/tvs.pack' + TAG_PAR_TVSPACK_FSEP
                + 'Src' + TAG_PAR_TVSPACK_SSEP + 'plugin://l1'
                + TAG_PAR_TVSPACK_PSEP + '\n')
        loaded_source, loaded_folder = common.load_tvs_upd()
        self.assertEqual(loaded_source, source)
        decoded = _decoded(os.path.join(LIB.lib, TAG_PAR_TVSUPD_FILE), 'TVSUPD')
        self.assertIsNotNone(decoded)
        self.assertEqual(decoded[1]['sources'],
                         [['Show', 'p', 'p/tvs.pack', [['Src'], ['plugin://l1']]]])

    def test_laactt_is_converted_on_the_read(self) -> None:
        with open(os.path.join(self.profile, TAG_PAR_LAACTT), 'w',
                  encoding='utf-8') as file:
            file.write('30009' + TAG_PAR_TVSPACK_LSEP + '1700000000.5')
        control = common.EmgrControl()
        self.assertEqual(control._laactt_rd(), {30009: '1700000000.5'})
        decoded = _decoded(os.path.join(self.profile, TAG_PAR_LAACTT), 'LAACTT')
        self.assertIsNotNone(decoded)
        self.assertEqual(decoded[1]['actions'], [[30009, '1700000000.5']])

    def test_pttable_is_converted_on_the_read(self) -> None:
        table = call.PlayersTable()
        table.load_table()
        with open(os.path.join(self.profile, 'pttable'), 'w',
                  encoding='utf-8') as file:
            file.write('A' + TAG_PAR_TVSPACK_LSEP + '1')
        table.load_table()
        self.assertEqual(table.p_table, [['A', '1']])
        decoded = _decoded(os.path.join(self.profile, 'pttable'), 'PTTABLE')
        self.assertIsNotNone(decoded)
        self.assertEqual(decoded[1]['rows'], [['A', '1']])

    def test_linktable_is_converted_on_the_read(self) -> None:
        table = CLinkTable(TAG_PAR_STL_FILE, self.profile, load=False)
        with open(os.path.join(self.profile, TAG_PAR_STL_FILE), 'w',
                  encoding='utf-8') as file:
            file.write('A' + TAG_PAR_TVSPACK_LSEP + 'plugin://a')
        table._load_table()
        self.assertEqual(table.find('plugin://a'), 'A')
        decoded = _decoded(os.path.join(self.profile, TAG_PAR_STL_FILE), 'LINKTABLE')
        self.assertIsNotNone(decoded)
        self.assertEqual(decoded[1]['rows'], [['A', 'plugin://a']])

    def test_eraw_is_converted_on_the_read(self) -> None:
        path = os.path.join(self.profile, 'Show')
        os.makedirs(path, exist_ok=True)
        with open(os.path.join(path, TAG_PAR_TVSRAWFILE), 'w',
                  encoding='utf-8') as file:
            file.write('plugin://s' + TAG_PAR_TVSPACK_LSEP + 'ep1')
        tvs = TVS(TAG_PAR_TVSPACK_FILE, path, True)
        tvs.os_getraw()
        self.assertEqual(tvs.get_raw_eps_for_link('plugin://s'), ['ep1'])
        decoded = _decoded(os.path.join(path, TAG_PAR_TVSRAWFILE), 'ERAW')
        self.assertIsNotNone(decoded)
        self.assertEqual(decoded[1]['rows'], [['plugin://s', 'ep1']])

    def test_watchsync_is_converted_on_the_read(self) -> None:
        obj = object.__new__(DbxSync)
        obj.separator_ws1 = '<**LSTSEP**>'
        obj.separator_ws2 = '<**SRCSEP**>'
        obj.separator_ws3 = '<**PRTSEP**>'
        obj.inf_f_path = os.path.join(self.profile, 'watchsync')
        with open(obj.inf_f_path, 'w', encoding='utf-8') as file:
            file.write('1.0' + obj.separator_ws3 + '\n'
                       + '1' + obj.separator_ws1 + 'Movie' + obj.separator_ws1
                       + '1' + obj.separator_ws1 + '0.0' + obj.separator_ws1
                       + '100.0' + obj.separator_ws3 + '\n' + '')
        stamp, movies, episodes = obj._get_unpacked(obj.inf_f_path)
        self.assertEqual(stamp, '1.0')
        self.assertEqual(obj._unpack(movies), [{
            'id': 1, 'file': 'Movie', 'watched': 1, 'position': 0.0,
            'total': 100.0, 'ts': 0.0,
        }])
        decoded = _decoded(obj.inf_f_path, 'WATCHSYNC')
        self.assertIsNotNone(decoded)
        self.assertEqual(decoded[1]['stamp'], '1.0')
        self.assertEqual(decoded[1]['movies'], [{
            'id': 1, 'file': 'Movie', 'watched': 1, 'position': 0.0,
            'total': 100.0, 'ts': 0.0,
        }])

    def test_an_old_pack_is_converted_on_the_read(self) -> None:
        path = os.path.join(self.profile, 'Show')
        os.makedirs(path, exist_ok=True)
        pack = os.path.join(path, TAG_PAR_TVSPACK_FILE)
        with open(pack, 'w', encoding='utf-8') as file:
            file.write(
                '10015' + TAG_PAR_TVSPACK_VERSEP + '\n'
                + 'Show' + TAG_PAR_TVSPACK_LSEP + 'plugin://s'
                + TAG_PAR_TVSPACK_LSEP + '1' + TAG_PAR_TVSPACK_LSEP + 'True'
                + TAG_PAR_TVSPACK_LSEP + '1' + TAG_PAR_TVSPACK_LSEP + '2'
                + TAG_PAR_TVSPACK_LSEP + 'False' + TAG_PAR_TVSPACK_PSEP + '\n'
                + TAG_PAR_TVSPACK_PSEP + '\n'
                + TAG_PAR_TVSPACK_PSEP + '\n'
                + '7')
        tvs = TVS(TAG_PAR_TVSPACK_FILE, path, True)
        self.assertEqual(len(tvs._sources), 1)
        decoded = persistence.decode_document(_read(pack), 'TVS_PACK',
                                              frozenset((10016, 10017)))
        self.assertIsNotNone(decoded, f'pack is not a document: {_read(pack)!r}')
        self.assertEqual(decoded[1]['seq'], 7)
        self.assertEqual(decoded[1]['sources'][0][0], 'Show')

    def test_an_old_backup_member_becomes_a_document_on_restore(self) -> None:
        member = ('A' + TAG_PAR_TVSPACK_LSEP + 'plugin://a'
                  + TAG_PAR_TVSPACK_SSEP)
        restored = common._restore(member.encode('utf-8'), 'linktable')
        decoded = persistence.decode_document(
            restored.decode('utf-8'), 'LINKTABLE', frozenset((1,)))
        self.assertIsNotNone(decoded, f'restored member is not a document: {restored!r}')
        self.assertEqual(decoded[1]['rows'], [['A', 'plugin://a']])

    def test_a_backup_member_without_a_parser_keeps_the_path_transform(self) -> None:
        # A .strm member is not a state file: the placeholder and the separator
        # still have to be resolved, and nothing is invented for it.
        member = '@LIB@/TV Shows/Show/ep1.strm'
        restored = common._restore(member.encode('utf-8'), 'ep1.strm')
        self.assertEqual(restored.decode('utf-8'), member.replace('@LIB@', LIB.lib).replace('/', os.sep))

    def test_a_corrupt_legacy_file_is_left_alone(self) -> None:
        # Nothing was parsed, so there is nothing to write back: a corrupt file
        # must not be replaced by an empty document.
        path = os.path.join(self.profile, 'Show')
        os.makedirs(path, exist_ok=True)
        raw = os.path.join(path, TAG_PAR_TVSRAWFILE)
        with open(raw, 'w', encoding='utf-8') as file:
            file.write('broken row without a separator')
        tvs = TVS(TAG_PAR_TVSPACK_FILE, path, True)
        tvs.os_getraw()
        self.assertEqual(_read(raw), 'broken row without a separator')


if __name__ == '__main__':
    import unittest

    unittest.main()
