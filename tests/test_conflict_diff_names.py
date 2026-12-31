# tests/test_conflict_diff_names.py
"""A conflict description has to name WHAT differs, not only what is equal.

local: sources=['seasonvar.ru (...) * Season: 03'] episodes=12
    cloud: sources=['seasonvar.ru (...) * Season: 03'] episodes=12

Both lines are identical, so the dialog asks the user to choose without
saying what the choice changes. The disagreement was inside the pack: the
titles of two episodes ([SD/FullHD] against [SD] - 14 bytes of the pack).
The summary of a pack shows the source and the episode count, and those
agree here, so the description has to go down to the records.
Run with: python tests/run_all.py
"""

from __future__ import annotations

import os
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.sync_format4 as fmt4
from resources.lib.repositories.pack import PackManifest


def _ep(name, title, link='link', season='1'):
    return {'original_name': title, 'new_name': name, 'link': link,
            'src_id': 1, 'season': season}


class ConflictDiffCase(helpers.AddonTestCase):

    def _sync(self, local_recs, cloud_recs, summary=('A', 'B')):
        obj = object.__new__(fmt4.Format4Sync)
        obj.dbx = mock.Mock()
        obj.lib_dir = os.path.join(self.profile, 'LIB')
        obj.profile_dir = self.profile
        obj.template = None
        obj.lib_prefix = 'lib'
        obj.mov_folder = 'Movies'
        obj.tvs_folder = 'TV Shows'
        # the cloud side is read through the index: a pack entry makes the
        # description fetch it, the double answers without the transport
        manifest = PackManifest(generation=1)
        manifest.set_dir('tvshows/show', 'sha1:stub', {'tvs.pack': (1.0, 1, 'aa')})
        obj._current_index = manifest
        obj.asked = []
        # the two sides are named by their paths: the show of this box under
        # LIB, the cloud side unpacked into the staging of the profile

        def side(d):
            return 'local' if os.path.normpath(d).startswith(
                os.path.normpath(obj.lib_dir)) else 'cloud'

        def summary_of(d):
            obj.asked.append(('summary', d))
            return summary[0] if side(d) == 'local' else summary[1]

        def records_of(d):
            obj.asked.append(('records', d))
            return local_recs if side(d) == 'local' else cloud_recs

        obj._pack_summary = summary_of
        obj._pack_records = records_of
        return obj

    def test_a_differing_title_is_named(self):
        local = [_ep('show.s03e09', 'Show S03E09 [SD/FullHD]')]
        cloud = [_ep('show.s03e09', 'Show S03E09 [SD]')]
        obj = self._sync(local, cloud)
        with mock.patch.object(fmt4, 'extract_pack', return_value=0):
            text = obj.describe_conflict('tvshows/show/tvs.pack')
        self.assertIn('differs:', text, f'{text}')
        self.assertIn('show.s03e09', text, 'the episode is not named')
        self.assertIn('original_name', text, 'the field is not named')
        self.assertIn('[SD/FullHD]', text)
        self.assertIn('[SD]', text)
        # the summary is still there: the source and the count
        self.assertIn('local:', text)
        self.assertIn('cloud:', text)

    def test_a_record_present_on_one_side_only_is_named(self):
        local = [_ep('show.s03e01', 'E1'), _ep('show.s03e02', 'E2')]
        cloud = [_ep('show.s03e01', 'E1')]
        obj = self._sync(local, cloud)
        with mock.patch.object(fmt4, 'extract_pack', return_value=0):
            text = obj.describe_conflict('tvshows/show/tvs.pack')
        self.assertIn('show.s03e02', text)
        self.assertIn('only on the local', text)

    def test_a_record_missing_locally_is_named_on_the_cloud_side(self):
        local = [_ep('show.s03e01', 'E1')]
        cloud = [_ep('show.s03e01', 'E1'), _ep('show.s03e02', 'E2')]
        obj = self._sync(local, cloud)
        with mock.patch.object(fmt4, 'extract_pack', return_value=0):
            text = obj.describe_conflict('tvshows/show/tvs.pack')
        self.assertIn('show.s03e02', text)
        self.assertIn('only on the cloud', text)

    def test_the_records_agree_and_only_the_order_differs(self):
        # The pack bytes differ when the same records stand in another order,
        # so a conflict can be real while every record agrees. The description
        # has to say that plainly instead of showing two identical lines.
        local = [_ep('a', 'E1'), _ep('b', 'E2')]
        cloud = [_ep('b', 'E2'), _ep('a', 'E1')]
        obj = self._sync(local, cloud)
        with mock.patch.object(fmt4, 'extract_pack', return_value=0):
            text = obj.describe_conflict('tvshows/show/tvs.pack')
        self.assertIn('the order differs', text, f'{text}')

    def test_the_description_stops_at_the_limit_and_counts_the_rest(self):
        local = [_ep(f'show.s03e{i}', f'E{i} x') for i in range(1, 6)]
        cloud = [_ep(f'show.s03e{i}', f'E{i} y') for i in range(1, 6)]
        obj = self._sync(local, cloud)
        with mock.patch.object(fmt4, 'extract_pack', return_value=0):
            text = obj.describe_conflict('tvshows/show/tvs.pack')
        self.assertEqual(fmt4.Format4Sync.DIFF_RECORD_LIMIT, 3)
        self.assertIn('and 2 more', text, f'{text}')
        self.assertNotIn('show.s03e5', text, 'the limit is not held')

    def test_an_unreadable_side_does_not_claim_a_difference(self):
        # Nothing is known about one side - the description must not invent
        # a difference, the user has to see that the side is unreadable.
        obj = self._sync([], [_ep('a', 'E1')])
        with mock.patch.object(fmt4, 'extract_pack', return_value=0):
            text = obj.describe_conflict('tvshows/show/tvs.pack')
        self.assertNotIn('differs', text, f'{text}')
        self.assertIn('local:', text)

    def test_two_equal_sides_do_not_claim_a_difference(self):
        local = [_ep('show.s03e01', 'E1')]
        obj = self._sync(list(local), list(local))
        with mock.patch.object(fmt4, 'extract_pack', return_value=0):
            text = obj.describe_conflict('tvshows/show/tvs.pack')
        self.assertNotIn('differs', text, f'{text}')

    def test_both_sides_are_read_from_the_paths_of_this_box(self):
        # The index is portable, the folder of this box is a setting, and the
        # cloud side is unpacked into the staging of the profile: the records
        # have to be read while the staging still holds them, the description
        # runs after the staging is removed.
        obj = self._sync([], [])
        obj.tvs_folder = 'Сериалы'
        with mock.patch.object(fmt4, 'extract_pack', return_value=0):
            obj.describe_conflict('tvshows/show/tvs.pack')
        paths = [p for kind, p in obj.asked if kind == 'records']
        self.assertEqual(len(paths), 2, f'asked: {obj.asked}')
        tail = [x for x in paths[0].replace('\\', '/').split('/') if x][-2:]
        self.assertEqual(tail, ['Сериалы', 'show'], f'{paths[0]}')
        tail = [x for x in paths[1].replace('\\', '/').split('/') if x][-2:]
        self.assertEqual(tail, ['packstage', 'tvshows_show'], f'{paths[1]}')


if __name__ == '__main__':
    import unittest
    unittest.main()
