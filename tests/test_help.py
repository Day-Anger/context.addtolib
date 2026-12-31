# tests/test_help.py
"""Unit tests for resources/lib/kodi/help.py (ShowHelp dialog).

Covers:

- ``ShowHelp.__init__`` — help-file discovery: language candidates
  (upper/lower case), English fallback, BOM stripping, empty-file skip,
  and the "Help file not found" fallback message.
- ``onInit`` — title label + rendered text (decolor applied).
- ``onClick`` / ``onAction`` — close button and scroll actions.

Real help files are written under the mock addon dir so the actual
``DOS.file`` read path is exercised.

Run with:  python tests/run_all.py
"""

from __future__ import annotations

import os
import unittest
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmcaddon  # noqa: E402
from resources.lib.constants import TAG_LNG_ID, TAG_TTL_HELP, TAG_TTL_NM  # noqa: E402

xbmcaddon._set_localized({TAG_TTL_NM: "Add to %s"})

from resources.lib.kodi import help as helpmod  # noqa: E402


class _HelpTestCase(helpers.AddonTestCase):
    def setUp(self) -> None:
        super().setUp()
        xbmcaddon._set_localized({
            TAG_TTL_NM: "Add to %s",
            TAG_LNG_ID: "RU",
            TAG_TTL_HELP: "Help",
        })
        self.help_dir = os.path.join(self.addon_dir, "resources", "help")
        os.makedirs(self.help_dir, exist_ok=True)

    def _write_help(self, name: str, content: str) -> None:
        with open(os.path.join(self.help_dir, name), "w", encoding="utf-8") as f:
            f.write(content)


class TestShowHelpInit(_HelpTestCase):
    def test_reads_lang_file(self) -> None:
        self._write_help("help.ru", "Russian help text")
        h = helpmod.ShowHelp()
        self.assertEqual(h.help_text, "Russian help text")

    def test_upper_case_lang_falls_back_to_lower(self) -> None:
        # lang="RU" -> help.RU missing -> help.ru found
        self._write_help("help.ru", "lowercase ru")
        h = helpmod.ShowHelp()
        self.assertEqual(h.help_text, "lowercase ru")

    def test_strips_bom(self) -> None:
        self._write_help("help.ru", "\ufeffBOM text")
        h = helpmod.ShowHelp()
        self.assertEqual(h.help_text, "BOM text")

    def test_empty_file_skipped(self) -> None:
        self._write_help("help.ru", "   ")
        self._write_help("help.en", "English fallback")
        h = helpmod.ShowHelp()
        self.assertEqual(h.help_text, "English fallback")

    def test_unknown_lang_falls_back_to_english(self) -> None:
        xbmcaddon._set_localized({
            TAG_TTL_NM: "Add to %s",
            TAG_LNG_ID: "XX",
            TAG_TTL_HELP: "Help",
        })
        self._write_help("help.en", "English text")
        h = helpmod.ShowHelp()
        self.assertEqual(h.help_text, "English text")

    def test_no_files_fallback_message(self) -> None:
        h = helpmod.ShowHelp()
        self.assertIn("Help file not found", h.help_text)
        self.assertIn("help.ru", h.help_text)


class TestShowHelpOnInit(_HelpTestCase):
    def _fake_xml(self) -> mock.Mock:
        controls: dict = {}

        def get_control(cid: int) -> mock.Mock:
            if cid not in controls:
                controls[cid] = mock.Mock()
            return controls[cid]

        xml = mock.Mock()
        xml.getControl.side_effect = get_control
        return xml

    def test_oninit_sets_title_and_text(self) -> None:
        self._write_help("help.ru", "plain text")
        h = helpmod.ShowHelp()
        xml = self._fake_xml()
        h.onInit(xml)
        xml.getControl(100).setLabel.assert_called_once_with("Help")
        xml.getControl(200).setText.assert_called_once_with("plain text")

    def test_oninit_applies_decolor(self) -> None:
        self._write_help("help.ru", "color [COLOR ##COLOR##]tag[/COLOR]")
        h = helpmod.ShowHelp()
        xml = self._fake_xml()
        h.onInit(xml)
        text = xml.getControl(200).setText.call_args[0][0]
        self.assertNotIn("##COLOR##", text)
        self.assertIn("darkorange", text)


class TestShowHelpControls(_HelpTestCase):
    def test_onclick_close(self) -> None:
        h = helpmod.ShowHelp()
        xml = mock.Mock()
        h.onClick(150, xml)
        xml.stop.assert_called_once()

    def test_onclick_other_ignored(self) -> None:
        h = helpmod.ShowHelp()
        xml = mock.Mock()
        h.onClick(100, xml)
        xml.stop.assert_not_called()

    def test_onaction_scroll_down(self) -> None:
        h = helpmod.ShowHelp()
        xml = mock.Mock()
        action = mock.Mock()
        action.getId.return_value = 105
        h.onAction(action, xml)
        xml.getControl(200).scroll.assert_called_once_with(1)
        xml.re_action.assert_called_once_with(action)

    def test_onaction_scroll_up(self) -> None:
        h = helpmod.ShowHelp()
        xml = mock.Mock()
        action = mock.Mock()
        action.getId.return_value = 104
        h.tbpos = 5
        h.onAction(action, xml)
        xml.getControl(200).scroll.assert_called_once_with(4)

    def test_onaction_other_no_scroll(self) -> None:
        h = helpmod.ShowHelp()
        xml = mock.Mock()
        action = mock.Mock()
        action.getId.return_value = 107
        h.onAction(action, xml)
        xml.getControl(200).scroll.assert_not_called()
        xml.re_action.assert_called_once_with(action)


if __name__ == "__main__":
    unittest.main()