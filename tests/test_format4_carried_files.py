# tests/test_format4_carried_files.py
"""Format 4 carries only the files of the transfer template.

A file the index names and the template does not is not library content.  It
must not be downloaded (the merge would fetch its directory on every run and
never come to rest) and it must not be unpacked (the file would land in the
library and act there - a `tvshow.nfo` makes Kodi skip the full scrape).

a box on r223-r225 wrote 82 `tvshow.nfo` files, they
travelled through the pack of every show, and a refresh on the box that
received them wiped the plots it already had.
"""

from __future__ import annotations

import os
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.sync_format4 as fmt4
from resources.lib.constants import TAG_PAR_DROPBOX_TMPL
from resources.lib.repositories.pack import PackManifest, build_pack

DIR = 'tvshows/the.ark'
STRM = 'the.ark.s03e01.strm'
NFO = 'tvshow.nfo'


def _fp(mtime, size, md5=''):
    return (float(mtime), int(size), md5)


def _index(files=None, pack='sha1:stub'):
    manifest = PackManifest(generation=1)
    manifest.set_dir(DIR, pack, files or {})
    return manifest


class CarriedCase(helpers.AddonTestCase):

    def _sync(self):
        obj = object.__new__(fmt4.Format4Sync)
        obj.dbx = mock.Mock()
        obj.lib_dir = os.path.join(self.profile, 'LIB')
        obj.profile_dir = self.profile
        obj.template = list(TAG_PAR_DROPBOX_TMPL)
        obj.lib_prefix = 'lib'
        obj.stage = None
        obj.step = None
        return obj

    def _local(self, files=None):
        meta = {}
        digests = {}
        for name, fp in (files or {}).items():
            key = 'lib/' + DIR + '/' + name
            meta[key] = (fp[0], fp[1], os.path.join(self.profile, DIR, name))
            if fp[2]:
                digests[key] = fp[2]
        return meta, digests

    def test_a_lone_file_outside_the_template_brings_no_download(self):
        # the cloud index names only the NFO: this box never has it, so an
        # unfiltered merge would fetch that directory on every single run
        obj = self._sync()

        decision = obj.decide({}, {}, None, _index({NFO: _fp(100, 335)}))

        self.assertEqual(decision.download_dirs, set(),
                         'a file outside the template is not a change')
        self.assertEqual(decision.to_download, [])

    def test_a_file_outside_the_template_does_not_disturb_the_merge(self):
        # the same .strm on both sides, plus the NFO in the cloud: the
        # directory is unchanged and nothing moves
        obj = self._sync()
        files = {STRM: _fp(100, 42, 'aa')}
        meta, digests = self._local(files)

        decision = obj.decide(meta, digests, _index(files),
                              _index({STRM: _fp(100, 42, 'aa'),
                                      NFO: _fp(100, 335)}))

        self.assertEqual(decision.upload_dirs, set())
        self.assertEqual(decision.download_dirs, set())
        self.assertEqual(decision.unchanged, 1)

    def test_the_unpacking_does_not_write_a_file_outside_the_template(self):
        # the pack itself carries both members - the extraction takes the
        # one that belongs to the library and leaves the other behind
        obj = self._sync()
        source = os.path.join(self.profile, 'src', 'the.ark')
        os.makedirs(source, exist_ok=True)
        with open(os.path.join(source, STRM), 'w', encoding='utf-8') as handle:
            handle.write('plugin://x//?#strmfile=#a.strm')
        with open(os.path.join(source, NFO), 'w', encoding='utf-8') as handle:
            handle.write('<tvshow><title>x</title></tvshow>')
        pack_file = os.path.join(self.profile, 'sha1_abc.zip')
        self.assertEqual(build_pack(source, pack_file, [STRM, NFO]), 2)

        def _get_binary(_path, dest):
            with open(pack_file, 'rb') as handle:
                data = handle.read()
            with open(dest, 'wb') as handle:
                handle.write(data)

        obj.dbx.get_binary.side_effect = _get_binary
        index = _index({STRM: _fp(100, 33), NFO: _fp(100, 33)}, pack='sha1:abc')

        applied = obj.content_download([DIR], index)

        self.assertEqual(applied, [DIR])
        live = os.path.join(obj.lib_dir, 'TV Shows', 'the.ark')
        self.assertTrue(os.path.exists(os.path.join(live, STRM)))
        self.assertFalse(os.path.exists(os.path.join(live, NFO)),
                         'a pack member outside the template must not land '
                         'in the library')
