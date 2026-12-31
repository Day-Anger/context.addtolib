# tests/test_py38.py
"""Static guards for Python 3.8 compatibility of the addon runtime.

Windows Kodi 21 ships Python 3.8 (other platforms: 3.11), and the test
suite runs on a much newer interpreter - so nothing else catches a 3.9+
API slipping into shipped code (as cancel_futures once did, killing
every bulk sync on Windows). These AST-level checks are the backstop.
Run with: python tests/run_all.py
"""

from __future__ import annotations

import ast
import glob
import os

import helpers


def _runtime_files() -> list:
    files = sorted(glob.glob(os.path.join(helpers.REPO_ROOT, 'resources',
                                          '**', '*.py'),
                             recursive=True))
    for root in ('context.py', 'service.py', 'context_ex.py', 'li.py',
                 'deb.py', 'lfm_service.py'):
        files.append(os.path.join(helpers.REPO_ROOT, root))
    return files


def _parse(path: str) -> ast.Module:
    with open(path, encoding='utf-8-sig') as f:
        return ast.parse(f.read())


#: attribute calls added in 3.9+ (manual allowlist: extend on sight)
BANNED_ATTRS = frozenset({
    'removeprefix', 'removesuffix',  # 3.9 (str)
})

#: whole modules added in 3.9+ (or newer than our floor)
BANNED_MODULES = frozenset({
    'zoneinfo',  # 3.9
    'graphlib',  # 3.9
})


class Py38CompatCase(helpers.AddonTestCase):
    def test_all_files_parse_under_38_grammar(self):
        for path in _runtime_files():
            with open(path, encoding='utf-8-sig') as f:
                src = f.read()
            try:
                ast.parse(src, feature_version=(3, 8))
            except SyntaxError as err:
                self.fail('%s uses post-3.8 syntax: %s' % (path, err))

    def test_all_files_have_future_annotations(self):
        # lazy annotations keep X | None unions unevaluated at runtime
        for path in _runtime_files():
            tree = _parse(path)
            found = any(isinstance(node, ast.ImportFrom)
                        and node.module == '__future__'
                        and any(alias.name == 'annotations'
                                for alias in node.names)
                        for node in ast.walk(tree))
            self.assertTrue(found, '%s lacks future-annotations' % path)

    def test_no_banned_39_apis(self):
        offenders = []
        for path in _runtime_files():
            tree = _parse(path)
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) \
                        and node.attr in BANNED_ATTRS:
                    offenders.append('%s: .%s' % (path, node.attr))
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name.split('.')[0] in BANNED_MODULES:
                            offenders.append('%s: import %s'
                                             % (path, alias.name))
                if isinstance(node, ast.ImportFrom) and node.level == 0 \
                        and node.module \
                        and node.module.split('.')[0] in BANNED_MODULES:
                    offenders.append('%s: from %s import ...'
                                     % (path, node.module))
                if isinstance(node, ast.Call):
                    for kw in node.keywords:
                        if kw.arg == 'cancel_futures':
                            offenders.append('%s: cancel_futures kwarg'
                                             % path)
        self.assertEqual(offenders, [])
