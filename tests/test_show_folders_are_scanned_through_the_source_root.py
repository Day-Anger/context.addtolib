# tests/test_show_folders_are_scanned_through_the_source_root.py
"""A show folder is scanned through the source root, not by itself.

the show `ronin` was written
by this addon and the scan looked up every .strm as a show title -
`query=ronin s01e01` - so nothing was added. The same scan of the same folder
afterwards took the show name from the folder name and found it.

Kodi decides which of the two it does from the path row of the folder it is
given (`CVideoDatabase::GetScraperForPath`):

    foundDirectly = (iFound == 1)          # content is set on this very path
    parent_name_root = (iFound == 2)       # for a tvshows source

A show folder normally has no content on itself, so iFound == 2 and the folder
is taken as one show. Content on a path row is written only by the content
dialog, and `DeleteTvShow` does not remove the row, so a folder can keep content
after the show was removed from the library - and then the scan lists the folder
file by file. The root always has content, so its direct children are always
taken as show folders, whatever the folder's own row says.

Run with: python tests/run_all.py
"""

from __future__ import annotations

from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import context_ex
from resources.lib.kodi.un import LIB
from resources.lib.utils import tools


def _obj(background: bool = False) -> context_ex.PlgMain:
    obj = object.__new__(context_ex.PlgMain)
    obj.background = background
    obj.container = None
    obj._scan_pending = []
    return obj


class ScanTargetCase(helpers.AddonTestCase):

    def test_a_show_folder_maps_to_the_source_root(self):
        obj = _obj()
        self.assertEqual(obj._scan_target(LIB.tvs('the.rookie')), LIB.tvsf)

    def test_the_root_itself_maps_to_the_root(self):
        obj = _obj()
        self.assertEqual(obj._scan_target(LIB.tvsf), LIB.tvsf)

    def test_a_movie_is_scanned_as_the_movies_root_it_was_written_to(self):
        # add_mov writes the .strm straight into LIB.mov, so the marked folder is
        # already the source root - nothing to redirect.
        obj = _obj()
        self.assertEqual(obj._scan_target(LIB.mov), LIB.mov)

    def test_a_folder_outside_the_shows_root_is_scanned_as_itself(self):
        obj = _obj()
        self.assertEqual(obj._scan_target(LIB.lib), LIB.lib)

    def test_several_show_folders_written_in_one_run_are_one_scan(self):
        # The scan of the root walks its children and skips the folders whose
        # fast hash did not change, so the written ones are still the only ones
        # it reads - but the scan is asked for once.
        tools.mark_library_write(LIB.tvs('the.rookie'))
        tools.mark_library_write(LIB.tvs('ncis.los.angeles'))
        obj = _obj()
        with mock.patch.object(context_ex.GUI, 'lib_update') as scan:
            obj.lib_update()
        scan.assert_called_once_with(LIB.tvsf)

    def test_a_run_that_wrote_shows_and_a_movie_scans_both_roots(self):
        tools.mark_library_write(LIB.tvs('the.rookie'))
        tools.mark_library_write(LIB.mov)
        obj = _obj()
        with mock.patch.object(context_ex.GUI, 'lib_update') as scan, \
             mock.patch.object(context_ex.GUI, 'refresh'):
            obj.lib_update()
        self.assertEqual(scan.call_args_list, [mock.call(LIB.tvsf), mock.call(LIB.mov)])

    def test_the_flush_scans_the_root_once_for_several_shows(self):
        tools.mark_library_write(LIB.tvs('the.rookie'))
        tools.mark_library_write(LIB.tvs('ronin'))
        obj = _obj(background=True)
        with mock.patch.object(context_ex.GUI, 'lib_update') as scan:
            obj.lib_update()
            scan.assert_not_called()
            self.assertEqual(obj.flush_scans(), 1)
        scan.assert_called_once_with(LIB.tvsf)
