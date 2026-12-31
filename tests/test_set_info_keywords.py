# tests/test_set_info_keywords.py
"""_set_info must not die on a mistyped keyword.

applying downloaded data always crashed with
  TypeError: _getmovies() got an unexpected keyword argument 'extreserve'
            Did you mean 'extreserve'?
The call sites passed `extreserve=` while the parameter is `extreserve`, and
both the movie and the TV branch were affected, so watched/resume write-back
into the video library never ran at all.  The two statements were also
smashed onto one line with ';', which is what let the typo hide.
"""
from __future__ import annotations

from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.sync as sync_mod


INFO = [{'file': 'LIB/TV Shows/lanterns/lanterns.s01e01.strm',
         'watched': 0, 'position': 42, 'total': 100}]
MOVIES = [{'id': 11, 'file': 'LIB/Movies/movie.strm'}]
SHOWS = [{'id': 22, 'file': 'LIB/TV Shows/lanterns/lanterns.s01e01.strm'}]


class SetInfoKeywordCase(helpers.AddonTestCase):
    def _obj(self):
        canned = '#'.join('m%d' % i for i in range(24))
        with mock.patch.object(sync_mod, 'tl', return_value=canned):
            obj = sync_mod.DbxSync()
        obj._progress_step = mock.Mock()
        obj._calc_progress_steps = mock.Mock()
        return obj

    def test_movie_branch_uses_the_real_keyword(self):
        obj = self._obj()
        obj._getmovies = mock.Mock(return_value=MOVIES)
        obj._gettvshows = mock.Mock(return_value=SHOWS)
        with mock.patch.object(sync_mod, '_execute_mutation', return_value=True):
            with mock.patch.object(sync_mod, 'wait'):
                self.assertTrue(obj._set_info(INFO, is_movie=True))
        obj._getmovies.assert_called_once_with(extreserve=900)
        obj._gettvshows.assert_not_called()

    def test_tv_branch_uses_the_real_keyword(self):
        obj = self._obj()
        obj._getmovies = mock.Mock(return_value=MOVIES)
        obj._gettvshows = mock.Mock(return_value=SHOWS)
        with mock.patch.object(sync_mod, '_execute_mutation', return_value=True):
            with mock.patch.object(sync_mod, 'wait'):
                self.assertTrue(obj._set_info(INFO, is_movie=False))
        obj._gettvshows.assert_called_once_with(extreserve=600)
        obj._getmovies.assert_not_called()

    def test_dispatch_lines_are_not_semicolon_smashed(self):
        # the ';' one-liner is what let the typo hide: check the lines that
        # actually call the helpers, not the whole function (the local
        # _set_resume helper legitimately uses one-line if/else)
        import inspect
        source = inspect.getsource(sync_mod.DbxSync._set_info)
        dispatch = [line for line in source.splitlines()
                    if '_getmovies' in line or '_gettvshows' in line]
        self.assertTrue(dispatch, 'dispatch lines not found')
        for line in dispatch:
            self.assertNotIn(';', line)
