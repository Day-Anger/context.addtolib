# tests/test_episode_link_identity.py
"""The link, not the label, is what makes an episode the same episode.

The provider is free to rename a label between two runs; the link of the
episode does not change.  Deduping by the label alone made a rebuilt pack
append every episode again under a second name, and the second name went
to the library as a second .strm.
"""

from __future__ import annotations

import os

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.models.ctvsobj as CTVS


class EpisodeLinkIdentityCase(helpers.AddonTestCase):

    def _tvs(self):
        lib = os.path.join(self.profile, 'TV Shows', 'the.rookie')
        os.makedirs(lib, exist_ok=True)
        return CTVS.TVS('tvs.pack', lib)

    def test_the_same_link_is_not_appended_twice(self):
        tvs = self._tvs()
        src_id = tvs.append_source('src', 'plugin://x/?id=1')
        tvs.append_episode('Ep1', 'the.rookie.s07e01', 'plugin://x/?id=1&e=1', src_id)
        tvs.append_episode('Серия 1', 'the.rookie.s01e01', 'plugin://x/?id=1&e=1', src_id)
        self.assertEqual(tvs.get_eps_count(), 1)
        self.assertEqual(tvs.get_eps_names_and_links(),
                         {'the.rookie.s07e01': 'plugin://x/?id=1&e=1'})

    def test_a_different_link_with_the_same_label_is_still_deduped(self):
        tvs = self._tvs()
        src_id = tvs.append_source('src', 'plugin://x/?id=1')
        tvs.append_episode('Ep1', 'the.rookie.s07e01', 'plugin://x/?id=1&e=1', src_id)
        tvs.append_episode('Ep1', 'the.rookie.s07e01', 'plugin://x/?id=1&e=2', src_id)
        self.assertEqual(tvs.get_eps_count(), 1)

    def test_an_empty_link_does_not_collapse_distinct_episodes(self):
        tvs = self._tvs()
        src_id = tvs.append_source('src', 'plugin://x/?id=1')
        tvs.append_episode('Ep1', 'the.rookie.s07e01', '', src_id)
        tvs.append_episode('Ep2', 'the.rookie.s07e02', '', src_id)
        self.assertEqual(tvs.get_eps_count(), 2)
