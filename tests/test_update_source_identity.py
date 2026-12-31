# tests/test_update_source_identity.py
from __future__ import annotations

import os
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.models.ctvsobj as ctvsobj
from resources.lib.constants import TAG_PAR_TVSPACK_FILE
from resources.lib.models.ctvsobj import TVS


class _Jsp:
    def __init__(self, items):
        self.count = len(items)
        self.itm_list = items


class UpdateSourceIdentityCase(helpers.AddonTestCase):
    def _tvs(self):
        path = os.path.join(self.profile, "LIB", "TV Shows", "Show")
        tvs = TVS(TAG_PAR_TVSPACK_FILE, path)
        source_id = tvs.append_source("Source", "plugin://source")
        return tvs, source_id

    def test_duplicate_source_labels_with_same_link_are_not_new_episodes(self):
        tvs, source_id = self._tvs()
        tvs.append_episode("Show s01e01", "Show s01e01", "plugin://ep1", source_id)
        jsp = _Jsp([
            {"file": "plugin://ep1", "filetype": "file", "label": "Show s01e01"},
            {"file": "plugin://ep1", "filetype": "file", "label": "Show alt s01e01"},
        ])

        with mock.patch.object(ctvsobj.DOS, "listdir", return_value=([], ["a", "b"])), \
             mock.patch("resources.lib.models.li2_.get_jsp", return_value=jsp):
            result = tvs.check_new_eps("check")

        self.assertEqual(result, ([], [], [], []))

    def test_unique_new_source_link_is_still_reported(self):
        tvs, source_id = self._tvs()
        tvs.append_episode("Show s01e01", "Show s01e01", "plugin://ep1", source_id)
        jsp = _Jsp([
            {"file": "plugin://ep1", "filetype": "file", "label": "Show s01e01"},
            {"file": "plugin://ep2", "filetype": "file", "label": "Show s01e02"},
        ])

        with mock.patch.object(ctvsobj.DOS, "listdir", return_value=([], ["a", "b"])), \
             mock.patch("resources.lib.models.li2_.get_jsp", return_value=jsp):
            result = tvs.check_new_eps("check")

        self.assertEqual(result, (["Source"], ["plugin://source"], [], []))
