# tests/helpers.py
"""Shared test infrastructure for the context.addtolib test suite.

- Puts ``tests/mock_kodi/`` FIRST on sys.path (so ``import xbmc`` etc.
  resolve to the mocks) and the repo root second (for ``resources``).
- Sets ``sys.argv`` so modules that read it at import time (call.py)
  work.
- ``AddonTestCase`` gives every test a fresh temp profile, a clean mock
  state, and default addon settings (mirroring resources/settings.xml).
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
MOCK_DIR = os.path.join(TESTS_DIR, "mock_kodi")
REPO_ROOT = os.path.dirname(TESTS_DIR)


def setup_syspath() -> None:
    """mock_kodi first (wins for xbmc* imports), repo root second."""
    if REPO_ROOT not in sys.path:
        sys.path.insert(0, REPO_ROOT)
    if MOCK_DIR not in sys.path:
        sys.path.insert(0, MOCK_DIR)


def setup_argv(argv=None) -> None:
    """call.py reads sys.argv[1] at import time (HANDLE)."""
    sys.argv[:] = list(argv) if argv is not None else ["test.py", "0"]


# Defaults mirror resources/settings.xml (values as Kodi stores them).
DEFAULT_SETTINGS = {
    # general
    "bgupd": True,
    "callurl": True,
    "detvidext": True,
    "lnktimeout": 20,
    # appearance
    "useskins": True,
    "dimbckg": True,
    "skin": "Default",
    "colorize": True,
    "mnucolor": "darkorange",
    "addupd": False,
    "mnuitmnum": 8,
    "setpage": 1,  # mirrors resources/settings.xml default
    # library
    "libpath": "Default",
    "fldrmov": "Movies",
    "fldrtvs": "TV Shows",
    # playback
    "playbcont": True,
    "pbmethod": "Predefined",
    "usenowplay": True,
    "nowplaytime": 10,
    "dedlptime": 360,
    "posupd": 10,
    "possleep": 60,
    "waitbseek": 3,
    "autores": False,
    "resdlg": True,
    "wchf": True,
    "wperc": 92,
    # updates
    "silentupd": True,
    "autoupdsrc": True,
    "autoupdall": True,
    "startupshad": True,
    "allowshadow": True,
    "autime": 180,
    "norepauto": True,
    "noreprawauto": True,
    "hideaupd": False,
    # backup
    "fastbckp": True,
    "saveonrest": True,
    "bkuppath": "Default",
    "bkupremold": True,
    "bkupnum": 3,
    "bkupstartup": True,
    "bkupauto": True,
    "bkuptime": 360,
    "hidebckprgs": True,
    # dropbox (deferred — all dormant)
    "acsstkn": False,
    "syncprovider": 0,  # 0 = Google Drive, 1 = Dropbox
    "DBXAPPKEY": "",
    "GDCLIENTID": "",
    "GDCLIENTSECRET": "",
    "relayhost": "",
    "usesync": False,
    "strtupsync": False,
    "autosync": False,
    "autosynctime": 10,
    "usews": False,
    "autows": False,
    "sylimittime": 5,
    "sylimitcount": 3,
    "jsival": 5,
    # service
    "srvstatusv": False,
    "srvstatus": "not defined",
    "usesrv": True,
    "uselfm": False,
    # settings.xml action buttons (kept in sync with settings.xml;
    # actcolor/actskin receive values via setSetting from act_chcolor/act_reskin)
    "actupdvl": "",
    "actclnvl": "",
    "actskin": "",
    "actcolor": "",
    "actreslibp": "",
    "actchnnow": "",
    "actrenamer": "",
    "actbackup": "",
    "actrestlib": "",
    "actresbup": "",
    "actremallbu": "",
    "actdbxconnect": "",
    "actdbxdisconn": "",
    "actstopsrv": "",
    "actstartsrv": "",
}


class AddonTestCase(unittest.TestCase):
    """Base class: fresh temp profile + clean mock state per test."""

    def setUp(self) -> None:
        setup_syspath()

        # call.py and the entry-point modules read argv at import time.  Keep
        # the runner's argv isolated as well as the Kodi mock state.
        saved_argv = list(sys.argv)
        self.addCleanup(lambda: sys.argv.__setitem__(slice(None), saved_argv))
        setup_argv()

        import xbmc
        import xbmcaddon
        import xbmcgui
        import xbmcplugin
        import xbmcvfs

        xbmc._reset_all()
        # Kodi mutation tests must state their response explicitly.  Keep a
        # successful default for legacy tests that only assert the command;
        # individual tests override these keys with an error envelope.
        xbmc._jsonrpc_responses["VideoLibrary.SetMovieDetails"] = (
            '{"jsonrpc":"2.0","result":"OK","id":1}'
        )
        xbmc._jsonrpc_responses["VideoLibrary.SetEpisodeDetails"] = (
            '{"jsonrpc":"2.0","result":"OK","id":1}'
        )
        xbmcgui._reset_all()
        xbmcaddon._reset_all()
        xbmcvfs._reset_all()
        xbmcplugin._reset_all()

        # The library-write marks are run state: a test must not inherit the
        # marks of the test before it.
        from resources.lib.utils import tools
        tools.clear_library_writes()

        # fresh temp profile
        self._tmp = tempfile.mkdtemp(prefix="atl_test_")
        self.addCleanup(shutil.rmtree, self._tmp, ignore_errors=True)

        profile = os.path.join(self._tmp, "profile", "addon_data", "context.addtolib")
        os.makedirs(profile, exist_ok=True)
        home = os.path.join(self._tmp, "home")
        os.makedirs(home, exist_ok=True)
        addon_dir = os.path.join(home, "addons", "context.addtolib")
        os.makedirs(addon_dir, exist_ok=True)

        xbmcvfs._set_special_mapping({
            "special://profile/": os.path.join(self._tmp, "profile"),
            "special://home/": home,
            "special://masterprofile/": os.path.join(self._tmp, "masterprofile"),
            "special://temp/": os.path.join(self._tmp, "temp"),
            "special://xbmc/": os.path.join(self._tmp, "xbmc"),
        })
        xbmcaddon._set_addon_info({
            "path": addon_dir + os.sep,
            "profile": "special://profile/addon_data/context.addtolib/",
        })
        xbmcaddon._set_settings(dict(DEFAULT_SETTINGS))

        # reset CAddon singletons so each test re-reads the fresh settings,
        # then restore the caller's singletons after the test.
        from resources.lib.kodi.addon import CAddon
        old_addon = CAddon._addon_instance
        old_settings = CAddon._settings_instance
        self.addCleanup(setattr, CAddon, '_addon_instance', old_addon)
        self.addCleanup(setattr, CAddon, '_settings_instance', old_settings)
        CAddon._addon_instance = None
        CAddon._settings_instance = None

        # These modules are process-global in the real Kodi runtime too.
        # Several tests reload or mutate them, so snapshot before the test
        # body and restore through addCleanup even when setUp later fails.
        import li
        import resources.lib.models.li2_ as li2_model
        import resources.lib.services.ctx as ctx
        module_state = (
            (ctx, 'items'),
            (li, 'DETVIDEXT'),
            (li2_model, 'DETVIDEXT'),
        )
        for module, name in module_state:
            self.addCleanup(setattr, module, name, getattr(module, name))
        ctx.items = None
        li.DETVIDEXT = bool(DEFAULT_SETTINGS['detvidext'])
        li2_model.DETVIDEXT = False

        self.profile = profile
        self.home = home
        self.addon_dir = addon_dir

    # --- convenience helpers -------------------------------------------
    def set_setting(self, key, value) -> None:
        import xbmcaddon
        xbmcaddon._settings[key] = value

    def jsonrpc(self, substring: str, response: str) -> None:
        """Register a canned JSON-RPC response (matched by substring)."""
        import xbmc
        xbmc._jsonrpc_responses[substring] = response

    def infolabel(self, label: str, value: str) -> None:
        import xbmc
        xbmc._infolabels[label] = value

    def dialog_return(self, method: str, value) -> None:
        """Configure a return value for a xbmcgui dialog method."""
        import xbmcgui
        xbmcgui._dialog_returns[method] = value

    def register_vfs(self, path: str) -> None:
        """Make a virtual (smb:// etc.) path 'exist' in the xbmcvfs mock."""
        import xbmcvfs
        xbmcvfs._register_vfs_path(path)

    def fail_mkdirs(self, prefix: str) -> None:
        """Make xbmcvfs.mkdirs raise for paths under prefix."""
        import xbmcvfs
        xbmcvfs._fail_mkdirs(prefix)