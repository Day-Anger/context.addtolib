# tests/test_ctvsobj.py
"""Unit tests for resources/lib/models/ctvsobj.py (TVS / CLinkTable)."""

from __future__ import annotations

import os
from types import SimpleNamespace
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib.constants import Empty, TAG_PAR_TVSPACK_FILE
from resources.lib.models import ctvsobj as CTVS
from resources.lib.models.ctvsobj import CLinkTable, TVS


class TestSeriesLinkSearch(helpers.AddonTestCase):
    """The series link is found by the shape of the listing.

    The provider is not known to the addon, so the seasons are
    recognised by their shape: an item of a season list belongs to the
    same series as the container.
    """

    class _Jsp:
        def __init__(self, links, folders=True):
            self.count = len(links)
            self.itm_list = [{'file': link,
                              'filetype': 'folder' if folders else 'file'}
                             for link in links]

    def _patch(self, listings):
        """listings: link -> (items, items_are_folders)"""
        def _get_jsp(link, src_name):
            if link not in listings:
                raise KeyError(link)
            items, folders = listings[link]
            return self._Jsp(items, folders)
        return mock.patch(
            'resources.lib.models.li2_.get_jsp', side_effect=_get_jsp)

    def test_a_lostfilm_season_is_not_a_series(self):
        # the season listing holds the episodes - they are files
        listings = {
            'plugin://p/?id=X&mode=select_part&param=CODE': (
                ['plugin://p/?mode=play_part&id=X&param=CODE01'], False),
        }
        with self._patch(listings):
            self.assertFalse(CTVS.is_season_listing(
                'plugin://p/?id=X&mode=select_part&param=CODE'))

    def test_a_lostfilm_series_holds_its_seasons(self):
        listings = {
            'plugin://p/?id=X&mode=select_part': (
                ['plugin://p/?id=X&mode=select_part&param=CODE1',
                 'plugin://p/?id=X&mode=select_part&param=CODE2'], True),
        }
        with self._patch(listings):
            self.assertTrue(CTVS.is_season_listing(
                'plugin://p/?id=X&mode=select_part'))
            self.assertEqual(
                CTVS.find_series_link(
                    'plugin://p/?id=X&mode=select_part&param=CODE'),
                'plugin://p/?id=X&mode=select_part')

    def test_a_filmix_season_is_not_a_series(self):
        # the episodes live in another path - /play/ instead of /episodes/
        listings = {
            'plugin://p/serials/x/episodes/?atl=1&s=1&t=ori': (
                ['plugin://p/serials/x/play/?s=1&e=1&t=ori&strm=1'], False),
        }
        with self._patch(listings):
            self.assertFalse(CTVS.is_season_listing(
                'plugin://p/serials/x/episodes/?atl=1&s=1&t=ori'))

    def test_a_filmix_series_holds_its_seasons(self):
        listings = {
            'plugin://p/serials/x/': (
                ['plugin://p/serials/x/episodes/?atl=1&s=1&t=ori'], True),
            'plugin://p/serials/x/episodes/?atl=1&s=1&t=ori': (
                ['plugin://p/serials/x/play/?s=1&e=1&t=ori&strm=1'], False),
        }
        with self._patch(listings):
            self.assertTrue(CTVS.is_season_listing('plugin://p/serials/x/'))
            self.assertEqual(
                CTVS.find_series_link(
                    'plugin://p/serials/x/episodes/?atl=1&s=1&t=ori'),
                'plugin://p/serials/x/')

    def test_a_known_listing_is_not_asked_twice(self):
        # the caller read the link already (the probe of "open source"): the
        # first candidate must not be a second provider invoke
        link = 'plugin://p/?id=X&mode=select_part&param=CODE'
        known = self._Jsp(['plugin://p/?mode=play_part&id=X&param=CODE01'], False)
        known.link = link
        asked = []

        def _get_jsp(candidate, src_name):
            asked.append(candidate)
            raise KeyError(candidate)

        with mock.patch('resources.lib.models.li2_.get_jsp', side_effect=_get_jsp):
            CTVS.find_series_link(link, known)

        self.assertNotIn(link, asked,
                         'the listing the caller held was asked again')

    def test_an_unknown_layout_yields_nothing(self):
        # nothing found - the caller keeps the season link
        listings = {
            'plugin://p/serials/x/episodes/': (
                ['plugin://p/serials/x/episodes/?s=2&t=ori'], True),
        }
        with self._patch(listings):
            self.assertEqual(
                CTVS.find_series_link('plugin://p/serials/x/episodes/?s=2&t=ori'),
                Empty)

    def test_the_season_without_parameters_is_not_the_series(self):
        # the listing of "/serials/x/episodes/" holds the episodes of the
        # season - it is not the series, and the search must not take it
        listings = {
            'plugin://p/serials/x/episodes/': (
                ['plugin://p/serials/x/episodes/?s=1&t=ori'], True),
            'plugin://p/serials/x/': (
                ['plugin://p/serials/x/episodes/?s=1&t=ori'], True),
        }
        with self._patch(listings):
            self.assertEqual(
                CTVS.find_series_link(
                    'plugin://p/serials/x/episodes/?s=2&t=ori'),
                'plugin://p/serials/x/')


class TestTVS(helpers.AddonTestCase):
    def _make_tvs(self, path=None):
        path = path or os.path.join(self.profile, "LIB", "TV Shows", "Show")
        return TVS(TAG_PAR_TVSPACK_FILE, path, False)

    def test_append_source_dedup(self):
        tvs = self._make_tvs()
        id1 = tvs.append_source("Src", "plugin://src")
        id2 = tvs.append_source("Src2", "plugin://src")
        self.assertEqual(id1, id2)
        self.assertEqual(len(tvs._sources), 1)

    def test_get_src_id_assigns_sequential(self):
        tvs = self._make_tvs()
        self.assertEqual(tvs.get_src_id("a"), 1)
        tvs.append_source("A", "a")
        self.assertEqual(tvs.get_src_id("b"), 2)

    def test_append_episode_dedup_and_count(self):
        tvs = self._make_tvs()
        src_id = tvs.append_source("Src", "plugin://src")
        tvs.append_episode("Ep1", "Show s01e01", "plugin://e1", src_id, season="01")
        tvs.append_episode("Ep1", "Show s01e01", "plugin://e1", src_id, season="01")
        self.assertEqual(tvs.get_eps_count(), 1)
        self.assertEqual(tvs.get_eps_names_and_links(), {"Show s01e01": "plugin://e1"})

    def test_remove_episode(self):
        tvs = self._make_tvs()
        src_id = tvs.append_source("Src", "plugin://src")
        tvs.append_episode("Ep1", "Show s01e01", "plugin://e1", src_id, season="01")
        tvs.remove_episode(src_id, "Show s01e01")
        self.assertEqual(tvs.get_eps_count(), 0)

    def test_ren_eps(self):
        tvs = self._make_tvs()
        src_id = tvs.append_source("Src", "plugin://src")
        tvs.append_episode("Ep1", "Show s01e01", "plugin://e1", src_id, season="01")
        tvs.ren_eps(src_id, "Show s01e01", "Show s01e02")
        self.assertEqual(tvs.get_eps_names_and_links(), {"Show s01e02": "plugin://e1"})

    def test_set_upd(self):
        tvs = self._make_tvs()
        tvs.append_source("A", "a")
        tvs.append_source("B", "b")
        tvs.set_upd([], ["A"])
        self.assertTrue(tvs._sources[0]["src_upd"])
        self.assertFalse(tvs._sources[1]["src_upd"])

    def test_join_tvs_merges(self):
        main = self._make_tvs()
        other = self._make_tvs(os.path.join(self.profile, "LIB", "TV Shows", "Other"))
        src_id = other.append_source("Src", "plugin://src")
        other.append_episode("Ep1", "Other s01e01", "plugin://e1", src_id, season="01")
        main.join_tvs(other)
        self.assertEqual(main.get_eps_count(), 1)
        self.assertEqual(main.get_eps_names_and_links(), {"Other s01e01": "plugin://e1"})

    def test_join_tvs_keeps_season_and_folmode(self):
        # Regression: join must not drop per-episode season and
        # source folmode/numb - multiseason detection and folder-mode
        # sources broke for the merged show.
        main = self._make_tvs()
        other = self._make_tvs(os.path.join(self.profile, "LIB", "TV Shows", "Other"))
        src_id = other.append_source("Src", "plugin://src", src_folmode=True, src_numb=5)
        other.append_episode("Ep1", "Other s01e01", "plugin://e1", src_id, season="02")
        main.join_tvs(other)
        self.assertEqual(main._episodes[0]["season"], "02")
        self.assertTrue(main._sources[0]["src_folmode"])
        # src_numb is preserved and incremented by the joined episode
        self.assertGreaterEqual(main._sources[0]["src_numb"], 5)

    def test_dimport_corrupt_pack_degrades_not_crashes(self):
        # Regression: a truncated/corrupt tvs.pack must not
        # crash plgMain init on every start (menu unreachable); it
        # degrades to a fresh state.
        path = os.path.join(self.profile, "LIB", "TV Shows", "Show")
        os.makedirs(path)
        with open(os.path.join(path, TAG_PAR_TVSPACK_FILE), "w", encoding="utf-8") as f:
            f.write("10015<sep>broken-data-without-parts")  # malformed
        tvs = TVS(TAG_PAR_TVSPACK_FILE, path, Import=True)
        self.assertEqual(tvs.get_eps_count(), 0)
        self.assertEqual(tvs._sources, [])

    def test_linktable_corrupt_degrades_not_crashes(self):
        # Regression: same for a corrupt linktable.
        with open(os.path.join(self.profile, "linktable"), "w", encoding="utf-8") as f:
            f.write("only-one-field")  # split into 2 fails
        lt = CLinkTable("linktable", self.profile, load=True)
        self.assertEqual(lt._table, [])

    def test_a_source_is_asked_once_per_check(self):
        # the check reads the listing to count the episodes; the identity
        # test of "duplicate source items" reused to read the same link a
        # second time - a second provider invoke, seconds on a Pi 3
        path = os.path.join(self.profile, "LIB", "TV Shows", "Show")
        os.makedirs(path)
        tvs = self._make_tvs(path)
        tvs.append_source("Src", "plugin://src")
        asked = []

        class _Jsp:
            count = 2
            link = "plugin://src"
            itm_list = [{'file': 'plugin://e1', 'filetype': 'file'},
                        {'file': 'plugin://e2', 'filetype': 'file'}]

        def _get_jsp(link, src_name):
            asked.append(link)
            return _Jsp()

        with mock.patch('resources.lib.models.li2_.get_jsp', side_effect=_get_jsp):
            tvs.check_new_eps(globp=mock.MagicMock())

        self.assertEqual(asked.count("plugin://src"), 1,
                         'the source listing was read twice in one check')

    def test_check_new_eps_folder_metric_dirs_plus_files(self):
        # Regression: the stored baseline counts dirs+files
        # (vidFolCount); the live check must not count files only - a folder
        # source with season subfolders never detected new episodes.
        path = os.path.join(self.profile, "LIB", "TV Shows", "Show")
        os.makedirs(path)
        tvs = self._make_tvs(path)
        # baseline: 1 dir + 2 files = 3 items
        src_dir = os.path.join(self.profile, "src")
        os.makedirs(os.path.join(src_dir, "Season 1"))
        for n in ("e1.strm", "e2.strm"):
            with open(os.path.join(src_dir, n), "w", encoding="utf-8") as f:
                f.write("x")
        tvs.append_fsource("Src", src_dir, 3)  # baseline = 3 (dirs+files)
        # new file appears -> 4 items (dirs+files), but only 3 files
        with open(os.path.join(src_dir, "e3.strm"), "w", encoding="utf-8") as f:
            f.write("x")
        from unittest import mock as _mock
        names, links, frc_names, frc_links = tvs.check_new_eps(globp=_mock.MagicMock())
        self.assertIn("Src", frc_names)

    def test_dexport_dimport_roundtrip(self):
        path = os.path.join(self.profile, "LIB", "TV Shows", "Show")
        os.makedirs(path)  # the folder exists in Kodi (created by os_create)
        tvs = self._make_tvs(path)
        src_id = tvs.append_source("Src", "plugin://src")
        tvs.append_episode("Ep1", "Show s01e01", "plugin://e1", src_id, season="01")
        tvs.dexport()
        self.assertTrue(os.path.exists(os.path.join(path, TAG_PAR_TVSPACK_FILE)))
        loaded = TVS(TAG_PAR_TVSPACK_FILE, path, Import=True)
        self.assertEqual(loaded.get_eps_count(), 1)
        self.assertEqual(loaded.get_eps_names_and_links(), {"Show s01e01": "plugin://e1"})
        self.assertEqual(loaded.get_names_and_links()[0], ["Src"])

    def test_the_series_link_survives_the_roundtrip(self):
        path = os.path.join(self.profile, "LIB", "TV Shows", "Show")
        os.makedirs(path)
        tvs = self._make_tvs(path)
        tvs.append_source(
            "Src", "plugin://src/serials/x/episodes/?s=2&t=ori",
            src_slink="plugin://src/serials/x/")
        tvs.dexport()
        loaded = TVS(TAG_PAR_TVSPACK_FILE, path, Import=True)
        self.assertEqual(
            loaded.get_series_link("plugin://src/serials/x/episodes/?s=2&t=ori"),
            "plugin://src/serials/x/")

    def test_a_pack_without_the_series_link_is_still_read(self):
        # the packs written before the field existed have seven columns
        path = os.path.join(self.profile, "LIB", "TV Shows", "Show")
        os.makedirs(path)
        tvs = self._make_tvs(path)
        tvs.append_source("Src", "plugin://src")
        tvs.dexport()
        packed = os.path.join(path, TAG_PAR_TVSPACK_FILE)
        with open(packed, encoding="utf-8") as fh:
            text = fh.read()
        # drop the last column of the source row
        text = text.replace(
            '["Src","plugin://src","1","True","","0","False",""]',
            '["Src","plugin://src","1","True","","0","False"]')
        with open(packed, "w", encoding="utf-8") as fh:
            fh.write(text)
        loaded = TVS(TAG_PAR_TVSPACK_FILE, path, Import=True)
        self.assertEqual(loaded.get_names_and_links()[0], ["Src"])
        self.assertEqual(
            loaded.get_series_link("plugin://src"), Empty)

    def test_join_tvs_carries_the_series_link(self):
        path = os.path.join(self.profile, "LIB", "TV Shows", "Show")
        os.makedirs(path)
        tvs = self._make_tvs(path)
        other = self._make_tvs(path)
        other.append_source(
            "Src", "plugin://src/serials/x/episodes/?s=2&t=ori",
            src_slink="plugin://src/serials/x/")
        tvs.join_tvs(other)
        self.assertEqual(
            tvs.get_series_link("plugin://src/serials/x/episodes/?s=2&t=ori"),
            "plugin://src/serials/x/")

    def test_set_series_link_is_written_once(self):
        tvs = self._make_tvs()
        tvs.append_source("Src", "plugin://src")
        self.assertTrue(tvs.set_series_link("plugin://src", "plugin://series/"))
        self.assertFalse(tvs.set_series_link("plugin://src", "plugin://series/"))
        self.assertEqual(
            tvs.get_series_link("plugin://src"), "plugin://series/")


    def test_os_rename(self):
        path = os.path.join(self.profile, "LIB", "TV Shows", "Show")
        os.makedirs(path)
        tvs = self._make_tvs(path)
        tvs.os_rename("Renamed")
        self.assertEqual(tvs.lib_name, "Renamed")
        self.assertTrue(
            os.path.exists(os.path.join(self.profile, "LIB", "TV Shows", "Renamed"))
        )
        self.assertFalse(os.path.exists(path))

    def test_os_clear_and_delete(self):
        path = os.path.join(self.profile, "LIB", "TV Shows", "Show")
        os.makedirs(path)
        with open(os.path.join(path, "f.txt"), "w", encoding="utf-8") as f:
            f.write("x")
        tvs = self._make_tvs(path)
        tvs.os_clear()
        self.assertTrue(os.path.exists(path))
        self.assertEqual(os.listdir(path), [])
        tvs.os_delete()
        self.assertFalse(os.path.exists(path))

    def test_os_remove_eps(self):
        path = os.path.join(self.profile, "LIB", "TV Shows", "Show")
        tvs = self._make_tvs(path)
        src_id = tvs.append_source("Src", "plugin://src")
        tvs.append_episode("Ep1", "Show s01e01", "plugin://e1", src_id, season="01")
        tvs.os_create("plugin://%s")
        self.assertTrue(os.path.exists(os.path.join(path, "Show s01e01.strm")))
        tvs.os_remove_eps(src_id, "Show s01e01")
        self.assertFalse(os.path.exists(os.path.join(path, "Show s01e01.strm")))
        self.assertEqual(tvs.get_eps_count(), 0)

    def test_os_addraw_getraw_roundtrip(self):
        path = os.path.join(self.profile, "LIB", "TV Shows", "Show")
        os.makedirs(path)  # the folder exists in Kodi (created by os_create)
        tvs = self._make_tvs(path)
        tvs.os_addraw("plugin://src", ["e1", "e2"])
        tvs2 = self._make_tvs(path)
        tvs2.os_getraw()
        self.assertEqual(tvs2.get_raw_eps(), ["e1", "e2"])

    def test_os_addraw_reloads_existing_raw_when_list_empty(self):
        # os_addraw must reload the existing raw file when
        # _rawlist was never loaded (mnu_rawadd without rescan, mnu_advadd
        # paths) - otherwise old entries are silently dropped.
        path = os.path.join(self.profile, "LIB", "TV Shows", "Show")
        os.makedirs(path)
        tvs1 = self._make_tvs(path)
        tvs1.os_addraw("plugin://src1", ["e1"])

        tvs2 = self._make_tvs(path)  # fresh TVS: _rawlist empty, file exists
        tvs2.os_addraw("plugin://src2", ["e2"])

        tvs3 = self._make_tvs(path)
        tvs3.os_getraw()
        self.assertEqual(tvs3.get_raw_eps(), ["e1", "e2"])


class TestEmptySourceCase(helpers.AddonTestCase):
    """A source that answers nothing is reported - not marked, not skipped.

    The provider may have dropped the series, or it may be unreachable
    right now; the user is told, and the next check asks again.
    """

    def _tvs(self):
        path = os.path.join(self.profile, 'LIB', 'TV Shows', 'Show')
        os.makedirs(path, exist_ok=True)
        tvs = TVS(TAG_PAR_TVSPACK_FILE, path, False)
        src_id = tvs.append_source('LostFilm () * Season: 01',
                                   'plugin://provider/season')
        tvs.append_episode('Ep1', 'Show s01e01', 'plugin://episode',
                           src_id, season='01')
        return tvs

    def _jsp(self, count):
        # the items of the listing - a file item carries no 'filetype'
        # folder, so it counts as an episode
        return SimpleNamespace(
            count=count,
            itm_list=[{'file': f'plugin://episode/{i}', 'filetype': 'file'}
                      for i in range(count)],
        )

    def test_a_source_without_items_is_reported(self):
        tvs = self._tvs()
        with mock.patch('resources.lib.models.li2_.get_jsp',
                        return_value=self._jsp(0)):
            tvs.check_new_eps()
        self.assertTrue(tvs.empty_sources)
        self.assertEqual(tvs.empty_sources[0][0], 'LostFilm () * Season: 01')
        self.assertEqual(tvs.empty_sources[0][2], 'no items')

    def test_an_unreachable_source_is_reported(self):
        tvs = self._tvs()
        with mock.patch('resources.lib.models.li2_.get_jsp',
                        side_effect=OSError('down')):
            tvs.check_new_eps()
        self.assertTrue(tvs.empty_sources)
        self.assertEqual(tvs.empty_sources[0][2], 'not reachable')

    def test_a_healthy_source_is_not_reported(self):
        tvs = self._tvs()
        with mock.patch('resources.lib.models.li2_.get_jsp',
                        return_value=self._jsp(2)):
            tvs.check_new_eps()
        self.assertFalse(tvs.empty_sources)


class TestCLinkTable(helpers.AddonTestCase):
    def _make_lt(self, load=False):
        return CLinkTable("linktable", self.profile, load=load)

    def test_add_find_remove(self):
        lt = self._make_lt()
        path = os.path.join(self.profile, "LIB", "TV Shows", "Show")
        lt.add(path, "plugin://src")
        self.assertEqual(lt.find("plugin://src"), path)
        lt.remove("plugin://src")
        self.assertEqual(lt.find("plugin://src"), Empty)

    def test_save_load_roundtrip(self):
        lt = self._make_lt()
        path = os.path.join(self.profile, "LIB", "TV Shows", "Show")
        lt.add(path, "plugin://src")
        lt.save()
        lt2 = self._make_lt(load=True)
        self.assertEqual(lt2.find("plugin://src"), path)

    def test_chpath(self):
        lt = self._make_lt()
        old = os.path.join(self.profile, "LIB", "TV Shows", "Old")
        new = os.path.join(self.profile, "LIB", "TV Shows", "New")
        lt.add(old, "plugin://src")
        lt.chpath(old, new)
        self.assertEqual(lt.find("plugin://src"), new)

    def test_exclude(self):
        lt = self._make_lt()
        lt.add("p1", "l1")
        lt.add("p2", "l2")
        lt.exclude("p1")
        self.assertEqual(lt.find("l1"), Empty)
        self.assertEqual(lt.find("l2"), "p2")