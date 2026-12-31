# tests/test_li2.py
"""Unit tests for resources/lib/models/li2_.py (listitem scanning)."""

from __future__ import annotations

import json

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmc

from resources.lib.models import li2_ as LI


class TestLi2Helpers(helpers.AddonTestCase):
    def test_is_vid_ext(self):
        ext = LI.TAG_PAR_VIDEOSEXT[0]
        self.assertTrue(LI.is_vid_ext("movie" + ext))
        self.assertFalse(LI.is_vid_ext("movie.txt"))

    def test_current_item_pos_and_items_count(self):
        xbmc._infolabels["Container.CurrentItem"] = "5"
        xbmc._infolabels["Container.NumItems"] = "10"
        self.assertEqual(LI.current_item_pos(), 5)
        self.assertEqual(LI.items_count(), 10)

    def test_get_li(self):
        xbmc._infolabels["Container.CurrentItem"] = "0"
        xbmc._infolabels["ListitemNoWrap(0).Label"] = "Movie"
        self.assertEqual(LI.get_li("Label", 0), "Movie")

    def test_get_li_default_idx_evaluated_at_call_time(self):
        # Regression: the frozen default idx=current_item_pos()
        # captured the position at import; after a container switch the
        # infolabels described the wrong listitem.
        xbmc._infolabels["Container.CurrentItem"] = "1"
        xbmc._infolabels["ListitemNoWrap(0).Label"] = "Item1"
        # no explicit idx -> must use the CURRENT position (1)
        self.assertEqual(LI.get_li("Label"), "Item1")
        xbmc._infolabels["Container.CurrentItem"] = "2"
        xbmc._infolabels["ListitemNoWrap(0).Label"] = "Item2"
        self.assertEqual(LI.get_li("Label"), "Item2")


class TestJsp(helpers.AddonTestCase):
    def setUp(self):
        super().setUp()
        xbmc._jsonrpc_responses["Files.GetDirectory"] = json.dumps(
            {
                "jsonrpc": "2.0",
                "result": {
                    "files": [
                        {"label": "Folder", "file": "plugin://f", "filetype": "folder"},
                        {"label": "Movie", "file": "plugin://m", "filetype": "file"},
                    ]
                },
                "id": "1",
            }
        )

    def test_get_jsp(self):
        jsp = LI.get_jsp("plugin://dir", "Src")
        self.assertEqual(jsp.link, "plugin://dir")
        self.assertEqual(jsp.name, "Src")
        self.assertEqual(jsp.count, 2)
        self.assertEqual(LI.jsp_get_label(jsp, 0), "Folder")
        self.assertEqual(LI.jsp_get_link(jsp, 1), "plugin://m")
        self.assertTrue(LI.jsp_is_folder(jsp, 0))
        self.assertFalse(LI.jsp_is_folder(jsp, 1))

    def test_get_jsp_escapes_quotes_and_backslashes(self):
        # Regression: a path with '"' or '\' must not be
        # substituted raw into the JSON command -> invalid JSON -> the
        # source silently scanned as empty. The command must stay valid
        # and round-trip the original path.
        tricky = 'plugin://dir"with"quote\\and\\backslash'
        jsp = LI.get_jsp(tricky, "Src")
        self.assertEqual(jsp.link, tricky)
        # the recorded command parses as JSON and carries the exact path
        cmd = xbmc.jsonrpc_calls[-1]
        parsed = json.loads(cmd)
        self.assertEqual(parsed["params"]["directory"], tricky)

    def test_vid_items_jsp_init(self):
        vi = LI.VidItems("plugin://dir", "Src")
        self.assertEqual(vi.vid_c_path, "plugin://dir")
        self.assertEqual(vi.vid_c_name, "Src")
        self.assertFalse(vi.vid_is_empty)
        self.assertEqual(vi.vid_fol_count, 2)
        self.assertEqual(vi.vid_list_items, [["Movie", "plugin://m"]])
        self.assertEqual(
            vi.vid_list_items_raw,
            [["Folder", "plugin://f"], ["Movie", "plugin://m"]],
        )
        self.assertEqual(vi.vid_folder_name_def, "Movie")

    def test_convert_to_folder_mode_jsp(self):
        # Regression: li2_.VidItems lost convert_to_folder_mode in the
        # restructure -> AttributeError for folder-mode sources after setLI().
        vi = LI.VidItems("plugin://dir", "Src")
        vi.convert_to_folder_mode()
        self.assertEqual(
            vi.vid_list_items,
            [["Movie", "plugin://dir"]],
        )
        self.assertEqual(
            vi.vid_list_items_raw,
            [["Folder", "plugin://dir"], ["Movie", "plugin://dir"]],
        )

    def test_convert_to_folder_mode_norm(self):
        xbmc._infolabels.update(
            {
                "Container.CurrentItem": "0",
                "Container.NumItems": "1",
                "Container.FolderPath": "plugin://dir",
                "Container.FolderName": "Src",
                "Container.PluginName": "plugin.video.src",
                "ListitemNoWrap(1).Label": "Ep1",
                "ListitemNoWrap(1).FileNameAndPath": "plugin://e1",
                "ListitemNoWrap(1).Property(IsPlayable)": "true",
                "ListitemNoWrap(1).FileName": "Ep1",
            }
        )
        vi = LI.VidItems()
        vi.convert_to_folder_mode()
        self.assertEqual(vi.vid_list_items, [["Ep1", "plugin://dir"]])
        self.assertEqual(vi.vid_list_items_raw, [["Ep1", "plugin://dir"]])


class TestVidItemsNorm(helpers.AddonTestCase):
    def setUp(self):
        super().setUp()
        xbmc._infolabels.update(
            {
                "Container.CurrentItem": "0",
                "Container.NumItems": "2",
                "Container.FolderPath": "plugin://dir",
                "Container.FolderName": "Src",
                "Container.PluginName": "plugin.video.src",
                "ListitemNoWrap(0).Label": "Movie",
                "ListitemNoWrap(0).FileNameAndPath": "plugin://m",
                "ListitemNoWrap(0).Property(IsPlayable)": "true",
                "ListitemNoWrap(0).FileName": "Movie",
                "ListitemNoWrap(0).Path": "plugin://dir",
                "ListitemNoWrap(0).FolderPath": "plugin://dir",
                "ListitemNoWrap(1).Label": "Ep1",
                "ListitemNoWrap(1).FileNameAndPath": "plugin://e1",
                "ListitemNoWrap(1).Property(IsPlayable)": "true",
                "ListitemNoWrap(1).FileName": "Ep1",
            }
        )

    def test_norm_init(self):
        vi = LI.VidItems()
        self.assertEqual(vi.vid_curr, "Movie")
        self.assertFalse(vi.vid_is_folder)
        self.assertEqual(vi.vid_folder_name_def, "Movie")
        self.assertEqual(vi.vid_c_path, "plugin://dir")
        self.assertEqual(vi.vid_c_name, "Src")
        self.assertEqual(vi.vid_c_plug, "plugin.video.src")
        self.assertEqual(vi.vid_fol_count, 2)
        self.assertEqual(vi.vid_list_items, [["Ep1", "plugin://e1"]])

    def test_setmanually(self):
        vi = LI.VidItems()
        vi.setmanually([0])
        self.assertEqual(vi.vid_list_items, [["Ep1", "plugin://e1"]])

    def test_reverse(self):
        vi = LI.VidItems()
        vi.reverse()
        self.assertEqual(vi.vid_list_items, [["Ep1", "plugin://e1"]])
        # raw list = [['Ep1', ...], ['', '']] (idx 2 label not registered)
        self.assertEqual(
            vi.vid_list_items_raw,
            [["", ""], ["Ep1", "plugin://e1"]],
        )

    def test_get_only_nexts(self):
        vi = LI.VidItems()
        vi.vid_curr = "Movie"
        vi.vid_list_items = [
            ["Movie", "plugin://m"],
            ["Ep1", "plugin://e1"],
            ["Ep2", "plugin://e2"],
        ]
        self.assertEqual(vi.get_only_nexts(), ["plugin://e1", "plugin://e2"])