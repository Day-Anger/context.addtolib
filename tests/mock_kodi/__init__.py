# tests/mock_kodi/__init__.py
"""Hand-written mocks of Kodi modules for standalone unit tests.

Import order matters: this package must be FIRST on sys.path so that
``import xbmc`` / ``import xbmcvfs`` / ... resolve to these mocks and not
to anything else. The repo root (with ``resources/``) goes second.
"""