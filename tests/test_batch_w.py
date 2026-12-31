# tests/test_batch_w.py
"""Regression tests for Batch-W (LFM dump fallback, dead Main, struct).

The Main removal and __setattr__ removals are covered by the existing
suite (no caller can reference them); the pins below guard the
contracts. Existing test files are untouched.

Run with:  python tests/run_all.py
"""

from __future__ import annotations

import os
import unittest

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import context_ex  # noqa: E402
import li  # noqa: E402  (root standalone module, like ctx.py does)
import resources.lib.models.li2_ as li2_  # noqa: E402
from resources.lib.kodi.un import addon  # noqa: E402
from resources.lib.services.ctx import ITD_FILE  # noqa: E402
from resources.lib.utils import tools  # noqa: E402


class BatchWImportFallbackCase(helpers.AddonTestCase):
    """bad/missing LFM dump falls back to a live scan instead of raising."""

    def _obj(self):
        return context_ex.PlgMain.__new__(context_ex.PlgMain)

    def test_corrupt_dump_falls_back(self):
        os.makedirs(addon.profile, exist_ok=True)
        with open(os.path.join(addon.profile, ITD_FILE), "wb") as f:
            f.write(b"not a pickle")
        self._obj().import_li(ITD_FILE)  # must not raise

    def test_missing_dump_falls_back(self):
        os.makedirs(addon.profile, exist_ok=True)
        missing = os.path.join(addon.profile, ITD_FILE)
        if os.path.exists(missing):
            os.remove(missing)
        self._obj().import_li(ITD_FILE)  # must not raise


class BatchWDeadMainCase(helpers.AddonTestCase):
    """the dead module-level Main entry stays out."""

    def test_no_main_entry(self):
        self.assertFalse(hasattr(context_ex, "Main"))


class BatchWStructCase(helpers.AddonTestCase):
    """attribute bags keep default setattr semantics."""

    def test_struct_assignment(self):
        for cls in (li._struct, li2_._struct, tools.Struct):
            with self.subTest(cls=cls):
                obj = cls()
                obj.x = 1
                self.assertEqual(obj.x, 1)
                self.assertEqual(obj.__dict__, {"x": 1})


if __name__ == "__main__":
    unittest.main()
