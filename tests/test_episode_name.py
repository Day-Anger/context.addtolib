"""The local file name decides whether a file is a movie or a series.

A torrent client puts the series into the movies folder, so the folder
alone does not tell them apart.  Both spellings of a season/episode name
count: "S01.E01" and "1x01"; a resolution ("1920x1080") is not one.
"""
import os
import sys
import unittest

sys.path.insert(0, 'tests')
sys.path.insert(0, '.')
import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib.common import _looks_like_episode
from resources.lib.constants import Empty
from resources.lib.kodi.comps import PATTERN


class EpisodeNameCase(unittest.TestCase):

    def test_the_season_letter_form(self):
        for name in ('Prosto.Mihalych.S01.E01.2022.WEBRip.1080p.mkv',
                     'show.s01e01.mkv', 'Show.S01.E01.1080p.WEB-DL.mkv',
                     'название.S02E03.mkv'):
            self.assertTrue(_looks_like_episode(name), name)

    def test_the_season_x_form(self):
        for name in ('1x01 название.mkv', 'Название.1x01.avi',
                     'Show.10x23.1080p.mkv'):
            self.assertTrue(_looks_like_episode(name), name)

    def test_a_movie_is_not_an_episode(self):
        for name in ('The.Matrix.1999.1080p.mkv', 'Movie.2019.2160p.mp4',
                     'film.name.avi'):
            self.assertFalse(_looks_like_episode(name), name)

    def test_a_resolution_is_not_an_episode(self):
        # "1920x1080" must not be read as season 0 episode 1
        import re
        self.assertIsNone(re.search(PATTERN.season_and_eps_x, 'Movie.1920x1080.mkv'))
        # a name that carries both a resolution and a season/episode is
        # still a series - through the other spelling
        self.assertTrue(
            _looks_like_episode('Show.1920x1080.S01E02.mkv'))
        self.assertIsNone(
            re.search(PATTERN.season_and_eps_x, 'Show.1920x1080.S01E02.mkv'))

    def test_the_full_path_is_used(self):
        path = os.path.join('D:\\Movies\\Folder', 'Show.S01E02.mkv')
        self.assertTrue(_looks_like_episode(path))

    def test_the_season_is_read_from_both_spellings(self):
        from resources.lib.kodi.comps import PATTERN

        def season_of(name):
            import re
            found = re.search(PATTERN.season_and_eps, name)
            if not found:
                found = re.search(PATTERN.season_and_eps_x, name)
            return found.group(0) if found else Empty

        self.assertTrue(season_of('1x01. Пилот'))
        self.assertTrue(season_of('Show.S01E02.mkv'))
        self.assertEqual(season_of('Movie.1999.1080p.mkv'), Empty)
        self.assertEqual(season_of('Show.1920x1080.mkv'), Empty)


if __name__ == '__main__':
    unittest.main()
