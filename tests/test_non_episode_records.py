# tests/test_non_episode_records.py
"""A provider placeholder must never become a library episode.

A source plugin can answer with the show listing instead of an episode
("error retrieving data").  The addon must not materialise that as a
permanent .strm and record it in the pack: it would travel to the other
box on every sync.

The rule is about the LINKS, not the names: episode names in this data
model are arbitrary ("Shared episode", "Rick & Morty"), so a name based
check would throw away real episodes.  The episode link has to share at
least one identifying parameter with the link of its source.
"""

from __future__ import annotations

import os
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.common as common
import resources.lib.models.ctvsobj as CTVS


class EpisodeLinkRuleCase(helpers.AddonTestCase):
    """The four link shapes the real library uses."""

    def test_a_real_episode_of_lostfilm_belongs_to_its_source(self):
        ep = 'plugin://plugin.niv.lostfilm/?mode=play_part&id=The_Rookie&param=384008018'
        src = 'plugin://plugin.niv.lostfilm/?id=The_Rookie&mode=select_part&param=384007999'
        self.assertTrue(CTVS.is_episode_link_of_source(ep, src))

    def test_a_provider_error_listing_does_not_belong_to_its_source(self):
        ep = 'plugin://plugin.niv.lostfilm/?mode=main_part'
        src = 'plugin://plugin.niv.lostfilm/?id=The_Rookie&mode=select_part&param=384007999'
        self.assertFalse(CTVS.is_episode_link_of_source(ep, src))

    def test_a_real_episode_of_filmix_belongs_to_its_source(self):
        # the source carries atl=1, the episode does not - the rule must
        # not require the parameter NAMES to match
        ep = 'plugin://plugin.video.filmix/serials/180460-911-nashvill-2025/play/?s=1&e=1&t=HDRezka&strm=1'
        src = 'plugin://plugin.video.filmix/serials/180460-911-nashvill-2025/episodes/?atl=1&s=1&t=HDRezka'
        self.assertTrue(CTVS.is_episode_link_of_source(ep, src))

    def test_a_source_without_query_parameters_constrains_nothing(self):
        self.assertTrue(CTVS.is_episode_link_of_source(
            'plugin://plugin.video.filmix/serials/1/play/?s=1&e=1',
            'plugin://plugin.video.filmix/serials/1/'))

    def test_an_empty_episode_link_is_never_an_episode(self):
        self.assertFalse(CTVS.is_episode_link_of_source('', 'plugin://x/?id=1'))

    def test_a_hdrezka_episode_belongs_to_its_source(self):
        # the provider holds the path of the series in "uri" in the
        # series link and in "url" in the episode link - the parameter
        # names differ, the series does not
        ep = ('plugin://plugin.video.hdrezka.tv/?mode=play_episode'
              '&url=%2Fseries%2Fdetective%2F92799-nevskiy.html'
              '&post_id=92799&season_id=8&episode_id=29&idt=110&strm=1')
        src = ('plugin://plugin.video.hdrezka.tv/?mode=show'
               '&uri=%2fseries%2fdetective%2f92799-nevskiy.html')
        self.assertTrue(CTVS.is_episode_link_of_source(ep, src))

    def test_a_different_series_is_not_an_episode(self):
        ep = ('plugin://plugin.video.hdrezka.tv/?mode=play_episode'
              '&url=%2Fseries%2Fdetective%2F92799-nevskiy.html'
              '&post_id=92799&season_id=8&episode_id=29&idt=110&strm=1')
        src = ('plugin://plugin.video.hdrezka.tv/?mode=show'
               '&uri=%2fseries%2Fdetective%2F11111-other.html')
        self.assertFalse(CTVS.is_episode_link_of_source(ep, src))

    def test_a_dandy_episode_belongs_to_its_source(self):
        # the series is named by the full path in the source link and by
        # the bare file name in the episode link
        ep = ('plugin://plugin.video.dandy.seasonvar.ru/?mode=play&serial=22841'
              '&season=serial-50940-Tverskaya-3-season.html'
              '&episode=50940_1295648')
        src = ('plugin://plugin.video.dandy.seasonvar.ru/?mode=show'
               '&title=%d0%a2%d0%b2%d0%b5%d1%80%d1%81%d0%ba%d0%b0%d1%8f'
               '&url=http%3a%2f%2fseasonvar.ru%2fserial-50940-Tverskaya-3-season.html'
               '&wm=0')
        self.assertTrue(CTVS.is_episode_link_of_source(ep, src))

    def test_a_different_series_is_not_an_episode(self):
        ep = ('plugin://plugin.video.dandy.seasonvar.ru/?mode=play&serial=22841'
              '&season=serial-50940-Tverskaya-3-season.html'
              '&episode=50940_1295648')
        src = ('plugin://plugin.video.dandy.seasonvar.ru/?mode=show'
               '&url=http%3a%2f%2fseasonvar.ru%2fserial-11111-Other.html')
        self.assertFalse(CTVS.is_episode_link_of_source(ep, src))

    def test_a_short_value_is_not_a_series_name(self):
        # a season number must not be taken for the name of a series
        ep = 'plugin://p/?mode=play&season=18&episode=1295648'
        src = 'plugin://p/?mode=show&season=8&id=22841'
        self.assertFalse(CTVS.is_episode_link_of_source(ep, src))

    def test_a_dandy_placeholder_is_not_an_episode(self):
        # the placeholder repeats the series and names no episode
        ep = ('plugin://plugin.video.dandy.seasonvar.ru/?mode=main_part'
              '&url=http%3a%2f%2fseasonvar.ru%2fserial-50940-Tverskaya-3-season.html')
        src = ('plugin://plugin.video.dandy.seasonvar.ru/?mode=show'
               '&url=http%3a%2f%2fseasonvar.ru%2fserial-50940-Tverskaya-3-season.html'
               '&wm=0')
        self.assertFalse(CTVS.is_episode_link_of_source(ep, src))

    def test_a_filmix_episode_belongs_to_its_source(self):
        ep = ('plugin://plugin.video.filmix/serials/x/play/?s=1&e=1&t=HDRezka&strm=1')
        src = 'plugin://plugin.video.filmix/serials/x/episodes/?atl=1&s=1&t=HDRezka'
        self.assertTrue(CTVS.is_episode_link_of_source(ep, src))

    def test_a_hdrezka_placeholder_is_not_an_episode(self):
        ep = ('plugin://plugin.video.hdrezka.tv/?mode=main_part'
              '&uri=%2fseries%2fdetective%2f92799-nevskiy.html')
        src = ('plugin://plugin.video.hdrezka.tv/?mode=show'
               '&uri=%2fseries%2fdetective%2f92799-nevskiy.html')
        self.assertFalse(CTVS.is_episode_link_of_source(ep, src))

    def test_a_tam_episode_belongs_to_its_source(self):
        # tam names the series by the path in "url"; its own parameters
        # are "ind" and "engine" - neither is called "episode"
        ep = ('plugin://plugin.video.tam/?mode=play&ind=0&url='
              'http%3A//127.0.0.1%3A8095/proxy/http%3A//rutor.is/download/1000309'
              '&engine=')
        src = ('plugin://plugin.video.tam/?info=%7B%27id%27%3A%201000309%7D'
               '&mode=open&purl=plugin%3A//plugin.video.RuTor/%3Fmode%3DHSearch'
               '&url=http%3A//rutor.is/download/1000309')
        self.assertTrue(CTVS.is_episode_link_of_source(ep, src))

    def test_a_provider_error_listing_is_still_not_an_episode(self):
        # the placeholder of a provider carries no series path at all
        ep = 'plugin://plugin.niv.lostfilm/?mode=main_part'
        src = ('plugin://plugin.niv.lostfilm/?id=The_Rookie'
               '&mode=select_part&param=384007999')
        self.assertFalse(CTVS.is_episode_link_of_source(ep, src))
        ep_hd = ('plugin://plugin.video.hdrezka.tv/?mode=main_part'
                 '&uri=%2fseries%2Fdetective%2F92799-nevskiy.html')
        src_hd = ('plugin://plugin.video.hdrezka.tv/?mode=show'
                  '&uri=%2fseries%2fdetective%2f92799-nevskiy.html')
        self.assertFalse(CTVS.is_episode_link_of_source(ep_hd, src_hd))


class PackSanitizingCase(helpers.AddonTestCase):

    def _tvs(self):
        lib = os.path.join(self.profile, 'TV Shows', 'the.rookie')
        os.makedirs(lib, exist_ok=True)
        tvs = CTVS.TVS('tvs.pack', lib)
        src_id = tvs.append_source(
            'LostFilm () * Season: 07',
            'plugin://plugin.niv.lostfilm/?id=The_Rookie&mode=select_part&param=384007999')
        tvs.append_episode(
            'The Rookie.S07E01', 'the.rookie.s07e01',
            'plugin://plugin.niv.lostfilm/?mode=play_part&id=The_Rookie&param=384007001',
            src_id, season='07')
        tvs.append_episode(
            'Ошибка получения данных', 'ошибка.получения.данных',
            'plugin://plugin.niv.lostfilm/?mode=main_part', src_id, season='')
        return tvs, lib

    def test_the_placeholder_is_dropped_from_the_pack(self):
        tvs, lib = self._tvs()
        with mock.patch('xbmc.log'):
            tvs._drop_non_episode_records()
        names = [eps['new_name'] for eps in tvs._episodes]
        self.assertEqual(names, ['the.rookie.s07e01'])

    def test_a_pack_with_only_real_episodes_is_untouched(self):
        tvs, lib = self._tvs()
        tvs._episodes = [eps for eps in tvs._episodes
                         if eps['new_name'] == 'the.rookie.s07e01']
        with mock.patch('xbmc.log'):
            tvs._drop_non_episode_records()
        self.assertEqual(len(tvs._episodes), 1)

    def test_a_source_the_rule_would_wipe_is_kept(self):
        # the rule cannot know every provider; losing a whole season to
        # it would be worse than keeping a record that may be a
        # placeholder, and the pack travels to the other box
        lib = os.path.join(self.profile, 'TV Shows', 'the.rookie')
        os.makedirs(lib, exist_ok=True)
        tvs = CTVS.TVS('tvs.pack', lib)
        src_id = tvs.append_source(
            'LostFilm () * Season: 07',
            'plugin://plugin.niv.lostfilm/?id=The_Rookie&mode=select_part&param=384007999')
        tvs.append_episode(
            'Ошибка получения данных', 'ошибка.получения.данных',
            'plugin://plugin.niv.lostfilm/?mode=main_part', src_id, season='')
        with mock.patch('xbmc.log'):
            tvs._drop_non_episode_records()
        self.assertEqual([eps['new_name'] for eps in tvs._episodes],
                         ['ошибка.получения.данных'])

    def test_import_drops_the_placeholder(self):
        tvs, lib = self._tvs()
        tvs.dexport()
        fresh = CTVS.TVS('tvs.pack', lib, Import=True)
        self.assertEqual([eps['new_name'] for eps in fresh._episodes],
                         ['the.rookie.s07e01'])


class ProviderErrorTextCase(helpers.AddonTestCase):
    """The provider's error text must not become a source name.

    The source name is built from the provider's current folder name, and
    that name carries the placeholder lines the provider showed while it
    was failing.  Such a name means nothing to the user and differs from
    box to box - the same show would be two different sources.
    """

    def test_the_error_words_mark_a_placeholder(self):
        for title in ('Ошибка получения данных', 'Ошибка обработки строки',
                      'Ошибка - сообщите автору', 'Контент отсутствует',
                      'ERROR retrieving data'):
            self.assertTrue(CTVS.is_provider_error_title(title), title)

    def test_a_real_title_is_not_a_placeholder(self):
        for title in ('The Rookie', 'Rick & Morty', 'LostFilm () (9-1-1)',
                      'Общие части', ''):
            self.assertFalse(CTVS.is_provider_error_title(title), title)

    def test_the_error_groups_are_removed_from_the_name(self):
        name = ('LostFilm (ошибка получения данных) (ошибка обработки строки) '
                '() (the blacklist) * Season: 10')
        self.assertEqual(
            CTVS.strip_provider_error_marks(name),
            'LostFilm () (the blacklist) * Season: 10')

    def test_a_clean_name_is_untouched(self):
        name = 'LostFilm () (the mandalorian) * Season: 03'
        self.assertEqual(CTVS.strip_provider_error_marks(name), name)

    def test_a_stored_source_name_is_cleaned(self):
        lib = os.path.join(self.profile, 'TV Shows', 'the.blacklist')
        os.makedirs(lib, exist_ok=True)
        tvs = CTVS.TVS('tvs.pack', lib)
        tvs.append_source(
            'LostFilm (ошибка получения данных) (ошибка обработки строки) '
            '() (the blacklist) * Season: 10',
            'plugin://plugin.niv.lostfilm/?id=The_Blacklist&mode=select_part&param=214010999')
        self.assertEqual(
            tvs._sources[0]['src_name'],
            'LostFilm () (the blacklist) * Season: 10')

    def test_the_import_cleans_the_stored_name(self):
        lib = os.path.join(self.profile, 'TV Shows', 'the.blacklist')
        os.makedirs(lib, exist_ok=True)
        tvs = CTVS.TVS('tvs.pack', lib)
        tvs._sources = [{
            'src_name': ('LostFilm (ошибка получения данных) '
                         '(ошибка обработки строки) () (the blacklist) * Season: 10'),
            'src_link': 'plugin://plugin.niv.lostfilm/?id=The_Blacklist&mode=select_part&param=214010999',
            'src_id': 1, 'src_upd': True, 'src_season': '',
            'src_numb': 22, 'src_folmode': False,
        }]
        tvs.dexport()
        fresh = CTVS.TVS('tvs.pack', lib, Import=True)
        self.assertEqual(
            fresh._sources[0]['src_name'],
            'LostFilm () (the blacklist) * Season: 10')

    def test_a_placeholder_named_episode_is_dropped_by_its_text(self):
        # the link of the placeholder shares a parameter with the source -
        # only the text tells them apart
        lib = os.path.join(self.profile, 'TV Shows', 'the.rookie')
        os.makedirs(lib, exist_ok=True)
        tvs = CTVS.TVS('tvs.pack', lib)
        src_id = tvs.append_source(
            'LostFilm () * Season: 07',
            'plugin://plugin.niv.lostfilm/?id=The_Rookie&mode=select_part&param=384007999')
        tvs.append_episode(
            'The Rookie.S07E01', 'the.rookie.s07e01',
            'plugin://plugin.niv.lostfilm/?mode=play_part&id=The_Rookie&param=384007001',
            src_id, season='07')
        tvs.append_episode(
            'Ошибка обработки строки', 'ошибка.обработки.строки',
            'plugin://plugin.niv.lostfilm/?id=The_Rookie&mode=main_part',
            src_id, season='')
        with mock.patch('xbmc.log'):
            tvs._drop_non_episode_records()
        self.assertEqual([eps['new_name'] for eps in tvs._episodes],
                         ['the.rookie.s07e01'])


class OrphanSweepCase(helpers.AddonTestCase):
    """A strm no pack names is not an episode and must be swept."""

    def test_the_tree_sweep_removes_an_unreferenced_strm(self):
        lib = os.path.join(self.profile, 'LIB', 'TV Shows', 'the.rookie')
        os.makedirs(lib, exist_ok=True)
        tvs = CTVS.TVS('tvs.pack', lib)
        src_id = tvs.append_source('src', 'plugin://x/?id=1')
        tvs.append_episode('Ep1', 'the.rookie.s07e01', 'plugin://x/?id=1&e=1', src_id)
        tvs.dexport()
        prefix = ('plugin://context.addtolib//?#strmtype=#10003&#strmfile=#%s'
                  '&#strmurl=#')
        with open(os.path.join(lib, 'the.rookie.s07e01.strm'), 'w',
                  encoding='utf-8') as fh:
            fh.write(prefix % 'the.rookie/the.rookie.s07e01.strm' + 'plugin://x/?id=1&e=1')
        with open(os.path.join(lib, 'ошибка.получения.данных.strm'), 'w',
                  encoding='utf-8') as fh:
            fh.write(prefix % 'the.rookie/x.strm' + 'plugin://x/?mode=main_part')
        with mock.patch('xbmc.log'):
            removed = common.clean_orphan_strm(tvs, prefix)
        self.assertEqual(removed, ['ошибка.получения.данных.strm'])
        self.assertFalse(os.path.exists(
            os.path.join(lib, 'ошибка.получения.данных.strm')))
        self.assertTrue(os.path.exists(
            os.path.join(lib, 'the.rookie.s07e01.strm')))
