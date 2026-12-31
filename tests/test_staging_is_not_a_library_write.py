# tests/test_staging_is_not_a_library_write.py
"""A .strm of the format-4 staging is not a library write.

warning: Process directory '/storage/emulated/0/atl-lib/packstage/tvshows_олдскул'
             does not exist - skipping scan.

The staging is a temporary of the transfer: the run unpacks the pack there,
compares it with the local tree, applies what is needed, and removes it. The mark
it left behind was a scan request for a directory that no longer existed - the show
folder itself was scanned through the source root by the other scan of the same
second.

The mark is what the scan is asked for, so the filter is what tells a library
folder from a temporary.

Run with: python tests/run_all.py
"""

from __future__ import annotations

from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import context_ex
from resources.lib.constants import FWrite
from resources.lib.kodi.un import LIB, addon
from resources.lib.repositories import dos
from resources.lib.utils import tools


def _obj(background: bool = False) -> context_ex.PlgMain:
    obj = object.__new__(context_ex.PlgMain)
    obj.background = background
    obj.container = None
    obj._scan_pending = []
    return obj


def _staging(name: str) -> str:
    """The staging directory of one library directory, as Format4Sync builds it."""
    return dos.join(addon.profile, 'packstage', name)


def _write(dir: str, name: str) -> None:
    dos.mkdirs(dir)
    dos.file(name, dir, 'plugin://plugin.video.tam/?info=x', FWrite)


class StagingIsNotALibraryWriteCase(helpers.AddonTestCase):

    def test_a_strm_written_in_the_staging_is_not_marked(self):
        _write(_staging('tvshows_олдскул'), 'ep01.strm')
        self.assertEqual(tools.library_writes(), [])

    def test_a_strm_deleted_in_the_staging_is_not_marked(self):
        # DOS.remove walks the tree and calls delf on every file, and delf marks
        # a library file that is gone. Removing the staging is what produced the
        # scan request in the log line above.
        staging = _staging('tvshows_олдскул')
        _write(staging, 'ep01.strm')
        dos.remove(staging)
        self.assertEqual(tools.library_writes(), [])

    def test_a_strm_written_in_a_show_folder_is_still_marked(self):
        show = LIB.tvs('the.rookie')
        _write(show, 's01e01.strm')
        self.assertEqual(tools.library_writes(), [show])

    def test_the_flat_movie_folder_is_still_marked(self):
        # add_mov writes .strm flat into the movie folder, so the filter has to
        # hold for the library as a whole, not only for the show folders.
        _write(LIB.mov, 'the.rookie.strm')
        self.assertEqual(tools.library_writes(), [LIB.mov])

    def test_the_staging_write_produces_no_scan_target(self):
        _write(_staging('tvshows_олдскул'), 'ep01.strm')
        obj = _obj()
        with mock.patch.object(context_ex.GUI, 'lib_update') as scan:
            obj.lib_update(LIB.lib)
        scan.assert_not_called()

    def test_a_staging_write_does_not_swallow_the_show_folder_of_the_same_run(self):
        # The run unpacks into the staging and applies into the show folder: the
        # temporary must not be scanned, the applied folder must be.
        _write(_staging('tvshows_олдскул'), 'ep01.strm')
        show = LIB.tvs('олдскул')
        _write(show, 'ep01.strm')
        obj = _obj()
        with mock.patch.object(context_ex.GUI, 'lib_update') as scan:
            obj.lib_update(LIB.lib)
        scan.assert_called_once_with(LIB.tvsf)
