# tests/test_packaging_hygiene.py
"""File-level checks the Kodi add-on repository performs on a submission.

Add-on rules (https://kodi.wiki/view/Add-on_rules), "Basic file checks":
- no BOM at the start of a file;
- text files use UNIX end-of-line;
- every .xml passes validation and has an xml declaration as header;
- binary/compiled file types are not allowed;
- localized metadata uses 4-letter lc_CC codes, en_GB must be present.

Only the files that go into the shipped archive are checked: build_exclusions.json
is the contract for what the archive holds, so this is the same set a repository
maintainer sees, not the whole working tree.

Run with:  python tests/run_all.py
"""

from __future__ import annotations

import json
import os
import re
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

with open(os.path.join(ROOT, 'build_exclusions.json'), encoding='utf-8') as stream:
    _EXCLUSIONS = json.load(stream)
EXCLUDE_DIRS = frozenset(_EXCLUSIONS['dirs'])
EXCLUDE_FILES = frozenset(_EXCLUSIONS['files'])

TEXT_EXTENSIONS = frozenset({'.py', '.xml', '.po', '.txt', '.en', '.es', '.ru'})
FORBIDDEN_EXTENSIONS = frozenset({'.so', '.dll', '.pyo', '.exe', '.xbt', '.xpr'})
BOM = b'\xef\xbb\xbf'
LOCALE_CODE = re.compile(r'^[a-z]{2}_[A-Z]{2}$')


def is_text(path: str) -> bool:
    ext = os.path.splitext(path)[1].lower()
    if ext in TEXT_EXTENSIONS:
        return True
    # Extensionless data files (resources/bs/colors) are text too; binary files
    # are the ones with a NUL byte.
    return ext == '' and b'\x00' not in open(path, 'rb').read(2048)


def shipped_files():
    for dirpath, _dirnames, filenames in os.walk(ROOT):
        parts = os.path.relpath(dirpath, ROOT).replace('\\', '/').split('/')
        if any(part in EXCLUDE_DIRS for part in parts):
            continue
        for name in filenames:
            if name in EXCLUDE_FILES:
                continue
            yield os.path.join(dirpath, name)


def relative(path: str) -> str:
    return os.path.relpath(path, ROOT).replace('\\', '/')


class FileHygieneCase(unittest.TestCase):
    def test_no_text_file_starts_with_a_bom(self):
        offenders = [relative(path) for path in shipped_files()
                     if is_text(path) and open(path, 'rb').read(3) == BOM]
        self.assertFalse(offenders, f'BOM at the start of: {offenders}')

    def test_text_files_use_unix_end_of_line(self):
        offenders = [relative(path) for path in shipped_files()
                     if is_text(path) and b'\r\n' in open(path, 'rb').read()]
        self.assertFalse(offenders, f'CRLF in: {offenders}')

    def test_every_xml_has_an_xml_declaration(self):
        offenders = [relative(path) for path in shipped_files()
                     if path.endswith('.xml')
                     and not open(path, encoding='utf-8').read().lstrip().startswith('<?xml')]
        self.assertFalse(offenders, f'no declaration: {offenders}')

    def test_every_xml_passes_validation(self):
        offenders = []
        for path in shipped_files():
            if not path.endswith('.xml'):
                continue
            try:
                ET.fromstring(open(path, encoding='utf-8').read())
            except ET.ParseError as error:
                offenders.append(f'{relative(path)}: {error}')
        self.assertFalse(offenders, f'invalid xml: {offenders}')

    def test_no_binary_or_compiled_files(self):
        offenders = [relative(path) for path in shipped_files()
                     if os.path.splitext(path)[1].lower() in FORBIDDEN_EXTENSIONS]
        self.assertFalse(offenders, f'forbidden file types: {offenders}')

    def test_metadata_language_codes_are_lc_cc(self):
        # The rule asks for 4-letter lc_CC codes; "en"/"ru"/"es" are not them,
        # and en_GB metadata must be present.
        text = open(os.path.join(ROOT, 'addon.xml'), encoding='utf-8').read()
        codes = set(re.findall(r'lang="([^"]+)"', text))
        self.assertTrue(codes, 'no localized metadata in addon.xml')
        bad = sorted(code for code in codes if not LOCALE_CODE.match(code))
        self.assertFalse(bad, f'language codes are not lc_CC: {bad}')
        self.assertIn('en_GB', codes, 'addon.xml must have en_GB metadata')


if __name__ == '__main__':
    unittest.main()
