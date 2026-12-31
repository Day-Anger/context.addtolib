# tests/test_settings_sync_order.py
"""The synchronisation providers are listed alphabetically.

The value of the setting is the number Kodi stores (`0` Google Drive,
`1` Dropbox - see `SYNC_PROVIDER_GOOGLE` / `SYNC_PROVIDER_DROPBOX`), and the
order of the `<option>` elements is only what the user sees.  A spinner that
lists Google first reads as an arbitrary order; the boxes are set up by the
same people, so the list follows the alphabet: Dropbox, Google Drive.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import os
import xml.etree.ElementTree as ET

import helpers

helpers.setup_syspath()
helpers.setup_argv()

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SETTINGS = os.path.join(ROOT, 'resources', 'settings.xml')
PO = os.path.join(ROOT, 'resources', 'language', 'resource.language.en_gb',
                  'strings.po')


def _strings() -> dict:
    out = {}
    current = None
    with open(PO, encoding='utf-8') as stream:
        for line in stream:
            text = line.strip()
            if text.startswith('msgctxt "#') and text.endswith('"'):
                current = text[len('msgctxt "#'):-1]
            elif current and text.startswith('msgid "'):
                out[current] = text[len('msgid "'):-1]
                current = None
    return out


class ProviderOrderCase(helpers.AddonTestCase):
    def _options(self):
        root = ET.parse(SETTINGS).getroot()
        for setting in root.iter('setting'):
            if setting.get('id') != 'syncprovider':
                continue
            return [option for option in setting.iter('option')]
        self.fail('syncprovider is not in settings.xml')

    def test_dropbox_is_listed_before_google(self):
        strings = _strings()
        labels = [strings.get(option.get('label') or '', '') for option in self._options()]
        self.assertEqual(labels, ['Dropbox', 'Google Drive'])

    def test_the_values_stay_with_their_providers(self):
        # the order is display only: 1 has to stay Dropbox, 0 Google Drive,
        # or every box that already chose a provider starts syncing elsewhere
        values = [option.text for option in self._options()]
        labels = [option.get('label') for option in self._options()]
        strings = _strings()
        by_label = {strings.get(label, ''): value
                    for label, value in zip(labels, values)}
        self.assertEqual(by_label['Dropbox'], '1')
        self.assertEqual(by_label['Google Drive'], '0')
        self.assertEqual(sorted(values), ['0', '1'])


if __name__ == '__main__':
    import unittest
    unittest.main()
