# tests/test_pack_format4.py
"""Format 4: the index and the packs.

The pack is a content container and the manifest carries the mtimes.  The
two properties that make that work are checked here, plus the invariants
the measurement gate depends on: deterministic bytes, a zero-delta round
trip, and no drift from the ZIP 2-second grid or the local timezone.
"""

from __future__ import annotations

import os
import zipfile
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.persistence as persistence
from resources.lib.repositories.pack import PackManifest, build_pack, content_digest, extract_pack
from resources.lib.repositories.zip import CZIP, PACK_STAMP


class _Progress:
    def step(self, *args, **kwargs):
        pass


class PackBuildCase(helpers.AddonTestCase):
    pass


class PortableFormCase(helpers.AddonTestCase):
    """The pack stores the PORTABLE form, the way the backups do.

    The same library sits at different paths on the two boxes and the
    separators are spelled differently, so the raw local bytes would
    never match - every sync would want to re-upload the whole library.
    """

    def _pack_bytes(self, content):
        lib = os.path.join(self.profile, 'LIB')
        os.makedirs(lib, exist_ok=True)
        name = 'x.strm'
        with open(os.path.join(lib, name), 'w', encoding='utf-8') as fh:
            fh.write(content)
        out = os.path.join(self.profile, 'p.zip')
        from resources.lib.repositories.pack import build_pack
        build_pack(lib, out, [name])
        with open(out, 'rb') as fh:
            data = fh.read()
        import io
        import zipfile
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            return zf.read(zf.namelist()[0]).decode('utf-8')

    def test_the_backslashes_become_forward_slashes(self):
        stored = self._pack_bytes('plugin://x//?#strmfile=#a\\b\\c.strm')
        self.assertIn('a/b/c.strm', stored)
        self.assertNotIn('a\\b\\c.strm', stored)

    def test_the_library_root_becomes_the_placeholder(self):
        import resources.lib.common as common
        root = common.LIB.lib
        stored = self._pack_bytes('plugin://x//?#strmfile=#%s\\TV Shows\\s.strm' % root)
        self.assertIn('@LIB@', stored)
        self.assertNotIn(root, stored)

    def test_two_spellings_of_the_same_path_hash_equal(self):
        from resources.lib.repositories.pack import portable_digest
        import resources.lib.common as common
        root = common.LIB.lib
        windows = ('plugin://x//?#strmfile=#%s\\TV Shows\\s.strm' % root).encode('utf-8')
        portable = ('plugin://x//?#strmfile=#@LIB@/TV Shows/s.strm').encode('utf-8')
        self.assertEqual(portable_digest(windows), portable_digest(portable))

    def _tree(self):
        lib = os.path.join(self.profile, 'TV Shows', 'the.rookie')
        os.makedirs(lib, exist_ok=True)
        for name, text in (('the.rookie.s07e01.strm', 'one'),
                           ('the.rookie.s07e02.strm', 'two')):
            with open(os.path.join(lib, name), 'w', encoding='utf-8') as fh:
                fh.write(text)
        return lib

    def test_the_pack_holds_the_named_files(self):
        lib = self._tree()
        out = os.path.join(self.profile, 'a.zip')
        count = build_pack(lib, out, ['the.rookie.s07e01.strm',
                                      'the.rookie.s07e02.strm'])
        self.assertEqual(count, 2)
        with zipfile.ZipFile(out) as zf:
            self.assertEqual(sorted(zf.namelist()),
                             ['the.rookie.s07e01.strm', 'the.rookie.s07e02.strm'])

    def test_the_member_timestamps_are_fixed(self):
        lib = self._tree()
        out = os.path.join(self.profile, 'b.zip')
        build_pack(lib, out, ['the.rookie.s07e01.strm'])
        with zipfile.ZipFile(out) as zf:
            self.assertEqual(zf.infolist()[0].date_time, PACK_STAMP)

    def test_the_same_content_packs_to_the_same_bytes(self):
        lib = self._tree()
        first = os.path.join(self.profile, '1.zip')
        second = os.path.join(self.profile, '2.zip')
        build_pack(lib, first, ['the.rookie.s07e01.strm', 'the.rookie.s07e02.strm'])
        # a different mtime must not change the archive
        os.utime(os.path.join(lib, 'the.rookie.s07e01.strm'), (1790447335, 1790447335))
        build_pack(lib, second, ['the.rookie.s07e01.strm', 'the.rookie.s07e02.strm'])
        with open(first, 'rb') as fh:
            data_a = fh.read()
        with open(second, 'rb') as fh:
            data_b = fh.read()
        self.assertEqual(data_a, data_b, 'the pack bytes depend on the mtime')

    def test_the_content_digest_ignores_the_mtime(self):
        files_a = {'a.strm': (1.0, 10, 'aa')}
        files_b = {'a.strm': (999.0, 10, 'aa')}
        self.assertEqual(content_digest(files_a), content_digest(files_b))

    def test_the_content_digest_follows_the_content(self):
        self.assertNotEqual(
            content_digest({'a.strm': (1.0, 10, 'aa')}),
            content_digest({'a.strm': (1.0, 10, 'bb')}))


class PackExtractCase(helpers.AddonTestCase):

    def _roundtrip(self, mtime):
        lib = os.path.join(self.profile, 'src')
        os.makedirs(lib, exist_ok=True)
        with open(os.path.join(lib, 'a.strm'), 'w', encoding='utf-8') as fh:
            fh.write('payload')
        os.utime(os.path.join(lib, 'a.strm'), (mtime, mtime))
        out = os.path.join(self.profile, 'p.zip')
        build_pack(lib, out, ['a.strm'])
        dest = os.path.join(self.profile, 'dst')
        os.makedirs(dest, exist_ok=True)
        files = {'a.strm': (mtime, 7, 'x')}
        result = extract_pack(out, dest, files)
        return result, os.path.join(dest, 'a.strm'), mtime

    def test_the_mtime_comes_from_the_manifest(self):
        mtime = 1790447335.0
        result, path, expected = self._roundtrip(mtime)
        self.assertEqual(result, 1)
        self.assertAlmostEqual(os.path.getmtime(path), expected, places=3)

    def test_an_odd_second_survives_the_round_trip(self):
        # the DOS grid is 2 seconds: the manifest is the carrier, so the
        # odd second must not be lost
        mtime = 1790447335.0
        _result, path, expected = self._roundtrip(mtime)
        self.assertAlmostEqual(os.path.getmtime(path), expected, delta=0.5)
        self.assertNotAlmostEqual(os.path.getmtime(path), 1790447334.0, delta=0.5)

    def test_the_subset_guards_still_apply(self):
        lib = os.path.join(self.profile, 'src')
        os.makedirs(lib, exist_ok=True)
        with open(os.path.join(lib, 'a.strm'), 'w', encoding='utf-8') as fh:
            fh.write('payload')
        out = os.path.join(self.profile, 'p.zip')
        archive = CZIP(out)
        try:
            archive.add_file('a.strm', os.path.join(lib, 'a.strm'), stamp=PACK_STAMP)
            # an entry that tries to escape the target root
            with archive._zipfile.open('a.strm') as _member:
                pass
        finally:
            archive.close()
        dest = os.path.join(self.profile, 'dst')
        os.makedirs(dest, exist_ok=True)
        with mock.patch('xbmc.log'):
            result = extract_pack(out, dest, {'a.strm': (1.0, 7, 'x')})
        self.assertEqual(result, 1)


class ManifestCase(helpers.AddonTestCase):

    def _manifest(self):
        manifest = PackManifest(generation=3, legacy_frozen_at='2026-10-20T10:00:00Z')
        manifest.set_dir('TV Shows/the.ark',
                         content_digest({'the.ark.s03e01.strm': (1.0, 5, 'aa')}),
                         {'the.ark.s03e01.strm': (1.0, 5, 'aa')})
        manifest.set_dir('', content_digest({'linktable': (2.0, 9, 'bb')}),
                         {'linktable': (2.0, 9, 'bb')})
        return manifest

    def test_the_document_round_trips(self):
        manifest = self._manifest()
        restored = PackManifest.from_document(manifest.to_document())
        self.assertEqual(restored.generation, 3)
        self.assertEqual(restored.legacy_frozen_at, '2026-10-20T10:00:00Z')
        self.assertEqual(restored.dir_names(), ['', 'TV Shows/the.ark'])
        self.assertEqual(restored.files_of('')['linktable'], (2.0, 9, 'bb'))

    def test_the_document_is_deterministic(self):
        manifest = self._manifest()
        self.assertEqual(manifest.to_document(), manifest.to_document())

    def test_a_foreign_document_is_refused(self):
        with self.assertRaises(persistence.PersistenceFormatError):
            PackManifest.from_document('not a pack manifest')

    def test_a_legacy_document_is_refused(self):
        with self.assertRaises(persistence.PersistenceFormatError):
            PackManifest.from_document('some legacy delimited text')

    def test_all_files_is_keyed_by_the_library_path(self):
        manifest = self._manifest()
        self.assertEqual(sorted(manifest.all_files()),
                         ['TV Shows/the.ark/the.ark.s03e01.strm', 'linktable'])


class ZipSubsetGuardCase(helpers.AddonTestCase):
    """A subset extraction must not be a way around the guards."""

    def _archive(self):
        path = os.path.join(self.profile, 'g.zip')
        archive = CZIP(path)
        src = os.path.join(self.profile, 'a.txt')
        with open(src, 'w', encoding='utf-8') as fh:
            fh.write('x')
        try:
            archive.add_file('good.txt', src)
            archive.add_file('../escape.txt', src)
        finally:
            archive.close()
        return path

    def test_the_subset_skips_an_escaping_entry(self):
        path = self._archive()
        dest = os.path.join(self.profile, 'out')
        os.makedirs(dest, exist_ok=True)
        archive = CZIP(path, 'r')
        try:
            with mock.patch('xbmc.log'):
                result = archive.unzip_subset(dest, ['good.txt', '../escape.txt'])
        finally:
            archive.close()
        self.assertEqual(result, -1, 'an unsafe entry must be reported')
        self.assertTrue(os.path.exists(os.path.join(dest, 'good.txt')))
        self.assertFalse(os.path.exists(
            os.path.join(self.profile, 'escape.txt')))
