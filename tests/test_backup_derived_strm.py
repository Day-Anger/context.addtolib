# tests/test_backup_derived_strm.py
"""The backup generates the .strm members from the packs, not from the files.

Every show keeps its episodes twice: in `tvs.pack` and in the `.strm` files
the pack was exported to.  The backup read all of them one by one - 65-82 s on
a live Android box for 1835 files, the whole cost of the run.
The pack holds the same bytes, so the members are generated from it; the test
that matters is the last one: the generated member and the member read from
disk are the same.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import os
import zipfile

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.models.ctvsobj as CTVS
import resources.lib.repositories.dos as DOS
from resources.lib.common import _derived_strm_contents, _portable
from resources.lib.constants import (STRM, TAG_PAR_CALLURLTMPL, TAG_PAR_REPFN,
                                     TAG_PAR_TVSPACK_FILE, TAG_TYP_TVS)
from resources.lib.kodi.progress import CProgress
from resources.lib.kodi.un import addon
from resources.lib.repositories.zip import CZIP

PREFIX = TAG_PAR_CALLURLTMPL % (addon.id, TAG_TYP_TVS, TAG_PAR_REPFN)
SHOW = 'probe.show'
EPISODES = (
    ('Probe.S01E01', 'probe.show.s01e01', 'plugin://p/1'),
    ('Probe.S01E02', 'probe.show.s01e02', 'plugin://p/2'),
    ('Probe.S01E03', 'probe.show.s01e03', 'plugin://p/3'),
)


def _make_show(root: str, write_files: bool = True) -> str:
    """A show folder with a real pack and (optionally) its .strm files."""
    folder = os.path.join(root, SHOW)
    os.makedirs(folder, exist_ok=True)
    tvs = CTVS.TVS(TAG_PAR_TVSPACK_FILE, folder)
    tvs.append_source('probe', 'plugin://probe/series', '')
    src_id = tvs.get_src_id('plugin://probe/series')
    for original, new_name, link in EPISODES:
        tvs.append_episode(original, new_name, link, src_id)
        if write_files:
            body = PREFIX % DOS.join(SHOW, new_name + STRM) + link
            with open(os.path.join(folder, new_name + STRM), 'w',
                      encoding='utf-8') as fh:
                fh.write(body)
    if tvs.dexport() == -1:
        raise AssertionError('the pack was not written')
    return folder


class DerivedContentsCase(helpers.AddonTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.root = os.path.join(self.profile, 'LIB')
        os.makedirs(self.root, exist_ok=True)

    def test_every_named_episode_gets_its_body_from_the_pack(self):
        folder = _make_show(self.root)
        derived = _derived_strm_contents(self.root, PREFIX)
        self.assertEqual(len(derived), len(EPISODES))
        for _original, new_name, link in EPISODES:
            full = DOS.join(folder, new_name + STRM)
            self.assertIn(full, derived)
            expected = PREFIX % DOS.join(SHOW, new_name + STRM) + link
            self.assertEqual(derived[full].decode('utf-8'), expected)

    def test_without_a_prefix_the_body_is_the_link(self):
        folder = _make_show(self.root)
        derived = _derived_strm_contents(self.root, '')
        full = DOS.join(folder, EPISODES[0][1] + STRM)
        self.assertEqual(derived[full].decode('utf-8'), 'plugin://p/1')

    def test_a_folder_without_a_pack_is_left_to_the_disk(self):
        plain = os.path.join(self.root, 'plain.show')
        os.makedirs(plain, exist_ok=True)
        with open(os.path.join(plain, 'plain.show.s01e01' + STRM), 'w',
                  encoding='utf-8') as fh:
            fh.write('plugin://x/1')
        self.assertEqual(_derived_strm_contents(self.root, PREFIX), {})

    def test_a_broken_pack_only_costs_the_file_read(self):
        folder = os.path.join(self.root, SHOW)
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, TAG_PAR_TVSPACK_FILE), 'w',
                  encoding='utf-8') as fh:
            fh.write('not a pack at all')
        self.assertEqual(_derived_strm_contents(self.root, PREFIX), {})

    def test_a_missing_root_is_not_an_error(self):
        self.assertEqual(
            _derived_strm_contents(os.path.join(self.profile, 'nowhere'), PREFIX), {})


class ZipContentCase(helpers.AddonTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.root = os.path.join(self.profile, 'LIB')
        os.makedirs(self.root, exist_ok=True)

    def _zip(self, name: str, content_map=None) -> tuple:
        path = os.path.join(self.profile, name)
        progress = CProgress(1, bg=True)
        progress.show('probe')
        archive = CZIP(path)
        try:
            count = archive.zipdir(self.root, progress, 'probe',
                                   template=[STRM, TAG_PAR_TVSPACK_FILE],
                                   transform=_portable,
                                   content_map=content_map)
        finally:
            archive.close()
            del progress
        return path, count

    def test_a_member_with_a_known_body_is_not_read_from_disk(self):
        folder = _make_show(self.root)
        full = DOS.join(folder, EPISODES[0][1] + STRM)
        with open(full, 'w', encoding='utf-8') as fh:
            fh.write('STALE CONTENT ON DISK')
        content_map = {full: b'GENERATED CONTENT'}

        path, count = self._zip('a.zip', content_map)

        with zipfile.ZipFile(path) as archive:
            body = archive.read('%s/%s%s' % (SHOW, EPISODES[0][1], STRM))
        self.assertEqual(body, b'GENERATED CONTENT')
        self.assertGreaterEqual(count, 1)

    def test_the_generated_member_equals_the_member_read_from_disk(self):
        # the property the catalogue actually needs: same bytes either way
        _make_show(self.root)
        derived = _derived_strm_contents(self.root, PREFIX)
        self.assertTrue(derived)

        plain, _count = self._zip('plain.zip')
        served, _count = self._zip('served.zip', derived)

        with zipfile.ZipFile(plain) as left, zipfile.ZipFile(served) as right:
            self.assertEqual(sorted(left.namelist()), sorted(right.namelist()))
            for name in left.namelist():
                self.assertEqual(left.read(name), right.read(name),
                                 'member differs: %s' % name)
