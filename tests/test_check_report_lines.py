# tests/test_check_report_lines.py
"""The line about a source that stayed silent has to be worth reading.

    [context.addtolib] checked 1 sources of [young.sheldon], 0 of them answered nothing
    [context.addtolib] checked 1 sources of [инспектор.гаврилов], 0 of them answered nothing
    [context.addtolib] checked 1 sources of [лихач], 0 of them answered nothing

Half of these lines say nothing - the source answered - and a line per show
buries the sources that really stayed silent. The line is written only when
there is something to say, it names the source and why it answered nothing, and
the count agrees with the number.
Run with: python tests/run_all.py
"""

from __future__ import annotations

import xbmc

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib.models import ctvsobj as CTVS


class CheckReportCase(helpers.AddonTestCase):

    def _obj(self, checked: int, empty: list, show: str = 'young.sheldon'):
        obj = object.__new__(CTVS.TVS)
        obj._checked = checked
        obj.empty_sources = empty
        obj.lib_name = show
        return obj

    def test_a_show_where_every_source_answered_is_not_reported(self):
        obj = self._obj(1, [])
        obj._report_check()
        self.assertEqual(xbmc.log_calls, [], 'a line was written for nothing to say')

    def test_a_source_that_stayed_silent_is_named_with_its_reason(self):
        obj = self._obj(2, [('LostFilm * Season: 01', 'link', 'no items')])
        obj._report_check()
        self.assertEqual(len(xbmc.log_calls), 1, f'log: {xbmc.log_calls}')
        msg, level = xbmc.log_calls[0]
        self.assertEqual(level, xbmc.LOGINFO)
        self.assertIn('LostFilm * Season: 01', msg, f'{msg}')
        self.assertIn('no items', msg, f'{msg}')
        self.assertIn('young.sheldon', msg, f'{msg}')

    def test_one_source_is_reported_in_the_singular(self):
        obj = self._obj(1, [('Seasonvar * Season: 03', 'link', 'not reachable')])
        obj._report_check()
        msg = xbmc.log_calls[0][0]
        self.assertIn('checked 1 source of', msg, f'{msg}')
        self.assertNotIn('1 sources', msg, f'{msg}')

    def test_the_report_names_every_silent_source(self):
        obj = self._obj(3, [('a * Season: 01', 'link1', 'no items'),
                            ('b * Season: 01', 'link2', 'not reachable')])
        obj._report_check()
        msg = xbmc.log_calls[0][0]
        self.assertIn('checked 3 sources', msg, f'{msg}')
        self.assertIn('a * Season: 01', msg, f'{msg}')
        self.assertIn('b * Season: 01', msg, f'{msg}')


if __name__ == '__main__':
    import unittest
    unittest.main()
