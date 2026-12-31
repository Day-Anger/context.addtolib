# tests/test_common.py
"""Unit tests for resources/lib/common.py (shared helpers)."""

from __future__ import annotations

import os

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib import common, persistence
from resources.lib.constants import (
    Empty,
    TAG_ERR_OK,
    TAG_PAR_FSET_FILE,
    TAG_PAR_STL_FILE,
    TAG_PAR_TVSPACK_FILE,
    TAG_PAR_TVSPACK_FSEP,
)
from resources.lib.kodi.un import LIB
from resources.lib.models import ctvsobj as CTVS


class TestCheckLibFolders(helpers.AddonTestCase):
    def setUp(self):
        super().setUp()
        os.makedirs(LIB.lib, exist_ok=True)  # LIB dir exists in Kodi
    def test_now_writes_fset(self):
        common.check_lib_folders(now=True)
        fset = os.path.join(LIB.lib, TAG_PAR_FSET_FILE)
        self.assertTrue(os.path.exists(fset))
        with open(fset, encoding="utf-8") as f:
            content = f.read()
        decoded = persistence.decode_document(content, 'FSET', frozenset((1,)))
        self.assertIsNotNone(decoded, f'fset is not a document: {content!r}')
        self.assertEqual(decoded[1]['movies'], LIB.mov)
        self.assertEqual(decoded[1]['tvshows'], LIB.tvsf)

    def test_not_now_matching_paths_no_rename(self):
        os.makedirs(LIB.mov, exist_ok=True)
        os.makedirs(LIB.tvsf, exist_ok=True)
        common.check_lib_folders(now=True)
        common.check_lib_folders(now=False)  # same paths → no rename
        self.assertTrue(os.path.exists(LIB.mov))
        self.assertTrue(os.path.exists(LIB.tvsf))

    def test_not_now_renames_old_folders(self):
        oldmov = os.path.join(self.profile, "oldmov")
        oldtvs = os.path.join(self.profile, "oldtvs")
        os.makedirs(oldmov)
        os.makedirs(oldtvs)
        # write fset with the old paths directly
        fset = os.path.join(LIB.lib, TAG_PAR_FSET_FILE)
        os.makedirs(LIB.lib, exist_ok=True)
        with open(fset, "w", encoding="utf-8") as f:
            f.write(oldmov + TAG_PAR_TVSPACK_FSEP + oldtvs)
        common.check_lib_folders(now=False)
        self.assertTrue(os.path.exists(LIB.mov))
        self.assertTrue(os.path.exists(LIB.tvsf))
        self.assertFalse(os.path.exists(oldmov))
        self.assertFalse(os.path.exists(oldtvs))

    def test_not_now_empty_fset_no_crash_no_errors(self):
        # empty/corrupt fset must not raise, must not write _errors_,
        # and must rewrite fset with the current paths
        fset = os.path.join(LIB.lib, TAG_PAR_FSET_FILE)
        os.makedirs(LIB.lib, exist_ok=True)
        with open(fset, "w", encoding="utf-8") as f:
            f.write("")  # 0-byte fset (torn write / first run)
        common.check_lib_folders(now=False)
        with open(fset, encoding="utf-8") as f:
            content = f.read()
        decoded = persistence.decode_document(content, 'FSET', frozenset((1,)))
        self.assertIsNotNone(decoded, f'fset is not a document: {content!r}')
        self.assertEqual(decoded[1]['movies'], LIB.mov)
        self.assertEqual(decoded[1]['tvshows'], LIB.tvsf)
        self.assertFalse(os.path.exists(os.path.join(self.profile, "_errors_")))


class TestGetAllTVS(helpers.AddonTestCase):
    def test_returns_folders_with_pack(self):
        show = os.path.join(LIB.tvsf, "Show")
        other = os.path.join(LIB.tvsf, "Other")
        os.makedirs(show)
        os.makedirs(other)
        with open(os.path.join(show, TAG_PAR_TVSPACK_FILE), "w", encoding="utf-8") as f:
            f.write("x")
        names, paths = common.get_all_tvs()
        self.assertEqual(names, ["Show"])
        self.assertEqual(paths, [show])


class TestTVSupd(helpers.AddonTestCase):
    def setUp(self):
        super().setUp()
        os.makedirs(LIB.lib, exist_ok=True)  # LIB dir exists in Kodi
    def test_save_load_roundtrip(self):
        s_list = [
            {
                "name": "Show",
                "path": "p",
                "pack": "p/tvs.pack",
                "ups": [["a", "b"], ["l1", "l2"]],
            }
        ]
        f_list = [
            {
                "name": "F",
                "path": "fp",
                "pack": "fp/tvs.pack",
                "ups": [["c"], ["l3"]],
            }
        ]
        common.save_tvs_upd(s_list, f_list)
        s2, f2 = common.load_tvs_upd()
        self.assertEqual(s2, s_list)
        self.assertEqual(f2, f_list)

    def test_load_missing_returns_empty(self):
        s2, f2 = common.load_tvs_upd()
        self.assertEqual(s2, [])
        self.assertEqual(f2, [])

    def test_clear_and_flags(self):
        common.save_tvs_upd([], [])
        common.updnow(True)
        self.assertTrue(common.is_gl_up_process())
        self.assertTrue(common.is_upd_now())
        self.assertFalse(common.is_no_gl_up())
        common.clear_tvs_upd()
        self.assertFalse(common.is_gl_up_process())
        self.assertFalse(common.is_upd_now())
        self.assertTrue(common.is_no_gl_up())


class TestEmgrControl(helpers.AddonTestCase):
    def test_set_and_check(self):
        emgr = common.EmgrControl()
        emgr.set_laactt(30009)
        self.assertTrue(emgr.is_emgr_exit(30009, 1000))
        self.assertFalse(emgr.is_emgr_exit(30010, 1000))
        self.assertFalse(emgr.is_emgr_exit(30009, 0))  # period already passed

    def test_no_actions_returns_false(self):
        emgr = common.EmgrControl()
        self.assertFalse(emgr.is_emgr_exit(30009, 1000))

    def test_empty_laactt_file_no_crash(self):
        # Regression: an empty laactt must not ValueError inside
        # the comprehension and kill the service CAction thread.
        with open(os.path.join(self.profile, "laactt"), "w", encoding="utf-8") as f:
            f.write("")
        emgr = common.EmgrControl()
        self.assertEqual(emgr._laactt_rd(), {})

    def test_corrupt_laactt_record_skipped(self):
        with open(os.path.join(self.profile, "laactt"), "w", encoding="utf-8") as f:
            f.write("30009" + common.NewLine + "12345.6")
        emgr = common.EmgrControl()
        # record without the LST separator is skipped, not fatal
        self.assertEqual(emgr._laactt_rd(), {})


class TestRebuildLinkTable(helpers.AddonTestCase):
    def test_rebuild_creates_linktable(self):
        show = os.path.join(LIB.tvsf, "Show")
        os.makedirs(show)
        tvs = CTVS.TVS(TAG_PAR_TVSPACK_FILE, show, False)
        tvs.append_source("Src", "plugin://src")
        tvs.dexport()
        self.assertEqual(common.rebuild_link_table(), TAG_ERR_OK)
        lt = CTVS.CLinkTable(TAG_PAR_STL_FILE, LIB.lib, load=True)
        self.assertEqual(lt.find("plugin://src"), show)


class TestJoinTVSs(helpers.AddonTestCase):
    def test_join_uses_sanitized_name(self):
        # Regression: join_tvs must not create the merged folder
        # from the RAW user input (path-breaking chars possible); it must
        # use the sanitized newFormName.
        show1 = os.path.join(LIB.tvsf, "Show1")
        show2 = os.path.join(LIB.tvsf, "Show2")
        for show in (show1, show2):
            os.makedirs(show)
            tvs = CTVS.TVS(TAG_PAR_TVSPACK_FILE, show, False)
            tvs.append_source("Src", "plugin://src")
            tvs.dexport()
        lt = CTVS.CLinkTable(TAG_PAR_STL_FILE, LIB.lib, load=True)
        err, _name, _path = common.join_tvs(
            [show1, show2], show1, "Мой / Сериал?", lt)
        self.assertEqual(err, TAG_ERR_OK)
        # folder created under the sanitized name, no path-breaking chars
        created = [d for d in os.listdir(LIB.tvsf) if d not in ("Show1", "Show2")]
        self.assertEqual(len(created), 1)
        self.assertNotIn("/", created[0])
        self.assertNotIn("?", created[0])


class TestBackupCleanup(helpers.AddonTestCase):
    def test_backup_error_removes_partial_zip(self):
        # Regression: a mid-archive error must not leave a
        # partial atl.backup.*.CN.zip on disk forever (it then showed up in
        # the restore menu as a bogus BADZIP entry).
        from unittest import mock as _mock
        from resources.lib.repositories import zip as ZIP

        os.makedirs(LIB.lib, exist_ok=True)
        with open(os.path.join(LIB.lib, "movie.strm"), "w", encoding="utf-8") as f:
            f.write("plugin://movie")

        bkup = os.path.join(self.profile, "BKUP")
        os.makedirs(bkup)
        self.set_setting("bkuppath", bkup)

        with _mock.patch.object(ZIP.CZIP, "zipdir",
                                side_effect=RuntimeError("disk full")):
            with _mock.patch("resources.lib.common.CProgress"):
                with _mock.patch("resources.lib.common.remtmp"):
                    with self.assertRaises(RuntimeError):
                        common.backup()

        leftovers = [f for f in os.listdir(bkup) if f.startswith("atl.backup.")]
        self.assertEqual(leftovers, [], "partial CN.zip must be removed")

    def test_backup_empty_library_reports_error(self):
        # Regression: an empty archive must not be reported as
        # success (it must not displace real backups via remove_old_backups)
        from unittest import mock as _mock

        os.makedirs(LIB.lib, exist_ok=True)  # exists but empty
        bkup = os.path.join(self.profile, "BKUP")
        os.makedirs(bkup)
        self.set_setting("bkuppath", bkup)

        with _mock.patch("resources.lib.common.CProgress"), \
             _mock.patch("resources.lib.common.remtmp"), \
             _mock.patch("resources.lib.common.errord") as m_errord:
            common.backup()

        leftovers = [f for f in os.listdir(bkup) if f.startswith("atl.backup.")]
        self.assertEqual(leftovers, [], "empty backup must not be kept")
        m_errord.assert_called_once()


    def test_the_success_message_carries_the_extra_text(self):
        from unittest import mock as _mock
        import xbmcaddon
        from resources.lib.constants import TAG_ERR_OK, TAG_ERR_OK_REMSRC, TAG_TTL_NM

        xbmcaddon._set_localized({TAG_TTL_NM: "Add to %s"})
        with _mock.patch("resources.lib.common.GUI.msg") as m_msg:
            self.assertFalse(common.errord(TAG_ERR_OK, TAG_ERR_OK_REMSRC,
                                           'Show', 'LostFilm * Season: 01'))
        body = m_msg.call_args[0][1]
        self.assertIn('LostFilm * Season: 01', body)

    def test_the_name_goes_into_the_message_itself(self):
        # a message of the form "%s was removed" has to get the name of
        # the object - a bare "Deleted" says nothing about what
        from unittest import mock as _mock
        import xbmcaddon
        from resources.lib.constants import TAG_ERR_OK, TAG_ERR_OK_DELETE, TAG_TTL_NM

        xbmcaddon._set_localized({
            TAG_TTL_NM: "Add to %s",
            TAG_ERR_OK_DELETE: "%s was removed from the library",
        })
        with _mock.patch("resources.lib.common.GUI.msg") as m_msg:
            self.assertFalse(common.errord(TAG_ERR_OK, TAG_ERR_OK_DELETE,
                                           'Show', Empty))
        body = m_msg.call_args[0][1]
        self.assertIn('Show', body)
        self.assertNotIn('%s', body)


class TestSrcMissingReport(helpers.AddonTestCase):
    """The report about a source that answered nothing must reach the user.

    It must not end in the "unknown code" branch of errord() - the tag was
    not handled there, so the dialog never appeared.
    """

    def test_the_report_is_shown(self):
        from unittest import mock as _mock
        import xbmcaddon
        from resources.lib.constants import TAG_ERR_SRCMISSING, TAG_TTL_NM

        xbmcaddon._set_localized({TAG_TTL_NM: "Add to %s"})
        with _mock.patch("resources.lib.common.GUI.dlg_ok") as m_dlg:
            self.assertTrue(common.errord(TAG_ERR_SRCMISSING, Empty,
                                          Empty, 'Show - Source'))
        m_dlg.assert_called_once()

    def test_the_report_carries_the_source_name(self):
        from unittest import mock as _mock
        import xbmcaddon
        from resources.lib.constants import TAG_ERR_SRCMISSING, TAG_TTL_NM

        xbmcaddon._set_localized({TAG_TTL_NM: "Add to %s"})
        with _mock.patch("resources.lib.common.GUI.dlg_ok") as m_dlg:
            common.errord(TAG_ERR_SRCMISSING, Empty, Empty, 'Show - Source')
        body = m_dlg.call_args[0][1]
        self.assertIn('Show - Source', body)


class TestCSRC(helpers.AddonTestCase):
    def _make(self):
        return common.CSRC(["s1", "s2"], ["l1", "l2"], ["f1"], ["fl1"])

    def test_getfrc_getsrc(self):
        c = self._make()
        self.assertEqual(c.getfrc(), (["f1"], ["fl1"]))
        self.assertEqual(c.getsrc(), (["s1", "s2"], ["l1", "l2"]))
        self.assertEqual(c.srccount(), 2)

    def test_isnewsrc_isnewfrc(self):
        c = self._make()
        # known src links are not "new"; unknown links are
        self.assertFalse(c.isnewsrc("l1"))
        self.assertFalse(c.isnewsrc("l2"))
        self.assertTrue(c.isnewsrc("unknown"))
        # frc links are not "new frc"; src links are
        self.assertFalse(c.isnewfrc("fl1"))
        self.assertTrue(c.isnewfrc("l1"))

    def test_nextsidx(self):
        c = self._make()
        self.assertTrue(c.nextsidx())
        self.assertEqual(c.name, "s1")
        self.assertEqual(c.link, "l1")
        self.assertFalse(c.isf)

    def test_clone(self):
        c = self._make()
        cl = c.clone()
        self.assertEqual(cl.getsrc(), (["s1", "s2"], ["l1", "l2"]))
        self.assertEqual(cl.getfrc(), (["f1"], ["fl1"]))
        cl2 = c.clone(nofrc=True)
        self.assertEqual(cl2.getfrc(), ([], []))

    def test_exclude(self):
        c = self._make()
        c.exclude("l1")
        self.assertEqual(c.getsrc(), (["s2"], ["l2"]))

    def test_getidxs(self):
        c = self._make()
        # names = ['f1', 's1', 's2'] → 's2' is at index 2
        self.assertEqual(c.getidxs(["s2"]), [2])

    def test_filtering(self):
        c = self._make()
        c([1])  # keep only idx 1 ('s1'/'l1')
        c.filtering()
        self.assertEqual(c.getsrc(), (["s1"], ["l1"]))
        self.assertEqual(c.getfrc(), ([], []))
