# tests/test_skin_geometry.py
"""The buttons of the custom dialogs must not touch the window edge.

A button that ends one pixel before the edge of the panel looks glued to
it - the dialog of the "sync is locked" message on the second box showed
an OK button that ran into the border.  The layout is the same in every
skin, so every skin is checked.
"""

from __future__ import annotations

import os
import re
import unittest

import helpers

helpers.setup_syspath()
helpers.setup_argv()

SKIN_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    'resources', 'skins')
SKINS = ('Default', 'Simple Black', 'White Snow')
# the dialogs with a button row
DIALOGS = ('XDialogOk.xml', 'XDialogYesNo.xml', 'Dropbox.xml', 'GDrive.xml')
# the margin between the right edge of a button and the edge of the panel
MIN_MARGIN = 15


def _numbers(text: str, tag: str) -> list:
    return [int(m) for m in re.findall(r'<%s>(\d+)</%s>' % (tag, tag), text)]


class SkinGeometryCase(unittest.TestCase):

    def _panel_width(self, text: str) -> int:
        """The width of the panel of the dialog."""
        m = re.search(r'Dialog Background.*?<width>(\d+)</width>',
                      text, re.S)
        return int(m.group(1)) if m else 0

    def test_the_buttons_keep_a_margin_to_the_edge(self):
        for skin in SKINS:
            for dialog in DIALOGS:
                path = os.path.join(SKIN_DIR, skin, '720p', dialog)
                if not os.path.exists(path):
                    continue
                with open(path, encoding='utf-8') as fh:
                    text = fh.read()
                width = self._panel_width(text)
                if not width:
                    continue
                # the buttons are 100 wide - the widest control of the row
                lefts = _numbers(text, 'left')
                widths = _numbers(text, 'width')
                for left in lefts:
                    if left < 0:
                        continue  # the dim background of a full width skin
                    # a control that starts at the right of the panel
                    for w in widths:
                        if w == 100 and left + w > width - MIN_MARGIN:
                            self.fail(
                                '%s/%s: a button at %d ends at %d, the panel '
                                'is %d wide - the margin is %d'
                                % (skin, dialog, left, left + w, width,
                                   width - left - w))
                        break


if __name__ == '__main__':
    unittest.main()
