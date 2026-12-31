# tests/test_jsp_dirtype.py
"""Real-Kodi JSON-RPC returns filetype "directory" for folders, not "folder".

The jsp filter compared against 'folder' only, so folder rows (e.g. a
source addon's service pseudo-item inside an episode listing) leaked into
vid_list_items during silent/headless updates and were baked into garbage
.strm files. Both scan paths (root li.py, models li2_) must skip the real
value while keeping the legacy one.
"""

from __future__ import annotations

import json

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmc

import li as ROOT_LI
from resources.lib.models import li2_ as MODELS_LI
from resources.lib.repositories import li2 as REPO_LI


def _feed(files):
    xbmc._jsonrpc_responses["Files.GetDirectory"] = json.dumps(
        {"jsonrpc": "2.0", "result": {"files": files}, "id": "1"}
    )


class TestJspDirectoryFiletype(helpers.AddonTestCase):
    FILES = [
        {"label": "Translator", "file": "plugin://t", "filetype": "directory"},
        {"label": "S01E01", "file": "plugin://e1", "filetype": "file"},
        {"label": "Legacy", "file": "plugin://l", "filetype": "folder"},
        {"label": "NoType", "file": "plugin://n"},
    ]

    def test_root_li_skips_directory(self):
        _feed(self.FILES)
        jsp = ROOT_LI.get_jsp("plugin://dir", "Src")
        self.assertTrue(ROOT_LI.jsp_is_folder(jsp, 0))
        self.assertFalse(ROOT_LI.jsp_is_folder(jsp, 1))
        self.assertTrue(ROOT_LI.jsp_is_folder(jsp, 2))
        self.assertFalse(ROOT_LI.jsp_is_folder(jsp, 3))
        vi = ROOT_LI.VidItems("plugin://dir", "Src")
        # NoType passes through: only known-folder values are excluded
        # (real Kodi always sends filetype on every row).
        self.assertEqual(
            vi.vid_list_items,
            [["S01E01", "plugin://e1"], ["NoType", "plugin://n"]],
        )

    def test_models_li2_skips_directory(self):
        _feed(self.FILES)
        jsp = MODELS_LI.get_jsp("plugin://dir", "Src")
        self.assertTrue(MODELS_LI.jsp_is_folder(jsp, 0))
        self.assertFalse(MODELS_LI.jsp_is_folder(jsp, 1))
        vi = MODELS_LI.VidItems("plugin://dir", "Src")
        self.assertEqual(
            vi.vid_list_items,
            [["S01E01", "plugin://e1"], ["NoType", "plugin://n"]],
        )

    def test_reexport_follows_models(self):
        _feed(self.FILES)
        vi = REPO_LI.VidItems("plugin://dir", "Src")
        self.assertEqual(
            vi.vid_list_items,
            [["S01E01", "plugin://e1"], ["NoType", "plugin://n"]],
        )
