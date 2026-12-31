# tests/test_scan_only_what_was_written.py
"""A scan runs only for a folder this run wrote, and once per folder.

the shadow run scanned the same show folder
twice for one source - `mnu_rawadd` scanned it after writing, `_mnu_chknew`
scanned it again right after him with nothing written in between - and the scan
was asked for the TV Shows root, 1550 files on that box, although the run wrote
one show folder of about 20 files.

The mark is what tells the two calls apart: the call that wrote the folder took
the mark, the call that only asked to scan an unchanged folder found none.

Run with: python tests/run_all.py
"""

from __future__ import annotations

from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import context_ex
from resources.lib.kodi.un import LIB
from resources.lib.repositories import dos
from resources.lib.utils import tools


def _obj(background: bool = False) -> context_ex.PlgMain:
    obj = object.__new__(context_ex.PlgMain)
    obj.background = background
    obj.container = None
    obj._scan_pending = []
    return obj


class ScanOnlyWhatWasWrittenCase(helpers.AddonTestCase):

    def test_a_folder_that_was_not_written_is_not_scanned(self):
        obj = _obj()
        with mock.patch.object(context_ex.GUI, 'lib_update') as scan:
            obj.lib_update(LIB.tvs('the.rookie'))
        scan.assert_not_called()

    def test_a_written_show_folder_is_scanned_through_the_source_root(self):
        # The scan is asked for the folder this run wrote, and the target is the
        # source root: a show folder is taken as a show only when it is a child
        # of a path with content, so the root is the path that decides the title.
        show = LIB.tvs('the.rookie')
        tools.mark_library_write(show)
        obj = _obj()
        with mock.patch.object(context_ex.GUI, 'lib_update') as scan:
            obj.lib_update(LIB.tvsf)
        scan.assert_called_once_with(LIB.tvsf)

    def test_the_same_folder_is_not_scanned_twice_without_a_write(self):
        # mnu_rawadd scanned the show folder after writing it, _mnu_chknew
        # scanned the same folder again - that is the second scan of the pair.
        show = LIB.tvs('the.rookie')
        tools.mark_library_write(show)
        obj = _obj()
        with mock.patch.object(context_ex.GUI, 'lib_update') as scan:
            obj.lib_update(path=show)
            obj.lib_update(path=show)
        scan.assert_called_once_with(LIB.tvsf)

    def test_a_folder_written_twice_is_scanned_twice(self):
        # Two sources of one show each brought episodes: the second write has to
        # be scanned, otherwise its episodes never get a record.
        show = LIB.tvs('the.rookie')
        obj = _obj()
        with mock.patch.object(context_ex.GUI, 'lib_update') as scan:
            tools.mark_library_write(show)
            obj.lib_update(path=show)
            tools.mark_library_write(show)
            obj.lib_update(path=show)
        self.assertEqual(scan.call_args_list,
                         [mock.call(LIB.tvsf), mock.call(LIB.tvsf)])

    def test_an_explicit_update_library_scans_even_when_nothing_was_written(self):
        # The menu item is the user asking for the library itself, not for a
        # folder this run wrote - it has to scan whatever the state is.
        obj = _obj()
        with mock.patch.object(context_ex.GUI, 'lib_update') as scan, \
             mock.patch.object(context_ex.GUI, 'refresh'):
            obj.lib_update()
        scan.assert_called_once_with(LIB.lib)

    def test_a_background_run_defers_its_scans_to_the_flush(self):
        show = LIB.tvs('the.rookie')
        tools.mark_library_write(show)
        tools.mark_library_write(LIB.mov)
        obj = _obj(background=True)
        with mock.patch.object(context_ex.GUI, 'lib_update') as scan:
            obj.lib_update()
            scan.assert_not_called()
            self.assertEqual(obj.flush_scans(), 2)
        self.assertEqual(scan.call_args_list, [mock.call(LIB.tvsf), mock.call(LIB.mov)])

    def test_the_flush_scans_a_folder_once_even_when_it_was_written_twice(self):
        show = LIB.tvs('the.rookie')
        obj = _obj(background=True)
        with mock.patch.object(context_ex.GUI, 'lib_update') as scan:
            tools.mark_library_write(show)
            obj.lib_update(LIB.tvsf)
            tools.mark_library_write(show)
            obj.lib_update(LIB.tvsf)
            obj.flush_scans()
        scan.assert_called_once_with(LIB.tvsf)


class LibraryWriteMarksCase(helpers.AddonTestCase):

    def test_writing_a_strm_marks_its_folder(self):
        show = LIB.tvs('the.rookie')
        dos.mkdirs(show)
        dos.file('the.rookie.s01e01.strm', show, 'plugin://test')
        self.assertEqual(tools.library_writes(), [show])

    def test_removing_a_strm_marks_its_folder(self):
        show = LIB.tvs('the.rookie')
        dos.mkdirs(show)
        dos.file('the.rookie.s01e01.strm', show, 'plugin://test')
        tools.clear_library_writes()
        dos.delf(dos.join(show, 'the.rookie.s01e01.strm'))
        self.assertEqual(tools.library_writes(), [show])

    def test_a_write_that_is_not_a_library_file_marks_nothing(self):
        # The pack, the raw list and the tokens are profile state: a scan has
        # nothing to find in them.
        show = LIB.tvs('the.rookie')
        dos.mkdirs(show)
        dos.file('tvs.pack', show, 'x')
        self.assertEqual(tools.library_writes(), [])

    def test_a_failed_write_marks_nothing(self):
        show = LIB.tvs('the.rookie')
        dos.mkdirs(show)
        self.assertEqual(dos.file('', show, 'plugin://test'), -1)
        self.assertEqual(tools.library_writes(), [])

    def test_renaming_a_strm_marks_both_sides(self):
        # The record of the old name is gone from the disk and the new name has
        # no record until something scans it - rename_tvs renames the files of a
        # show and then asks for the scan.
        show = LIB.tvs('the.rookie')
        dos.mkdirs(show)
        old = dos.join(show, 'the.rookie.s01e01.strm')
        dos.file('the.rookie.s01e01.strm', show, 'plugin://test')
        tools.clear_library_writes()
        new = dos.join(show, 'the.rookie.s01e02.strm')
        dos.rename(old, new)
        self.assertEqual(tools.library_writes(), [show])

    def test_the_marks_of_a_previous_run_are_not_this_runs_work(self):
        tools.mark_library_write(LIB.tvs('the.rookie'))
        tools.clear_library_writes()
        self.assertEqual(tools.library_writes(), [])

    def test_take_consumes_only_the_marks_under_the_asked_folder(self):
        first = LIB.tvs('the.rookie')
        other = LIB.mov
        tools.mark_library_write(first)
        tools.mark_library_write(other)
        taken = tools.take_library_writes(LIB.tvsf)
        self.assertEqual(taken, [first])
        self.assertEqual(tools.library_writes(), [other])
