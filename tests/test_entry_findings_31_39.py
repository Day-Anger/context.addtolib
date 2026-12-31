# tests/test_entry_findings_31_39.py
"""Regression coverage for entry, rescan, service, and scan-race fixes."""
from __future__ import annotations

import os
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import context_ex
import resources.lib.services.ctx as ctx
import resources.lib.services.srv as srv
import resources.lib.services.sync as sync_mod
from resources.lib.constants import TAG_ERR_INCINPUT, TAG_ERR_OK


class EntryFindingCase(helpers.AddonTestCase):
    def test_failed_checknew_update_keeps_source_queued(self):
        obj = object.__new__(context_ex.PlgMain)
        obj.items = mock.Mock(vid_c_path='plugin://source')
        obj.TVS = mock.Mock()
        obj.TVS.get_raw_link_list.return_value = []
        obj.set_li = mock.Mock()
        obj.back = mock.Mock()
        obj.mnu_tvsu = mock.Mock(return_value=context_ex.TAG_MNU_BACKMAIN)
        obj.use_changer = False
        obj.chkfull = False
        obj.usrc = mock.Mock()
        obj.usrc.remnames = ['source']
        obj.usrc.link = 'plugin://source'
        obj.usrc.name = 'source'
        obj.usrc.isf = False
        obj.usrc.idxs = [1]
        obj.usrc.srccount.return_value = 0
        obj.usrc.frclen = 0
        obj.usrc.getlinkidx.return_value = 0
        obj.usrc.nextsidx.return_value = True
        obj.usrc.isidx = True

        result = obj._mnu_chknew()

        self.assertEqual(result, context_ex.TAG_MNU_BACKMAIN)
        obj.usrc.exclude.assert_not_called()

    def test_full_download_always_refreshes_library(self):
        obj = object.__new__(context_ex.PlgMain)
        obj.use_changer = False
        obj.lockal_changes_now = mock.Mock(return_value=False)
        obj.sync_alred = False
        obj.lib_update = mock.Mock()
        obj.dbx = mock.Mock()
        obj.dbx.sync.return_value = 22
        obj.dbx.last_removed = []
        obj.dbx.last_added = []

        # What the scan is for is the directory the download wrote.  This test
        # pins the rule that a scan is asked for the directory the download
        # wrote, and not for a run that wrote nothing: a scan of an unchanged
        # library finds what the database already knows, so the mark
        # the run leaves behind is what the scan is called for.  The mark is a
        # library write, so the path has to be inside the library.
        from resources.lib.utils import tools
        from resources.lib.kodi.un import LIB
        tools.mark_library_write(LIB.tvs('the.rookie'))

        with mock.patch.object(context_ex, 'errord'):
            result = obj.act_sync()

        self.assertEqual(result, context_ex.TAG_MNU_CANCEL)
        obj.lib_update.assert_called_once_with()

    def test_cancel_new_movie_name_does_not_add(self):
        obj = object.__new__(context_ex.PlgMain)
        obj.items = mock.Mock(vid_curr='Movie')
        with mock.patch.object(context_ex, 'sub_menue', return_value=context_ex.TAG_MNU_NEWNMMOV), \
             mock.patch.object(context_ex.GUI, 'dlg_in', return_value=''), \
             mock.patch.object(context_ex, 'add_mov') as add:
            result = obj.mnu_mov()

        self.assertEqual(result, context_ex.TAG_MNU_BACKMAIN)
        add.assert_not_called()

    def test_rescanfull_does_not_report_success_with_errors(self):
        obj = object.__new__(context_ex.PlgMain)
        obj.re_errors = [[TAG_ERR_INCINPUT, 'show', 'source']]
        obj.TVS = mock.Mock(lib_path='path', lib_name='show')
        obj.set_tvs = mock.Mock()
        obj.set_li = mock.Mock()
        obj.lib_clean = mock.Mock()
        obj.lib_update = mock.Mock()
        obj.use_changer = False
        obj.mnu_rescanalls = mock.Mock()
        obj.mnu_rescanalls.side_effect = lambda **_kwargs: obj.re_errors.append(
            [TAG_ERR_INCINPUT, 'show', 'source'])
        with mock.patch.object(context_ex, 'confirm', return_value=True), \
             mock.patch.object(context_ex, 'get_all_tvs', return_value=(['show'], ['path'])), \
             mock.patch.object(context_ex, 'CProgress'), \
             mock.patch.object(context_ex, 'errord') as report:
            result = obj.mnu_rescanfull()

        self.assertEqual(result, context_ex.TAG_MNU_SRCMAN)
        self.assertFalse(any(call.args and call.args[0] == TAG_ERR_OK for call in report.call_args_list))

    def test_scan_stat_race_is_ignored(self):
        obj = object.__new__(sync_mod.DbxSync)
        obj.separator_itm = '|'
        with mock.patch.object(sync_mod.DOS, 'stat', side_effect=OSError('vanished')):
            self.assertEqual(obj._add_time(['missing.strm']), [])

    def test_plgmain_failure_does_not_delete_foreign_lock(self):
        lock = os.path.join(self.profile, ctx.LOCK_FILE)
        with open(lock, 'w', encoding='utf-8') as stream:
            stream.write('foreign')
        context_ex.PlgMain.last_lock_owned = False
        with mock.patch.object(ctx, 'parsing_arguments', return_value=[30009]), \
             mock.patch.object(context_ex, 'PlgMain', side_effect=RuntimeError('boom')) as plg, \
             mock.patch('deb.addraise'):
            plg.last_lock_owned = False
            ctx.run()
        self.assertTrue(os.path.exists(lock))

    def test_service_exception_resets_running_flag(self):
        self.set_setting('usesrv', True)
        with mock.patch.object(srv.context.PlgMain, 'last_run', True):
            with mock.patch.object(srv.xbmc.Monitor, 'abortRequested', side_effect=RuntimeError('boom')):
                with self.assertRaises(RuntimeError):
                    srv.service()
        self.assertFalse(srv.context.addon.SRVSTATUSV)
