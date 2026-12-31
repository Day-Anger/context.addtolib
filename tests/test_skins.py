# tests/test_skins.py
"""Static guards for the auth dialogs (Dropbox.xml/GDrive.xml x3 skins).

The QR/relay work moved these dialogs: taller window (QR slot), control 703
(QR image), shared URL/code slot, buttons row at the bottom. These tests pin
the skin contract the gui.py wiring relies on. Run with: python tests/run_all.py
"""

from __future__ import annotations

import os
import xml.dom.minidom

import helpers

helpers.setup_syspath()
helpers.setup_argv()

SKINS = ('Default', 'Simple Black', 'White Snow')
DIALOGS = ('Dropbox.xml', 'GDrive.xml')

#: every control id the auth wiring touches (see DlgDropboxX/DlgGDriveX)
REQUIRED_IDS = ('100', '200', '250', '251', '260', '261', '270', '271',
                '280', '281', '701', '702', '703')


def _path(skin, dialog):
    return os.path.join(helpers.REPO_ROOT, 'resources', 'skins', skin,
                        '720p', dialog)


def _controls(skin, dialog):
    with open(_path(skin, dialog), encoding='utf-8') as f:
        dom = xml.dom.minidom.parse(f)
    found = {}
    for ctl in dom.getElementsByTagName('control'):
        if ctl.hasAttribute('id'):
            cid = ctl.getAttribute('id')
            found.setdefault(cid, []).append(ctl.getAttribute('type'))
    return found


class SkinsWellformedCase(helpers.AddonTestCase):
    def test_all_auth_dialogs_parse(self):
        for skin in SKINS:
            for dialog in DIALOGS:
                with open(_path(skin, dialog), encoding='utf-8') as f:
                    xml.dom.minidom.parse(f)  # must not raise

    def test_required_controls_present(self):
        for skin in SKINS:
            for dialog in DIALOGS:
                found = _controls(skin, dialog)
                for cid in REQUIRED_IDS:
                    self.assertIn(cid, found, '%s/%s missing #%s' % (skin, dialog, cid))

    def test_qr_control_is_image(self):
        for skin in SKINS:
            for dialog in DIALOGS:
                self.assertIn('image', _controls(skin, dialog)['703'],
                              '%s/%s #703 must be an image control' % (skin, dialog))

    def test_no_duplicate_control_ids(self):
        for skin in SKINS:
            for dialog in DIALOGS:
                for cid, types in _controls(skin, dialog).items():
                    self.assertEqual(len(types), 1,
                                     '%s/%s duplicate #%s' % (skin, dialog, cid))
