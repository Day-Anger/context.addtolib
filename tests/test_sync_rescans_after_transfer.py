# tests/test_sync_rescans_after_transfer.py
"""A run that wrote library files must make Kodi scan them.

the sync wrote the library (or tried to),
Kodi kept an empty library, and nothing told it to look again.  Kodi shows
what it has scanned - a .strm that appears on disk is invisible until the
video library is updated.  The scan is started by the sync run itself, after
the commit and WITHOUT waiting: the walk of a big library takes minutes and
the cloud lock has to be released before that.

The format-4 branch makes no GUI calls of its own - it only reports that the
local tree changed; the orchestrator decides what to do with that.

Run with: python tests/run_all.py
"""

from __future__ import annotations

from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.sync as sync_mod
from resources.lib.repositories.pack import PackManifest


class _Branch:
    """The format-4 branch double: it reports what the merge did."""

    def __init__(self, local_changed: bool, mode: int) -> None:
        self.local_changed = local_changed
        self.mode = mode

    def local_index(self):
        return None

    def cloud_index(self):
        return PackManifest()

    def merge(self, *_a, **_k):
        return self.mode


def _sync(branch: _Branch):
    obj = sync_mod.DbxSync.__new__(sync_mod.DbxSync)
    obj.dbx = object()
    obj.vdb_sync_loacal_dir = 'LIB'
    obj.vdb_sync_loacal_pr_dir = 'profile'
    obj.vdb_template = None
    obj.vdb_lil_dir = 'LIB'
    obj.mov_folder = 'Movies'
    obj.tvs_folder = 'TV Shows'
    obj._format4_stage = lambda *_a, **_k: None
    obj._format4_step = lambda *_a, **_k: None
    obj._scan_local_meta = lambda on_file=None: ({}, {}, set())
    obj.last_added = []
    obj.last_removed = []
    return obj


class RescanCase(helpers.AddonTestCase):
    def _run(self, local_changed: bool, mode: int = sync_mod.STYPE_MERGED):
        branch = _Branch(local_changed, mode)
        obj = _sync(branch)
        with mock.patch.object(sync_mod.sync_format4, 'Format4Sync',
                               return_value=branch), \
                mock.patch.object(sync_mod.GUI, 'lib_update') as update:
            result = obj._reconcile_files()
        return result, update

    def test_a_transfer_that_landed_starts_the_scan(self):
        result, update = self._run(local_changed=True)
        self.assertEqual(result, sync_mod.STYPE_MERGED)
        update.assert_called_once_with(wait=False)

    def test_a_run_that_changed_nothing_does_not_scan(self):
        result, update = self._run(local_changed=False)
        self.assertEqual(result, sync_mod.STYPE_MERGED)
        update.assert_not_called()

    def test_a_refused_run_does_not_scan(self):
        # -3 is "nothing is applied": there is nothing to look at
        result, update = self._run(local_changed=True, mode=-3)
        self.assertEqual(result, -3)
        update.assert_not_called()


if __name__ == '__main__':
    import unittest
    unittest.main()
