# tests/test_comps.py
"""Tests for resources/lib/kodi/comps.py (filename regexes).

Covers ``comps_remtag`` (tag stripping), ``create_name_once`` (the name
formatting pipeline) and the ``Comps`` regex object itself.
"""

from __future__ import annotations

import unittest

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib.constants import (  # noqa: E402
    Empty, TAG_TYP_FILE, TAG_TYP_FOLDER, TAG_TYP_PREFILE, TAG_TYP_SRC,
    TAG_TYP_TVS,
)
from resources.lib.kodi.comps import Comps, comps_remtag, create_name_once  # noqa: E402


class TestCompsRemtag(helpers.AddonTestCase):
    def test_removes_xbmc_tags(self):
        self.assertEqual(comps_remtag("[COLOR red]text[/COLOR]"), "text")

    def test_plain_text_unchanged(self):
        self.assertEqual(comps_remtag("plain"), "plain")


class TestCreateNameOnce(helpers.AddonTestCase):
    def test_file_name_lowercases_and_replaces_spaces(self):
        self.assertEqual(
            create_name_once("My Movie", TAG_TYP_PREFILE, TAG_TYP_FILE),
            "my.movie",
        )

    def test_file_name_removes_video_extension(self):
        self.assertEqual(
            create_name_once("My.Movie.mkv", TAG_TYP_PREFILE, TAG_TYP_FILE),
            "my.movie",
        )

    def test_file_name_keeps_dots(self):
        self.assertEqual(
            create_name_once("Movie.2020.1080p", TAG_TYP_PREFILE, TAG_TYP_FILE),
            "movie.2020.1080p",
        )

    def test_folder_name_lowercases(self):
        self.assertEqual(create_name_once("Show.S01E01", TAG_TYP_FOLDER), "show.s01e01")

    def test_tvs_folder_name_strips_season_episode(self):
        self.assertEqual(
            create_name_once("Show.S01E01", TAG_TYP_FOLDER, TAG_TYP_TVS),
            "show",
        )

    def test_tvs_folder_name_without_season_episode_is_empty(self):
        self.assertEqual(create_name_once("Show", TAG_TYP_FOLDER, TAG_TYP_TVS), Empty)


class TestCreateNameSrc(helpers.AddonTestCase):
    """SRC branch of create_name_once (source folder names).

    Regression: the SRC branch must not produce garbage names - ' ()' when
    the episode name contained SxxExx (sub() removed the whole string) and
    ' (show name)' when it did not (pre_sub != comps_item compared a str to
    the Comps object, which is always True).
    """

    def test_src_with_season_episode(self):
        self.assertEqual(
            create_name_once("Show Name s01e02", TAG_TYP_SRC, src_folder="Show Name", season=Empty),
            "Show Name * Season: 01",
        )

    def test_src_without_season_episode(self):
        self.assertEqual(
            create_name_once("Show Name", TAG_TYP_SRC, src_folder="Show Name", season=Empty),
            "Show Name",
        )

    def test_src_with_extra_info(self):
        self.assertEqual(
            create_name_once(
                "Show Name (Extended) s01e02", TAG_TYP_SRC,
                src_folder="Show Name", season=Empty,
            ),
            "Show Name (extended) * Season: 01",
        )

    def test_src_explicit_season(self):
        self.assertEqual(
            create_name_once("Show Name s01e02", TAG_TYP_SRC, src_folder="Show Name", season="2"),
            "Show Name * Season: 2",
        )

    def test_src_without_a_discriminator_has_no_empty_brackets(self):
        # the provider folder name is all the base - there is nothing to
        # discriminate, so the name must not carry empty brackets
        self.assertEqual(
            create_name_once("LostFilm", TAG_TYP_SRC, src_folder="LostFilm", season="04"),
            "LostFilm * Season: 04",
        )

    def test_src_discriminator_is_kept(self):
        # the discriminator is what tells the sources of one show apart -
        # here the dub, which the name of the provider does not contain.
        # The name of the show itself is cut off before create_name sees
        # it (add_tvs), so what is left here is the dub.
        self.assertEqual(
            create_name_once("Show Name HDRezka s01e02", TAG_TYP_SRC,
                             src_folder="LostFilm", season=Empty),
            "LostFilm (show name hdrezka) * Season: 01",
        )


class TestCompsObject(helpers.AddonTestCase):
    def test_call_returns_data(self):
        c = Comps("Data")
        self.assertEqual(c(), "Data")

    def test_call_with_data_sets_and_returns_none(self):
        c = Comps("Old")
        self.assertIsNone(c("New"))
        self.assertEqual(c(), "New")

    def test_lower(self):
        c = Comps("ABC")
        c.lower()
        self.assertEqual(c(), "abc")

    def test_isempty(self):
        self.assertTrue(Comps("").isempty())
        self.assertFalse(Comps("x").isempty())

    def test_clear(self):
        c = Comps("x")
        c.clear()
        self.assertEqual(c(), Empty)

    def test_sub(self):
        c = Comps("a b")
        c.sub(r" ", "-")
        self.assertEqual(c(), "a-b")


if __name__ == "__main__":
    unittest.main()