# tests/test_read_only_add.py
"""A run that meets a busy library browses and queues its adds.

The guard protects the pack and the `.strm` files of the library.  A manual
run that cannot take it opens read-only: the menu works, an add is written
to the queue, and the applier performs it later under the guard.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import os
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import context_ex
from resources.lib.constants import (
    TAG_ERR_BROKENLINK, TAG_ERR_LISTEMPTY, TAG_ERR_OK, TAG_MNU_DELETE, TAG_MNU_JOIN,
    TAG_MNU_MOV, TAG_MNU_REMSRC, TAG_MNU_RESCAN, TAG_MNU_SRCMAN,
    TAG_MNU_TVSREN, TAG_MNU_TVS, TAG_MNU_VIDLIBU, TAG_MNU_VIDLIBCLN,
)
from resources.lib.kodi.un import LIB
from resources.lib.services import pending_tasks


class ReadOnlyCase(helpers.AddonTestCase):

    def _run(self):
        obj = object.__new__(context_ex.PlgMain)
        obj.background = False
        obj.read_only = True
        obj.is_movie = False
        obj.path = ''
        obj.is_found = False
        obj.link_table = mock.Mock(add=mock.Mock(return_value=0))
        obj.lib_update = mock.Mock()
        obj.use_changer = False
        obj._scan_pending = []
        return obj

    def test_browsing_and_queued_work_are_allowed(self):
        for tag in (TAG_MNU_MOV, TAG_MNU_TVS, TAG_MNU_RESCAN,
                    TAG_MNU_VIDLIBU, TAG_MNU_VIDLIBCLN, TAG_MNU_SRCMAN):
            self.assertIn(tag, context_ex._READONLY_TAGS)
        for tag in (TAG_MNU_DELETE, TAG_MNU_TVSREN, TAG_MNU_REMSRC,
                    TAG_MNU_JOIN):
            self.assertNotIn(tag, context_ex._READONLY_TAGS)

    def test_a_library_update_is_queued_once(self):
        obj = self._run()

        with mock.patch.object(context_ex, 'errord') as error:
            obj.mnu_vidlibu()
            obj.mnu_vidlibu()

        error.assert_called()
        rows = pending_tasks.entries()
        self.assertEqual(len(rows), 1, 'two taps on "update" are one update')
        self.assertEqual(rows[0]['kind'], 'update')

    def test_a_clean_is_queued_after_the_confirmation(self):
        obj = self._run()

        with mock.patch.object(context_ex.GUI, 'dlg_yn', return_value=True), \
                mock.patch.object(context_ex, 'errord'):
            obj.mnu_vidlibcln()

        rows = pending_tasks.entries()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['kind'], 'clean')

    def test_a_clean_is_not_queued_without_the_confirmation(self):
        obj = self._run()

        with mock.patch.object(context_ex.GUI, 'dlg_yn', return_value=False):
            obj.mnu_vidlibcln()

        self.assertEqual(pending_tasks.entries(), [])

    def test_a_show_rescan_is_queued(self):
        obj = self._run()
        obj.items = mock.Mock(vid_c_path='plugin://probe/season',
                              vid_c_name='Probe')
        obj.TVS = mock.Mock(lib_path=os.path.join(LIB.tvsf, 'probe'),
                            lib_name='Probe')
        obj.src = mock.Mock()
        obj.src.getlinkname.return_value = 'Probe'

        with mock.patch.object(context_ex, 'confirm', return_value=True), \
                mock.patch.object(context_ex, 'errord'):
            obj.mnu_rescan()

        rows = pending_tasks.entries()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['kind'], 'scan')
        self.assertEqual(rows[0]['link'], 'plugin://probe/season')

    def test_a_movie_added_in_read_only_is_queued(self):
        obj = self._run()
        obj.items = mock.Mock(vid_link='plugin://movie', vid_curr='A Movie')

        with mock.patch.object(context_ex, 'sub_menue',
                               return_value=context_ex.TAG_MNU_DEFNMMOV), \
                mock.patch.object(context_ex, 'errord') as error:
            obj.mnu_mov()

        error.assert_called_once_with(TAG_ERR_OK, context_ex.TAG_ERR_OK_QUEUED)
        rows = pending_tasks.entries()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['kind'], 'mov')
        self.assertEqual(rows[0]['link'], 'plugin://movie')
        self.assertEqual(rows[0]['current'], 'A Movie')

    def test_a_show_added_in_read_only_is_queued(self):
        obj = self._run()
        obj.items = mock.Mock(vid_c_path='plugin://probe/season',
                              vid_c_name='Probe')
        obj.TVS = mock.Mock(lib_path=os.path.join(LIB.tvsf, 'probe'),
                            lib_name='Probe', seq=0)
        obj.is_found = False

        obj.set_tvs = mock.Mock()
        with mock.patch.object(context_ex, 'sub_menue',
                               side_effect=[context_ex.TAG_MNU_ADDEXIST,
                                            obj.TVS.lib_path]), \
                mock.patch.object(context_ex, 'get_all_tvs',
                                  return_value=(['Probe'], [obj.TVS.lib_path])), \
                mock.patch.object(context_ex, 'errord') as error:
            obj.mnu_tvs()

        rows = pending_tasks.entries()
        self.assertEqual(len(rows), 1, 'the add must be queued, not written')
        self.assertEqual(rows[0]['kind'], 'tvs')
        self.assertEqual(rows[0]['link'], 'plugin://probe/season')
        self.assertEqual(rows[0]['folder'], obj.TVS.lib_path)
        self.assertFalse(os.path.exists(os.path.join(LIB.tvsf, 'probe', 'probe.s01e01.strm')))
        self.assertTrue(any(call.args[0] == TAG_ERR_OK for call in error.call_args_list))

    def test_the_applier_writes_a_queued_movie(self):
        obj = self._run()
        code = obj._apply_one({'kind': 'mov', 'link': 'plugin://movie',
                               'current': 'A Movie', 'new_name': ''})

        self.assertEqual(code, TAG_ERR_OK)
        written = os.path.join(LIB.mov, 'a.movie.strm')
        self.assertTrue(os.path.exists(written))
        with open(written, encoding='utf-8') as stream:
            # CALLURL prefixes the body; the link must be the one asked for
            self.assertTrue(stream.read().endswith('plugin://movie'))
        obj.lib_update.assert_called_once_with(path=LIB.mov)

    def test_the_applier_reports_a_show_whose_provider_answers_nothing(self):
        obj = self._run()
        # no JSON-RPC listing is registered: the provider answers nothing
        code = obj._apply_one({'kind': 'tvs', 'link': 'plugin://probe/season',
                               'folder': os.path.join(LIB.tvsf, 'probe'),
                               'c_name': 'Probe'})

        self.assertEqual(code, TAG_ERR_LISTEMPTY)
        obj.link_table.add.assert_not_called()

    def test_an_unknown_kind_is_not_silently_skipped(self):
        obj = self._run()
        self.assertNotEqual(obj._apply_one({'kind': 'nonsense'}), TAG_ERR_OK)

    def test_a_queued_rescan_never_pops_a_dialog(self):
        # the provider answered with fewer episodes than the pack holds: a
        # user run asks about the broken link, a queued one must not
        tvs = mock.Mock()
        tvs.get_eps_names_and_links_forsrc.return_value = (['a', 'b'], [])
        tvs.get_src_name_by_link.return_value = 'Probe'
        items = mock.Mock(vid_c_path='plugin://probe', vid_list_items=[['a', 'link']])

        with mock.patch.object(context_ex.GUI, 'dlg_yn') as dialog:
            code = context_ex.rescan_src(items, tvs, '', ask=False)

        dialog.assert_not_called()
        self.assertEqual(code, TAG_ERR_BROKENLINK)
