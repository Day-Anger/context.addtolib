"""The name of a source carries no name of the show.

The sources of a show are listed in the menu of that show, so the name
of the show is noise there - only the difference between the provider
folder and the name of the show tells the sources of one show apart (the
dub of the same season).
"""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, 'tests')
sys.path.insert(0, '.')
import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.common as common
import resources.lib.models.ctvsobj as CTVS
from resources.lib.constants import TAG_PAR_TVSPACK_FILE


class SourceNameCase(helpers.AddonTestCase):

    def _add(self, show_name, folder_name):
        path = os.path.join(self.profile, 'LIB', 'TV Shows', show_name)
        os.makedirs(path, exist_ok=True)
        tvs = CTVS.TVS(TAG_PAR_TVSPACK_FILE, path, False)
        tvs.lib_name = show_name
        items = SimpleNamespace(
            vid_list_items=[['Episode', 'plugin://episode']],
            vid_c_path='plugin://source',
            # the folder the provider shows - the name of the provider
            vid_c_name='LostFilm',
            # the name of the item the listing starts with
            vid_folder_name_def=folder_name,
            vid_path=path,
            vid_is_folder=True,
            vid_fol_count=1,
        )
        with mock.patch.object(common, 'call'):
            common.add_tvs(items, tvs, 'prefix')
        return tvs

    def test_the_name_of_the_show_is_cut_off(self):
        # the name of the folder as the addon keeps it - the dots would
        # be taken for an extension
        tvs = self._add('9-1-1.lone.star', '9-1-1: lone star.s04e01')
        self.assertEqual(tvs._sources[0]['src_name'], 'LostFilm * Season: 04')

    def test_the_dub_stays_as_the_discriminator(self):
        tvs = self._add('9-1-1.lone.star', '9-1-1: lone star HDRezka.s04e01')
        self.assertEqual(tvs._sources[0]['src_name'],
                         'LostFilm (hdrezka) * Season: 04')

    def test_adding_a_source_reads_the_provider_once(self):
        # `VidItems(dir_path)` already read the listing; the second read of
        # the same path was a second provider invoke that only fed a log line
        # (a Pi 3 pays seconds for each invoke)
        path = os.path.join(self.profile, 'LIB', 'TV Shows', 'show')
        os.makedirs(path, exist_ok=True)
        tvs = CTVS.TVS(TAG_PAR_TVSPACK_FILE, path, False)
        tvs.lib_name = 'show'
        items = SimpleNamespace(
            vid_list_items=[['Episode', 'plugin://episode']],
            vid_list_items_raw=[['Episode', 'plugin://episode']],
            vid_c_path='plugin://source',
            vid_c_name='LostFilm',
            vid_folder_name_def='LostFilm * Season: 01',
            vid_path=path,
            vid_is_folder=True,
            vid_fol_count=1,
        )
        with mock.patch.object(common, 'call'), \
                mock.patch('resources.lib.models.li2_.get_jsp') as read:
            common.add_tvs(items, tvs, 'prefix')
        self.assertFalse(read.called,
                         'the provider listing was read a second time')


if __name__ == '__main__':
    unittest.main()
