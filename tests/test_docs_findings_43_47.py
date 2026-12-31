# tests/test_docs_findings_43_47.py
"""Static regression checks for localization and contributor documentation."""

from __future__ import annotations

import unittest
from pathlib import Path

import helpers

ROOT = Path(helpers.REPO_ROOT)
LANG_FILES = (
    ROOT / 'resources' / 'language' / 'resource.language.en_gb' / 'strings.po',
    ROOT / 'resources' / 'language' / 'resource.language.ru_ru' / 'strings.po',
    ROOT / 'resources' / 'language' / 'resource.language.es_es' / 'strings.po',
)


class DocumentationFindingCase(unittest.TestCase):
    def test_po_headers_and_new_service_ids_are_consistent(self):
        for path in LANG_FILES:
            text = path.read_text(encoding='utf-8')
            self.assertIn('# Addon Provider: Day-Anger', text, str(path))
            for tag in range(30972, 30982):
                self.assertIn('msgctxt "#%d"' % tag, text, str(path))

    def test_orphan_entries_and_removed_constant_are_absent(self):
        for path in LANG_FILES:
            text = path.read_text(encoding='utf-8')
            for tag in ('30028', '30034', '30187', '30188', '30194', '30196',
                        '30316', '30402', '30421', '30959'):
                self.assertNotIn('msgctxt "#%s"' % tag, text, str(path))
        constants = (ROOT / 'resources' / 'lib' / 'constants.py').read_text(
            encoding='utf-8')
        self.assertNotIn('TAG_ERR_OK_VIDLIBU', constants)
        # the forced upload / forced download menu items are gone: the direction
        # of a sync is decided by what each side holds, not by a tap
        self.assertNotIn('TAG_TTL_SYNCUP', constants)
        self.assertNotIn('TAG_TTL_SYNCDOWN', constants)

    def test_no_dialog_hangs_its_header_above_the_panel(self):
        # every dialog holds its header inside the panel, the way the
        # main window does - a caption above a panel that starts at 55
        # hung in the air and the window opened with two slides
        import xml.etree.ElementTree as ET

        for skin in ('Default', 'Simple Black', 'White Snow'):
            folder = ROOT / 'resources' / 'skins' / skin / '720p'
            for path in sorted(folder.glob('*.xml')):
                if path.name in ('DialogHelp.xml', 'XDialogSelect.xml',
                                 'XDialogNowPlay.xml'):
                    continue  # the help page is a full screen, the main
                              # window is the model itself, and the "now
                              # playing" popup has no header: its panel
                              # frames the cover and the text that start
                              # at y=60, so it cannot start at the top
                tree = ET.parse(path)
                panel = None
                for ctl in tree.iter('control'):
                    desc = ctl.find('description')
                    if desc is None:
                        continue
                    text = desc.text.strip()
                    if text == 'Dialog Background':
                        panel = ctl
                    elif text == 'Dialog BackgroundTTL':
                        self.fail('%s: the header hangs above the panel'
                                  % path.name)
                self.assertIsNotNone(panel, path.name)
                self.assertEqual(panel.findtext('posy'), '0',
                                 '%s: the panel does not start at the top'
                                 % path.name)

    def test_the_ok_dialog_has_the_header_of_the_main_window(self):
        # the Ok dialog takes the look of the main window: one panel
        # that starts at the top and holds the header inside it - the
        # home icon and the caption, centred.  The sub menu leaves the
        # header hanging above its panel - that look was not wanted.
        import xml.etree.ElementTree as ET

        def header(skin, name):
            path = (ROOT / 'resources' / 'skins' / skin / '720p' / name)
            out = []
            for ctl in ET.parse(path).iter('control'):
                desc = ctl.find('description')
                if desc is None:
                    continue
                text = desc.text.strip()
                if text in ('Title B1', 'Title', 'Home icon'):
                    out.append((text, ctl.findtext('posx'), ctl.findtext('posy'),
                                ctl.findtext('width'), ctl.findtext('height'),
                                ctl.findtext('texture')))
            return out

        for skin in ('Default', 'Simple Black', 'White Snow'):
            self.assertEqual(header(skin, 'XDialogOk.xml'),
                             header(skin, 'XDialogSelect.xml'), skin)
            # the panel of the dialog starts at the top of the window
            path = ROOT / 'resources' / 'skins' / skin / '720p' / 'XDialogOk.xml'
            tree = ET.parse(path)
            for ctl in tree.iter('control'):
                desc = ctl.find('description')
                if desc is not None and desc.text.strip() == 'Dialog Background':
                    self.assertEqual(ctl.findtext('posy'), '0', skin)

    def test_the_ok_button_gets_its_caption_from_the_code(self):
        # a skin has no language files, so the $LOCALIZE of a skin finds
        # nothing and the button stays empty - the caption has to be set
        # from the addon own string
        gui = (ROOT / 'resources' / 'lib' / 'kodi' / 'gui.py').read_text(
            encoding='utf-8')
        self.assertIn('getControl(250).setLabel(tla(TAG_MNU_OK))', gui)
        for skin in ('Default', 'Simple Black', 'White Snow'):
            text = (ROOT / 'resources' / 'skins' / skin / '720p' / 'XDialogOk.xml').read_text(
                encoding='utf-8')
            # the label of the button has to be there - the code fills it
            self.assertIn('id="250"', text)
            self.assertIn('$LOCALIZE[30092]', text)

    def test_playback_options_and_service_status_are_localized(self):
        settings = (ROOT / 'resources' / 'settings.xml').read_text(encoding='utf-8')
        for tag in ('30972', '30973', '30974'):
            self.assertIn('<option label="%s">' % tag, settings)
        self.assertNotIn('<default>not defined</default>', settings)
        for skin in ('Default', 'Simple Black', 'White Snow'):
            for dialog in ('Dropbox.xml', 'GDrive.xml', 'XDialogOk.xml', 'DialogHelp.xml'):
                text = (ROOT / 'resources' / 'skins' / skin / '720p' / dialog).read_text(
                    encoding='utf-8')
                self.assertNotIn('<label>Ok</label>', text)
                self.assertNotIn('<label>Cancel</label>', text)
                self.assertNotIn('<label>Open</label>', text)
        srv = (ROOT / 'resources' / 'lib' / 'services' / 'srv.py').read_text(
            encoding='utf-8')
        self.assertIn('_tmsg(TAG_TTL_SERVICE_START', srv)
        self.assertIn('_tmsg(TAG_TTL_SERVICE_END', srv)
        ctx = (ROOT / 'resources' / 'lib' / 'services' / 'ctx.py').read_text(
            encoding='utf-8')
        self.assertIn('TAG_TTL_SERVICE_ERROR', ctx)

    def test_help_and_actions_describe_both_providers_and_conflict_merge(self):
        for name in ('help.en', 'help.es', 'help.ru'):
            text = (ROOT / 'resources' / 'help' / name).read_text(encoding='utf-8')
            self.assertIn('Google Drive', text)
            self.assertRegex(text, r'(?i)conflict|конфликт|conflicto')
            self.assertNotIn('last-writer-wins', text)
        actions = (ROOT / 'actions.txt').read_text(encoding='utf-8')
        self.assertIn('Selected sync provider', actions)
        self.assertNotIn('Dropbox connection wizard', actions)

    def test_credentials_and_architecture_docs_match_current_tree(self):
        for name in ('README.md', 'README_ru.md'):
            text = (ROOT / name).read_text(encoding='utf-8')
            self.assertNotIn("nothing of Google's ships", text)
            # no client is compiled in: the docs say the user brings their own
            self.assertNotIn('client defaults', text)
            if name.endswith('_ru.md'):
                self.assertIn('собственные OAuth client ID и secret', text)
            else:
                self.assertIn('your own OAuth client ID', text)
        changelog = (ROOT / 'changelog.txt').read_text(encoding='utf-8')
        self.assertNotIn('Dropbox SDK', changelog)
        agents = (ROOT / 'AGENTS.md').read_text(encoding='utf-8')
        self.assertIn('resources.lib.services.ctx', agents)
        self.assertNotIn('Imports `resources.lib.ctx`', agents)


if __name__ == '__main__':
    unittest.main()
