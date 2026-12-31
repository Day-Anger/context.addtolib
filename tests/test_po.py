# tests/test_po.py
"""Localization + get_cornum regression tests (Phase-1 quick wins).

- ``TestLocalization`` — every TAG_* id used via tl()/tla()/tlraw() and
  every numeric label in settings.xml must exist in all three language
  files (regression guard for the 30958/30959 EN/ES gap).
- ``TestGetCornum`` — get_cornum() no longer crashes on a fresh call
  (a bare ``range`` has no remove/append) and no longer mutates the
  caller's list.

Run with:  python tests/run_all.py
"""

from __future__ import annotations

import os
import re
import unittest
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import context_ex  # noqa: E402
from resources.lib.constants import ADDON_VERSION  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LANG_DIR = os.path.join(ROOT, 'resources', 'language')
PO_FILES = {
    'en': os.path.join(LANG_DIR, 'resource.language.en_gb', 'strings.po'),
    'ru': os.path.join(LANG_DIR, 'resource.language.ru_ru', 'strings.po'),
    'es': os.path.join(LANG_DIR, 'resource.language.es_es', 'strings.po'),
}

_TAG_RE = re.compile(r'^TAG_(\w+)\s*=\s*(\d+)', re.MULTILINE)
_USE_RE = re.compile(r'\b(?:tl|tla|tlraw)\(\s*TAG_(\w+)')
_PO_RE = re.compile(r'msgctxt "#(\d+)"\s*\n\s*msgid "([^"]*)"\s*\n\s*msgstr "([^"]*)"')


def _load_tags() -> dict:
    with open(os.path.join(ROOT, 'resources', 'lib', 'constants.py'), encoding='utf-8') as f:
        return {m.group(1): int(m.group(2)) for m in _TAG_RE.finditer(f.read())}


def _load_po(path: str) -> set:
    with open(path, encoding='utf-8') as f:
        return {int(m.group(1)) for m in _PO_RE.finditer(f.read())}


def _used_tag_ids() -> set:
    tags = _load_tags()
    used = set()
    for dirpath, _dirs, files in os.walk(os.path.join(ROOT, 'resources', 'lib')):
        for fn in files:
            if not fn.endswith('.py'):
                continue
            with open(os.path.join(dirpath, fn), encoding='utf-8') as f:
                for m in _USE_RE.finditer(f.read()):
                    if m.group(1) in tags:
                        used.add(tags[m.group(1)])
    for fn in ('context_ex.py', 'li.py', 'lfm_service.py', 'deb.py'):
        path = os.path.join(ROOT, fn)
        if not os.path.exists(path):
            continue
        with open(path, encoding='utf-8') as f:
            for m in _USE_RE.finditer(f.read()):
                if m.group(1) in tags:
                    used.add(tags[m.group(1)])
    return used


def _settings_label_ids() -> set:
    with open(os.path.join(ROOT, 'resources', 'settings.xml'), encoding='utf-8') as f:
        text = f.read()
    ids = {int(m) for m in re.findall(r'label="(\d+)"', text)}
    ids |= {int(m) for m in re.findall(r'<heading>(\d+)</heading>', text)}
    return ids


class TestLocalization(unittest.TestCase):
    def test_used_tags_exist_in_all_languages(self) -> None:
        used = _used_tag_ids()
        self.assertTrue(used, 'no TAG_* usages found - check regex')
        for lang, path in PO_FILES.items():
            po = _load_po(path)
            missing = sorted(used - po)
            self.assertFalse(missing, f'{lang}: missing IDs {missing}')

    def test_settings_labels_exist_in_all_languages(self) -> None:
        labels = _settings_label_ids()
        self.assertTrue(labels, 'no settings labels found - check regex')
        for lang, path in PO_FILES.items():
            po = _load_po(path)
            missing = sorted(labels - po)
            self.assertFalse(missing, f'{lang}: missing label IDs {missing}')


class TestAddonVersion(unittest.TestCase):
    def test_addon_version_matches_addon_xml(self) -> None:
        with open(os.path.join(ROOT, 'addon.xml'), encoding='utf-8') as f:
            text = f.read()
        m = re.search(r'<addon\b[^>]*\bversion="([^"]+)"', text)
        self.assertTrue(m, 'no version attribute in addon.xml')
        self.assertEqual(ADDON_VERSION, m.group(1))


class TestAddonXml(unittest.TestCase):
    def test_context_extension_carries_no_library_attribute(self) -> None:
        # kodi-addon-checker validates kodi.context.item against the current
        # schema, and the deprecated v15 library attribute on the extension is
        # the only ERROR in the run: a probe without it answers "no problems".
        # The menu does not need it - CContextMenuAddon takes the script from the
        # <item>, and LibPath() comes from the first extension point.
        with open(os.path.join(ROOT, 'addon.xml'), encoding='utf-8') as f:
            text = f.read()
        m = re.search(r'<extension\s+point="kodi\.context\.item"([^>]*)>', text)
        self.assertTrue(m, 'no kodi.context.item extension')
        self.assertNotIn('library=', m.group(1))
        self.assertIn('library="context.py"', text[text.index('<menu'):])

    def test_first_extension_is_python_script(self) -> None:
        # Kodi 21 derives the addon's main type and LibPath() from the FIRST
        # extension point (AddonInfoBuilder: m_mainType = m_types[0].Type()).
        # If kodi.context.item comes first without a library attribute,
        # LibPath() is empty and plugin:// playback of .strm files fails with
        # "CScriptRunner: unable to run add-on script".
        with open(os.path.join(ROOT, 'addon.xml'), encoding='utf-8') as f:
            text = f.read()
        m = re.search(r'<extension\s+point="([^"]+)"([^>]*?)/?>', text)
        self.assertTrue(m, 'no extension point in addon.xml')
        self.assertEqual(m.group(1), 'xbmc.python.script')
        self.assertIn('library="context.py"', m.group(2))


class _FakeItems:
    vid_list_items = [('ep1',), ('ep2',), ('ep3',)]


class TestGetCornum(unittest.TestCase):
    def setUp(self) -> None:
        self.obj = context_ex.PlgMain.__new__(context_ex.PlgMain)
        self.obj.items = _FakeItems()

    def test_fresh_call_returns_list(self) -> None:
        with mock.patch('context_ex.sub_menue', return_value=-1):
            result = self.obj.get_cornum()
        self.assertEqual(result, [1, 2, 3])

    def test_deselect_does_not_crash_on_fresh_call(self) -> None:
        # selitem=1 is inside the full range -> remove() + append() path
        with mock.patch('context_ex.sub_menue', side_effect=[1, -1]):
            result = self.obj.get_cornum()
        self.assertIsInstance(result, list)

    def test_caller_list_not_mutated(self) -> None:
        cornum = [1, 3]
        with mock.patch('context_ex.sub_menue', return_value=-1):
            result = self.obj.get_cornum(cornum)
        self.assertEqual(cornum, [1, 3])
        self.assertEqual(result, [1, 3, 4])


class TestVendoredNoSecretLogging(unittest.TestCase):
    """Guard: the vendored Dropbox SDK must not log OAuth
    credentials. The original author had sprinkled xbmc.log() debug lines
    (access_token, client_secret, Authorization headers) at WARNING level;
    they were removed 2026-09-04. This test keeps them out."""

    DROPBOX_DIR = os.path.join(ROOT, 'resources', 'lib', 'dropbox')

    def test_no_xbmc_log_in_vendored_dropbox(self) -> None:
        offenders = []
        for dirpath, _dirs, files in os.walk(self.DROPBOX_DIR):
            for fn in files:
                if not fn.endswith('.py'):
                    continue
                path = os.path.join(dirpath, fn)
                with open(path, encoding='utf-8', errors='replace') as f:
                    for lineno, line in enumerate(f, 1):
                        if 'xbmc.log' in line:
                            offenders.append(f'{fn}:{lineno}')
        self.assertEqual(offenders, [],
                         f'vendored dropbox SDK must not call xbmc.log: {offenders}')


class TestZeroDeprecated(unittest.TestCase):
    """Guard (owner directive: zero deprecated API): scan the
    active (non-vendored) code for removed/deprecated Kodi API names and
    deprecated call shapes. NOTE on setCast/setRating: deprecated are the
    ListItem methods (v20); the InfoTagVideo methods are the recommended
    replacements and are used by the addon (call.py getVideoInfoTag())."""

    ACTIVE_DIRS = ('resources',)  # + root files below
    ACTIVE_ROOT_FILES = ('context_ex.py', 'li.py', 'lfm_service.py',
                         'deb.py', 'context.py', 'service.py')
    VENDORED_PARTS = ('lib' + os.sep + 'dropbox', 'lib' + os.sep + 'urllib3')

    _FORBIDDEN_NAMES = (
        'LOGNOTICE', 'LOGSEVERE',            # removed in v19
        'xbmc.translatePath',                # removed in v20
        'getSettingBool(', 'getSettingInt(', 'getSettingString(',
        'getSettingNumber(', 'setSettingBool(', 'setSettingInt(',
        'setSettingString(', 'setSettingNumber(',   # deprecated v20
        '.setInfo(', 'addStreamInfo', 'iconImage', 'thumbnailImage',
        'DialogBusy', 'makeLegalFilename', 'validatePath',
        'onDatabaseUpdated', 'onDatabaseScanStarted', 'onAbortRequested',
        'getResolution(', 'setCoordinateResolution', 'isPassword',
    )

    def _active_files(self):
        for dirpath, dirs, files in os.walk(os.path.join(ROOT, 'resources')):
            dirs[:] = [d for d in dirs if d not in ('dropbox', 'urllib3')]
            for fn in files:
                if fn.endswith('.py'):
                    yield os.path.join(dirpath, fn)
        for fn in self.ACTIVE_ROOT_FILES:
            path = os.path.join(ROOT, fn)
            if os.path.exists(path):
                yield path

    def test_no_deprecated_api_in_active_code(self) -> None:
        offenders = []
        for path in self._active_files():
            rel = os.path.relpath(path, ROOT)
            with open(path, encoding='utf-8', errors='replace') as f:
                for lineno, line in enumerate(f, 1):
                    for name in self._FORBIDDEN_NAMES:
                        if name in line:
                            offenders.append(f'{rel}:{lineno}: {name}')
        self.assertEqual(offenders, [],
                         f'deprecated Kodi API usage found: {offenders}')

    def test_dialog_ok_yesno_single_message_arg(self) -> None:
        # v19 deprecated line2/line3 of Dialog().ok()/yesno(): only the
        # multi-line message parameter should be used.
        pattern = re.compile(r'\.(?:ok|yesno)\(([^)]*)\)')
        offenders = []
        for path in self._active_files():
            rel = os.path.relpath(path, ROOT)
            with open(path, encoding='utf-8', errors='replace') as f:
                for lineno, line in enumerate(f, 1):
                    stripped = line.strip()
                    if stripped.startswith('#'):
                        continue
                    for m in pattern.finditer(stripped):
                        args = [a for a in m.group(1).split(',') if a.strip()]
                        if len(args) > 2:  # heading + message at most
                            offenders.append(f'{rel}:{lineno}: {stripped}')
        self.assertEqual(offenders, [],
                         f'Dialog().ok/yesno with deprecated line2/line3: {offenders}')


if __name__ == '__main__':
    unittest.main()