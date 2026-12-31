# tests/test_packaging_contract_batch.py
"""Regression tests for release archive exclusions."""
from __future__ import annotations

import json
from pathlib import Path

import helpers

helpers.setup_syspath()
helpers.setup_argv()

ROOT = Path(helpers.REPO_ROOT)


class PackagingContractCase(helpers.AddonTestCase):
    def test_audit_document_is_not_shipped(self):
        manifest = json.loads(
            (ROOT / "build_exclusions.json").read_text(encoding="utf-8")
        )
        self.assertIn("1.md", manifest["files"])

    def test_vcs_metadata_is_not_shipped(self):
        """kodi-addon-checker rejects a shipped VCS metadata file.

        the archive carried .gitattributes and the
        checker answered "Found non whitelisted file ending in filename
        .gitattributes" - the only ERROR in the run, the rest were warnings.
        """
        manifest = json.loads(
            (ROOT / "build_exclusions.json").read_text(encoding="utf-8")
        )
        for name in ('.gitignore', '.gitattributes'):
            self.assertIn(name, manifest['files'])
            self.assertNotIn(name, manifest['dirs'])


if __name__ == "__main__":
    import unittest

    unittest.main()
