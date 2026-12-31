# tests/test_library_meta.py
"""The scraped card of a show or a movie travels between the boxes.

A library of `.strm` files is matched by Kodi against the scrapers by the NAME
of the folder or of the file, and the same name belongs to several titles
("Квантовый скачок" 1989 and 2022).  An NFO would pin the id but Kodi reads it
as the title's whole information: without `<episodeguide>` every `.strm` of the
folder is skipped (measured: 17 shows, 694 files, empty in the library), and an
id alone leaves the title without plot or art.

So the card goes over JSON-RPC instead: the box whose library is scraped
publishes it, the others take it and start a NORMAL library update - a scan of
the folder re-scrapes it by name and throws the card away.

Run with: python tests/run_all.py
"""

from __future__ import annotations

from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.library_meta as meta


CARD = {
    'title': 'Склиф',
    'originaltitle': 'Sklif',
    'plot': 'Врачи скорой помощи.',
    'premiered': '2025-12-02',
    'studio': ['TNT'],
    'genre': ['Драма'],
    'art': {'poster': 'https://image.tmdb.org/p.jpg'},
    'ids': {'tmdb': '307454', 'imdb': 'tt32604313'},
}

MOVIE = {
    'title': 'Опасное место',
    'originaltitle': 'Opasnoe mesto',
    'plot': 'Фильм.',
    'premiered': '2026-01-15',
    'studio': [],
    'genre': ['Боевик'],
    'art': {'poster': 'https://image.tmdb.org/m.jpg'},
    'ids': {'tmdb': '186520', 'imdb': 'tt1'},
}


class DocumentCase(helpers.AddonTestCase):
    def test_a_document_survives_the_roundtrip(self):
        document = {'shows': {'tvshows/склиф': CARD},
                    'movies': {'movies/опасное.место.strm': MOVIE}}
        again = meta.load(meta.dump(document))
        self.assertEqual(again['shows'], document['shows'])
        self.assertEqual(again['movies'], document['movies'])

    def test_a_broken_document_is_empty_not_fatal(self):
        for text in (None, '', 'garbage', '{"shows": 5}'):
            self.assertEqual(meta.load(text), {'shows': {}, 'movies': {}})

    def test_a_missing_card_is_added(self):
        document, changed = meta.merge({'shows': {}, 'movies': {}},
                                       {'shows': {'tvshows/склиф': CARD},
                                        'movies': {}})
        self.assertTrue(changed)
        self.assertIn('tvshows/склиф', document['shows'])

    def test_a_complete_card_of_the_cloud_is_not_overwritten(self):
        cloud = {'shows': {'tvshows/склиф': dict(CARD, plot='другое')},
                 'movies': {}}
        document, changed = meta.merge(cloud, {'shows': {'tvshows/склиф': CARD},
                                               'movies': {}})
        self.assertFalse(changed)
        self.assertEqual(document['shows']['tvshows/склиф']['plot'], 'другое')

    def test_an_empty_card_of_the_cloud_is_replaced(self):
        cloud = {'shows': {'tvshows/склиф': {'plot': ''}}, 'movies': {}}
        document, changed = meta.merge(cloud, {'shows': {'tvshows/склиф': CARD},
                                               'movies': {}})
        self.assertTrue(changed)
        self.assertEqual(document['shows']['tvshows/склиф']['plot'],
                         CARD['plot'])


class CardCase(helpers.AddonTestCase):
    def test_the_card_is_built_from_the_details_of_kodi(self):
        details = {'title': 'Склиф', 'originaltitle': 'Sklif',
                   'plot': 'Врачи.', 'premiered': '2025-12-02',
                   'studio': ['TNT'], 'genre': ['Драма'],
                   'art': {'poster': 'p.jpg', 'icon': 'i.png'},
                   'uniqueid': {'tmdb': '307454', 'imdb': 'tt1'}}
        card = meta.card_of(details)
        self.assertEqual(card['ids'], {'tmdb': '307454', 'imdb': 'tt1'})
        self.assertEqual(card['art'], {'poster': 'p.jpg'})

    def test_an_empty_show_needs_the_card(self):
        self.assertTrue(meta.needs_card({'plot': ''}, CARD))

    def test_a_show_with_the_same_card_needs_nothing(self):
        current = {'plot': CARD['plot'], 'title': CARD['title'],
                   'premiered': CARD['premiered'],
                   'uniqueid': {'tmdb': '307454'}}
        self.assertFalse(meta.needs_card(current, CARD))

    def test_another_premiere_needs_the_card(self):
        current = {'plot': CARD['plot'], 'title': CARD['title'],
                   'premiered': '2009-04-22',
                   'uniqueid': {'tmdb': '307454'}}
        self.assertTrue(meta.needs_card(current, CARD))

    def test_the_show_parameters_carry_the_guide_and_no_imdbnumber(self):
        # `imdbnumber` writes the imdb id into the "default" uniqueid slot and
        # corrupts the map (measured) - the id goes into the episode guide
        params = meta.show_params(97, CARD)
        self.assertEqual(params['tvshowid'], 97)
        self.assertEqual(params['episodeguide'], '307454')
        self.assertNotIn('imdbnumber', params)
        self.assertEqual(params['art'], CARD['art'])

    def test_the_show_parameters_carry_the_ids(self):
        # Kodi 21 and 22 both accept `uniqueid` here and rewrite the row of
        # each type; without it a wrongly matched show could never be repaired
        params = meta.show_params(97, CARD)
        self.assertEqual(params['uniqueid'],
                         {'tmdb': '307454', 'imdb': 'tt32604313'})

    def test_a_card_with_an_imdb_id_in_the_tmdb_slot_is_not_applied(self):
        broken = dict(CARD, ids={'tmdb': 'tt17043230'})
        self.assertFalse(meta.needs_card({'plot': ''}, broken))

    def test_the_movie_parameters_carry_the_ids_and_the_year(self):
        params = meta.movie_params(5, MOVIE)
        self.assertEqual(params['movieid'], 5)
        self.assertEqual(params['year'], 2026)
        self.assertEqual(params['uniqueid'], {'tmdb': '186520',
                                              'imdb': 'tt1'})
        self.assertNotIn('episodeguide', params)


class ExportCase(helpers.AddonTestCase):
    """The export speaks to Kodi over JSON-RPC, not to its database.

    The columns of the database are positional (`c05`, `c08`, `c14`) and their
    meaning differs between the Kodi versions of the boxes; a `premiered` of
    '7450' in the cloud came from exactly that.
    """

    def _export(self, shows=(), movies=()):
        def handler(payload):
            if payload['method'] == 'VideoLibrary.GetTVShows':
                return {'result': {'tvshows': list(shows)}}
            if payload['method'] == 'VideoLibrary.GetMovies':
                return {'result': {'movies': list(movies)}}
            return {'result': {}}
        with mock.patch.object(meta, '_rpc', side_effect=handler):
            return meta.export_cards()

    def test_a_scraped_show_is_exported_by_its_folder(self):
        cards = self._export(shows=[{
            'tvshowid': 1, 'file': '/lib/TV Shows/склиф/', 'title': 'Склиф',
            'originaltitle': 'Sklif', 'plot': 'Врачи скорой.',
            'premiered': '2025-12-02', 'studio': ['NTV'], 'genre': ['Драма'],
            'episode': 8, 'art': {'poster': 'p.jpg', 'icon': 'i.png'},
            'uniqueid': {'tmdb': '307454', 'imdb': 'tt32604313'}}])
        self.assertIn('tvshows/склиф', cards['shows'])
        card = cards['shows']['tvshows/склиф']
        self.assertEqual(card['ids']['tmdb'], '307454')
        self.assertEqual(card['premiered'], '2025-12-02')
        self.assertEqual(card['art'], {'poster': 'p.jpg'})

    def test_a_scraped_movie_is_exported_by_its_file(self):
        cards = self._export(movies=[{
            'movieid': 3, 'file': '/lib/Movies/опасное.место.strm',
            'title': 'Опасное место', 'plot': 'Фильм.',
            'premiered': '2026-01-15', 'uniqueid': {'tmdb': '186520'},
            'art': {'poster': 'm.jpg'}}])
        self.assertIn('movies/опасное.место.strm', cards['movies'])
        self.assertEqual(
            cards['movies']['movies/опасное.место.strm']['ids']['tmdb'],
            '186520')

    def test_a_show_without_a_plot_is_not_exported(self):
        cards = self._export(shows=[{
            'tvshowid': 1, 'file': '/lib/TV Shows/пусто/', 'plot': '',
            'episode': 3, 'uniqueid': {'tmdb': '1'}}])
        self.assertEqual(cards['shows'], {})

    def test_a_show_without_an_id_is_not_exported(self):
        cards = self._export(shows=[{
            'tvshowid': 1, 'file': '/lib/TV Shows/склиф/', 'plot': 'Врачи.',
            'episode': 3, 'uniqueid': {}}])
        self.assertEqual(cards['shows'], {})

    def test_a_show_without_episodes_is_not_exported(self):
        # the database keeps the show of a deleted folder; its card would
        # keep the stale key of the cloud alive forever
        cards = self._export(shows=[{
            'tvshowid': 1, 'file': '/lib/TV Shows/boruto.naruto/', 'plot': 'Наруто.',
            'episode': 0, 'uniqueid': {'tmdb': '70881'}}])
        self.assertEqual(cards['shows'], {})

    def test_a_show_with_an_imdb_id_in_the_tmdb_slot_is_not_exported(self):
        cards = self._export(shows=[{
            'tvshowid': 1, 'file': '/lib/TV Shows/quantum.leap/', 'plot': '...',
            'episode': 3, 'uniqueid': {'tmdb': 'tt17043230'}}])
        self.assertEqual(cards['shows'], {})


class ApplyCase(helpers.AddonTestCase):
    def _rpc(self, calls, shows=(), movies=()):
        def handler(payload):
            calls.append(payload)
            if payload['method'] == 'VideoLibrary.GetTVShows':
                return {'result': {'tvshows': list(shows)}}
            if payload['method'] == 'VideoLibrary.GetMovies':
                return {'result': {'movies': list(movies)}}
            return {'result': 'OK'}
        return handler

    def test_a_show_that_lacks_the_card_takes_it(self):
        calls = []
        handler = self._rpc(calls, shows=[
            {'tvshowid': 97, 'file': '/lib/TV Shows/склиф/', 'plot': '',
             'premiered': '2009-04-22', 'uniqueid': {}}])

        with mock.patch.object(meta, '_rpc', side_effect=handler):
            applied = meta.apply_cards({'shows': {'tvshows/склиф': CARD},
                                        'movies': {}})

        self.assertEqual(applied, 1)
        sets = [c for c in calls if c['method'] == 'VideoLibrary.SetTVShowDetails']
        self.assertEqual(len(sets), 1)
        self.assertEqual(sets[0]['params']['tvshowid'], 97)
        self.assertEqual(sets[0]['params']['episodeguide'], '307454')

    def test_a_movie_that_lacks_the_card_takes_it(self):
        calls = []
        handler = self._rpc(calls, movies=[
            {'movieid': 5, 'file': '/lib/Movies/опасное.место.strm',
             'plot': '', 'premiered': '2000-01-01', 'uniqueid': {}}])

        with mock.patch.object(meta, '_rpc', side_effect=handler):
            applied = meta.apply_cards({'shows': {},
                                        'movies': {'movies/опасное.место.strm':
                                                   MOVIE}})

        self.assertEqual(applied, 1)
        sets = [c for c in calls if c['method'] == 'VideoLibrary.SetMovieDetails']
        self.assertEqual(len(sets), 1)
        self.assertEqual(sets[0]['params']['movieid'], 5)
        self.assertEqual(sets[0]['params']['uniqueid']['tmdb'], '186520')

    def test_a_show_with_the_card_is_left_alone(self):
        calls = []
        handler = self._rpc(calls, shows=[
            {'tvshowid': 97, 'file': '/lib/TV Shows/склиф/', 'plot': CARD['plot'],
             'title': CARD['title'], 'premiered': CARD['premiered'],
             'uniqueid': {'tmdb': '307454'}}])

        with mock.patch.object(meta, '_rpc', side_effect=handler):
            applied = meta.apply_cards({'shows': {'tvshows/склиф': CARD},
                                        'movies': {}})

        self.assertEqual(applied, 0)
        self.assertEqual([c['method'] for c in calls],
                         ['VideoLibrary.GetTVShows'])

    def test_a_title_the_box_does_not_have_is_skipped(self):
        calls = []
        with mock.patch.object(meta, '_rpc', side_effect=self._rpc(calls)):
            self.assertEqual(meta.apply_cards({'shows': {'tvshows/x': CARD},
                                               'movies': {}}), 0)

    def test_applying_a_card_does_not_re_scrape_the_show(self):
        # `RefreshTVShow(title=...)` searches by title AND year, and the year
        # of a show cannot be set (no `year` parameter): the search landed on
        # the wrong series and replaced the show and its episodes .  A card writes the details and the ids only.
        calls = []
        handler = self._rpc(calls, shows=[
            {'tvshowid': 97, 'file': '/lib/TV Shows/склиф/', 'plot': '',
             'title': CARD['title'], 'premiered': CARD['premiered'],
             'uniqueid': {'tmdb': 'tt17043230'}}])

        with mock.patch.object(meta, '_rpc', side_effect=handler):
            meta.apply_cards({'shows': {'tvshows/склиф': CARD}, 'movies': {}})

        methods = [c['method'] for c in calls]
        self.assertIn('VideoLibrary.SetTVShowDetails', methods)
        self.assertNotIn('VideoLibrary.RefreshTVShow', methods)


if __name__ == '__main__':
    import unittest
    unittest.main()
