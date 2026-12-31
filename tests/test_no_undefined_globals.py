# tests/test_no_undefined_globals.py
"""Every global name a module references must actually exist.

, twice in one evening:
  NameError: name 'xbmc' is not defined            (context_ex, my own change)
  NameError: name 'TAG_PAR_SCRIPT_ID' is not defined (context_ex, same line)
context_ex.py imported neither, so the diagnostics that were supposed to make
a problem visible raised instead - and the older xbmc.log in
release_lock_if_owned was a live landmine on the same cause.  Nothing in the
suite exercised those paths, so the suite was no protection at all.

This walks each module's symbol table and resolves every free/global name
against the imported module plus builtins.  It is the cheap stand-in for
pyflakes on the modules where a NameError would be silent until production.
"""
from __future__ import annotations

import builtins
import importlib
import os
import symtable
import unittest

import helpers

helpers.setup_syspath()
helpers.setup_argv()

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Every runtime module, not a hand-picked few: the first version of this guard
# covered seven modules and still let `cp_totalse` through in call.py, which
# had been breaking watched-position recording on playback all along.
#
# Scope is what the addon actually ships.  An earlier version walked the repo
# root and imported build_zip.py as a side effect, which built an archive.
ROOT_MODULES = ('context', 'context_ex', 'service', 'li', 'lfm_service', 'deb')
PACKAGE = 'resources'


def _runtime_modules():
    names = list(ROOT_MODULES)
    package_root = os.path.join(REPO, PACKAGE)
    for root, dirs, files in os.walk(package_root):
        dirs[:] = [d for d in dirs if d not in ('__pycache__', 'tests')]
        for name in files:
            if not name.endswith('.py'):
                continue
            rel = os.path.relpath(root, REPO)
            stem = os.path.join(*(rel.split(os.sep) + [name[:-3]]))
            names.append(stem.replace(os.sep, '.'))
    return sorted(set(names))


def referenced_globals(source: str) -> set:
    """Names a module reads from module scope without binding them."""
    found = set()

    def walk(table):
        for symbol in table.get_symbols():
            # a name bound in this scope (assignment, def, import) is not a
            # free reference; module-level imports show up as globals with
            # is_imported() set, so both flags matter
            if (symbol.is_global()
                    and not symbol.is_assigned()
                    and not symbol.is_imported()):
                found.add(symbol.get_name())
        for child in table.get_children():
            walk(child)

    walk(symtable.symtable(source, '<module>', 'exec'))
    return found


class UndefinedGlobalsCase(unittest.TestCase):
    def test_no_module_references_an_undefined_global(self):
        problems = []
        checked = 0
        for name in _runtime_modules():
            try:
                module = importlib.import_module(name)
            except Exception as error:
                # an unimportable module is a different defect; report it
                # rather than skipping it silently
                problems.append('%s: import failed (%s)' % (name, error))
                continue
            path = getattr(module, '__file__', None)
            if not path or not os.path.isfile(path):
                problems.append('%s: no source file' % name)
                continue
            with open(path, encoding='utf-8') as stream:
                source = stream.read()
            namespace = set(dir(module)) | set(dir(builtins))
            for symbol in sorted(referenced_globals(source)):
                if symbol not in namespace:
                    problems.append('%s: undefined global %r' % (name, symbol))
            checked += 1
        self.assertEqual(problems, [], '\n'.join(problems))
        self.assertGreater(checked, 20, 'module discovery found too little')

    def test_context_ex_imports_the_names_it_logs_with(self):
        import context_ex
        self.assertTrue(hasattr(context_ex, 'xbmc'))
        self.assertTrue(hasattr(context_ex, 'TAG_PAR_SCRIPT_ID'))

    def test_call_module_has_no_stray_names(self):
        # the typo that shipped: a total-time local that never existed
        import resources.lib.models.call as call_mod
        self.assertTrue(hasattr(call_mod, 'call_strm'))
        with open(call_mod.__file__, encoding='utf-8') as stream:
            self.assertNotIn('cp_totalse', stream.read())

    def test_the_guard_itself_detects_an_undefined_name(self):
        # a guard that cannot fail is not a guard
        snippet = 'def f():\n    return xbmc.log("hi") + TAG_PAR_SCRIPT_ID\n'
        names = referenced_globals(snippet)
        namespace = {'TAG_PAR_SCRIPT_ID'}          # only one of the two bound
        missing = names - namespace - set(dir(builtins))
        self.assertEqual(missing, {'xbmc'})

    def test_the_guard_ignores_locals_and_imports(self):
        snippet = ('import os\n'
                   'def f(os):\n'
                   '    local = 1\n'
                   '    return os.path, local\n')
        self.assertNotIn('os', referenced_globals(snippet))
