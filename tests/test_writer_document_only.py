# tests/test_writer_document_only.py
"""The writers emit only the document; the readers still read what is old.

the profile and the library of that
box are documents (WATCHSYNC, LIBIMG, LINKTABLE, LAACTT, TVS_PACK 10017), but
`fset` is still delimiter text - `...Movies<**FRCSEP**>...TV Shows` - and the
backup of 20:38:37 holds the same delimiter form. The writer produced it: the
document was emitted only when a folder name contained a separator, and
`Movies` / `TV Shows` never do.

The writer now always emits the document, so a box converts its own file on the
next run. The delimiter reader stays for what was written before it - an old
backup member is restored exactly as it was written.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import os

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib import common, persistence  # noqa: E402
from resources.lib.constants import (  # noqa: E402
    TAG_PAR_FSET_FILE,
    TAG_PAR_TVSRAWFILE,
    TAG_PAR_TVSPACK_FILE,
    TAG_PAR_TVSPACK_FSEP,
    TAG_PAR_TVSPACK_LSEP,
)
from resources.lib.kodi.un import LIB  # noqa: E402
from resources.lib.models.ctvsobj import TVS  # noqa: E402


def _read(path: str) -> str:
    with open(path, encoding='utf-8') as file:
        return file.read()


class DocumentOnlyWriterCase(helpers.AddonTestCase):

    def setUp(self) -> None:
        super().setUp()
        os.makedirs(LIB.lib, exist_ok=True)

    def test_fset_is_a_document_without_a_marker_in_the_names(self) -> None:
        common.check_lib_folders(now=True)
        content = _read(os.path.join(LIB.lib, TAG_PAR_FSET_FILE))
        decoded = persistence.decode_document(content, 'FSET', frozenset((1,)))
        self.assertIsNotNone(decoded, f'fset: {content!r}')
        self.assertEqual(decoded[1]['movies'], LIB.mov)
        self.assertEqual(decoded[1]['tvshows'], LIB.tvsf)

    def test_eraw_is_a_document_without_a_marker_in_the_values(self) -> None:
        path = os.path.join(self.profile, 'Show')
        os.makedirs(path, exist_ok=True)
        tvs = TVS(TAG_PAR_TVSPACK_FILE, path)
        self.assertEqual(tvs.os_addraw('plugin://s', ['ep1', 'ep2']), 0)
        content = _read(os.path.join(path, TAG_PAR_TVSRAWFILE))
        decoded = persistence.decode_document(content, 'ERAW', frozenset((1,)))
        self.assertIsNotNone(decoded, f'eraw: {content!r}')
        self.assertEqual(decoded[1]['rows'], [['plugin://s', 'ep1'],
                                              ['plugin://s', 'ep2']])

    def test_an_old_delimiter_fset_is_still_read(self) -> None:
        # the reader stays: a box that has not run yet keeps its old file
        fset = os.path.join(LIB.lib, TAG_PAR_FSET_FILE)
        oldmov = os.path.join(self.profile, 'oldmov')
        oldtvs = os.path.join(self.profile, 'oldtvs')
        os.makedirs(oldmov, exist_ok=True)
        os.makedirs(oldtvs, exist_ok=True)
        with open(fset, 'w', encoding='utf-8') as file:
            file.write(oldmov + TAG_PAR_TVSPACK_FSEP + oldtvs)
        common.check_lib_folders(now=False)
        self.assertTrue(os.path.exists(LIB.mov))
        self.assertFalse(os.path.exists(oldmov))
        # and the rewrite of the file is a document
        rewrite = _read(fset)
        decoded = persistence.decode_document(rewrite, 'FSET', frozenset((1,)))
        self.assertIsNotNone(decoded, f'not a document: {rewrite!r}')

    def test_an_old_delimiter_eraw_is_still_read(self) -> None:
        path = os.path.join(self.profile, 'Show')
        os.makedirs(path, exist_ok=True)
        with open(os.path.join(path, TAG_PAR_TVSRAWFILE), 'w',
                  encoding='utf-8') as file:
            file.write('plugin://s' + TAG_PAR_TVSPACK_LSEP + 'ep1')
        tvs = TVS(TAG_PAR_TVSPACK_FILE, path, True)
        tvs.os_getraw()
        self.assertEqual(tvs.get_raw_eps_for_link('plugin://s'), ['ep1'])


if __name__ == '__main__':
    import unittest

    unittest.main()
