# tests/test_localization_files.py
"""The language files must stay in the layout Kodi expects.

Kodi looks a string up by its ENGLISH text (the msgid) and takes the
translation from the msgstr.  A file that carries the translation in the
msgid as well is not found: Kodi falls back to en_gb and the user sees
English in the middle of a translated dialog.
"""

from __future__ import annotations

import os
import unittest

import helpers

helpers.setup_syspath()
helpers.setup_argv()

LANG_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    'resources', 'language')
LANGUAGES = ('en_gb', 'ru_ru', 'es_es')


def _unquote(text: str) -> str:
    text = text.strip()
    if text.startswith('"') and text.endswith('"'):
        text = text[1:-1]
    return (text.replace('\\"', '"').replace('\\n', '\n')
                .replace('\\\\', '\\'))


def parse_po(path: str) -> dict:
    """{msgctxt: (msgid, msgstr)} of a po file.

    A blank line ends an entry, but gettext does not insist on it: the
    next msgctxt starts a new entry even when the blank line is missing.
    """
    out: dict = {}
    ctxt = msgid = msgstr = None
    field = None

    def flush():
        nonlocal ctxt, msgid, msgstr
        if ctxt is not None or msgid is not None:
            out[ctxt or ''] = (msgid or '', msgstr or '')
        ctxt = msgid = msgstr = None

    with open(path, encoding='utf-8') as fh:
        for raw in fh:
            line = raw.strip()
            if not line:
                flush()
                field = None
                continue
            if line.startswith('#'):
                continue
            if line.startswith('msgctxt '):
                flush()
                ctxt = _unquote(line[8:]); field = 'c'
            elif line.startswith('msgid '):
                flush()
                msgid = _unquote(line[6:]); field = 'i'
            elif line.startswith('msgstr '):
                msgstr = _unquote(line[7:]); field = 's'
            elif line.startswith('"'):
                if field == 'c':
                    ctxt += _unquote(line)
                elif field == 'i':
                    msgid += _unquote(line)
                elif field == 's':
                    msgstr += _unquote(line)
    flush()
    return out


class LocalizationFileCase(unittest.TestCase):

    def _po(self, lang: str) -> dict:
        return parse_po(os.path.join(
            LANG_DIR, 'resource.language.%s' % lang, 'strings.po'))

    def test_every_language_has_the_same_strings(self):
        en = self._po('en_gb')
        for lang in ('ru_ru', 'es_es'):
            other = self._po(lang)
            missing = sorted(set(en) - set(other))
            self.assertEqual(missing, [],
                             '%s is missing %s' % (lang, missing[:5]))
            extra = sorted(set(other) - set(en))
            self.assertEqual(extra, [],
                             '%s has strings en_gb does not: %s'
                             % (lang, extra[:5]))

    def test_the_msgid_is_the_english_text_in_every_language(self):
        # Kodi looks the string up by the english text - a translation in
        # the msgid is not found and the user reads english in the middle
        # of a translated dialog
        en = self._po('en_gb')
        for lang in ('ru_ru', 'es_es'):
            other = self._po(lang)
            for ctxt, (msgid, _msgstr) in en.items():
                if not msgid:
                    continue
                self.assertEqual(
                    other[ctxt][0], msgid,
                    '%s: the msgid of %s is not the english text' % (lang, ctxt))

    def test_the_translation_is_not_empty(self):
        en = self._po('en_gb')
        for lang in ('ru_ru', 'es_es'):
            other = self._po(lang)
            empty = sorted(ctxt for ctxt, (msgid, _s) in en.items()
                           if msgid and not other[ctxt][1])
            self.assertEqual(empty, [],
                             '%s has no translation for %s' % (lang, empty[:5]))


if __name__ == '__main__':
    unittest.main()
