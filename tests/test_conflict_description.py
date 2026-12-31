# tests/test_conflict_description.py
"""A conflict has to be describable - the description is what the dialog shows.

the sync found two conflicts and
described neither of them - "'Format4Sync' object has no attribute '_dir_of'".
`_dir_of` is a method of Format4Decision, not of Format4Sync, so the path that
reports a conflict to the user raised an AttributeError, and the dialog showed
"not described" instead of what each side holds. A box without a baseline cannot
resolve a conflict without knowing the two sides, so the conflict stayed.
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


def _tail(path: str) -> list:
    """The part of the path that says WHICH show the summary was taken for."""
    parts = path.replace('\\', '/').rstrip('/').split('/')
    return parts[-2:]


class ConflictDescriptionCase(helpers.AddonTestCase):

    def _sync(self, tvs_folder: str = 'TV Shows'):
        obj = object.__new__(fmt4.Format4Sync)
        obj.dbx = mock.Mock()
        obj.lib_dir = os.path.join(self.profile, 'LIB')
        obj.profile_dir = self.profile
        obj.template = None
        obj.lib_prefix = 'lib'
        obj.mov_folder = 'Movies'
        obj.tvs_folder = tvs_folder
        obj._current_index = None
        # which show the summary was asked for - the resolution under test
        obj._asked = []
        obj._pack_summary = lambda d: obj._asked.append(d) or 'x'
        return obj

    def test_a_conflict_key_is_described_without_an_attribute_error(self):
        obj = self._sync()
        text = obj.describe_conflict('tvshows/the.ark/tvs.pack')
        self.assertNotIn('not described', text,
                         'the conflict could not be described')
        self.assertIn('local:', text)
        self.assertIn('cloud:', text)

    def test_the_show_of_a_conflict_is_the_directory_of_the_key(self):
        # The key names the pack; the pack belongs to a show. A description
        # taken for the library root (or for the pack file) names nothing.
        obj = self._sync()
        obj.describe_conflict('tvshows/the.ark/tvs.pack')
        self.assertEqual(_tail(obj._asked[0]), ['TV Shows', 'the.ark'],
                         f'the summary was taken for [{obj._asked[0]}]')

    def test_the_show_of_a_conflict_follows_the_folder_of_this_box(self):
        # The index is portable ('tvshows'), the folder of this box is a
        # setting ('Сериалы'): the summary must be read from the show as this
        # box names it, not from a path that does not exist here.
        obj = self._sync(tvs_folder='Сериалы')
        obj.describe_conflict('tvshows/the.ark/tvs.pack')
        self.assertEqual(_tail(obj._asked[0]), ['Сериалы', 'the.ark'],
                         f'the summary was taken for [{obj._asked[0]}]')

    def test_a_key_written_in_the_local_spelling_resolves_to_the_same_show(self):
        obj = self._sync(tvs_folder='Сериалы')
        obj.describe_conflict('Сериалы/the.ark/tvs.pack')
        self.assertEqual(_tail(obj._asked[0]), ['Сериалы', 'the.ark'])

    def test_a_key_without_a_directory_does_not_break_the_description(self):
        obj = self._sync()
        text = obj.describe_conflict('tvs.pack')
        self.assertIn('local:', text)

    def test_the_cloud_side_is_read_when_the_index_holds_a_pack(self):
        obj = self._sync()
        manifest = PackManifest(generation=1)
        manifest.set_dir('tvshows/the.ark', 'sha1:stub', {'a.strm': (1.0, 1, 'aa')})
        obj._current_index = manifest
        obj.describe_conflict('tvshows/the.ark/tvs.pack')
        self.assertTrue(obj.dbx.get_binary.called,
                        'the cloud side of the conflict was not fetched')
        cloud_path, local_path = obj.dbx.get_binary.call_args[0]
        self.assertTrue(cloud_path.startswith('/packs'),
                        'the pack of the cloud was fetched by the wrong path')
        # the pack is a temporary of the transfer: it lands in the profile,
        # not into the library of this box
        self.assertTrue(
            os.path.normpath(local_path).startswith(os.path.normpath(self.profile)),
            f'the pack copy was fetched into [{local_path}]')


if __name__ == '__main__':
    import unittest
    unittest.main()
