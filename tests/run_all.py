# tests/run_all.py
"""Run the full context.addtolib test suite (stdlib unittest only).

Usage:
    python tests/run_all.py

Discovers every ``test_*.py`` in this directory. No third-party deps:
the Kodi modules are mocked by ``tests/mock_kodi/``.
"""

from __future__ import annotations

import os
import sys
import unittest

import helpers

helpers.setup_syspath()
helpers.setup_argv()

if __name__ == "__main__":
    loader = unittest.TestLoader()
    suite = loader.discover(os.path.dirname(os.path.abspath(__file__)), pattern="test_*.py")
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)