# tests/test_un.py
"""Unit tests for resources/lib/kodi/un.py (tl/tla/tlraw + LIB)."""

from __future__ import annotations

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import xbmcaddon

from resources.lib.constants import TAG_PAR_COLORTAG
from resources.lib.kodi import un


class TestUn(helpers.AddonTestCase):
    def test_tlraw_returns_localized(self):
        xbmcaddon._set_localized({30168: "Backup"})
        self.assertEqual(un.tlraw(30168), "Backup")

    def test_tla_strips_tags(self):
        xbmcaddon._set_localized({30168: "[COLOR red]Backup[/COLOR]"})
        self.assertEqual(un.tla(30168), "Backup")

    def test_tl_colorize_replaces_colortag(self):
        xbmcaddon._set_localized({30168: "Add to %s" % TAG_PAR_COLORTAG})
        # COLORIZE default True → tag replaced with the menu color
        self.assertEqual(un.tl(30168), "Add to darkorange")

    def test_tl_no_colorize_keeps_placeholder(self):
        self.set_setting("colorize", False)
        xbmcaddon._set_localized({30168: "Add to %s" % TAG_PAR_COLORTAG})
        self.assertEqual(un.tl(30168), "Add to %s" % TAG_PAR_COLORTAG)