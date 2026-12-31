# tests/test_wholesale_transfer_is_refused.py
"""A wholesale transfer runs only when the other side has nothing to lose.

The sync menu offered "Forced uploading" and "Forced downloading", and act_sync
ran the wholesale transfer whatever the other side held: a tap that meant "send
my changes" deleted the other box's whole library, because a wholesale upload
replaces the cloud and a wholesale download replaces the local tree. The menu no
longer offers the choice - the run decides from what each side actually holds,
and the only wholesale case left is the recovery of a cloud this box corrupted,
which the user confirms in a dialog.

Run with: python tests/run_all.py
"""
from __future__ import annotations

import os
import unittest
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import context_ex
from resources.lib.constants import (
    TAG_TTL_SVIDDB, TAG_TTL_SYNCAUTO, TAG_TTL_SYNCSENDCH,
)
import resources.lib.services.sync as sync_mod


class _FakeDbx:
    def __init__(self, cloud):
        self.cloud = set(cloud)

    def exists(self, path):
        return path.lstrip('/') in self.cloud

    def Connect(self):
        return True

    def Disconnect(self):
        pass


class _UnreadableDbx(_FakeDbx):
    def exists(self, path):
        raise OSError('probe failed')


class WholesaleCase(helpers.AddonTestCase):

    def _obj(self, fake):
        canned = '#'.join('m%d' % i for i in range(24))
        with mock.patch.object(sync_mod, 'tl', return_value=canned):
            obj = sync_mod.DbxSync()
        obj.dbx = fake
        obj.progress = None
        obj._set_progress = mock.Mock()
        obj._connect = mock.Mock(return_value=True)
        obj._sync_lock = mock.Mock(return_value=True)
        obj._recover_local_tree = mock.Mock()
        obj._recover_remote_tree = mock.Mock()
        obj._disconnect = mock.Mock()
        obj._reconcile_files = mock.Mock(return_value=sync_mod.STYPE_MERGED)
        obj.vdb_upload_full = mock.Mock()
        obj.vdb_download_full = mock.Mock()
        os.makedirs(obj.vdb_sync_loacal_dir, exist_ok=True)
        return obj

    def test_upload_to_a_non_empty_cloud_is_refused(self):
        obj = self._obj(_FakeDbx(['format4', 'index4.base']))
        obj.sync(upload=True)
        obj.vdb_upload_full.assert_not_called()
        obj._reconcile_files.assert_called_once()

    def test_upload_to_an_empty_cloud_publishes(self):
        obj = self._obj(_FakeDbx([]))
        obj.sync(upload=True)
        obj.vdb_upload_full.assert_called_once()

    def test_a_failed_probe_is_not_read_as_an_empty_cloud(self):
        # 'unknown' must not authorize deleting the other box's library.
        obj = self._obj(_UnreadableDbx([]))
        obj.sync(upload=True)
        obj.vdb_upload_full.assert_not_called()
        obj._reconcile_files.assert_called_once()

    def test_a_confirmed_recovery_may_replace_the_cloud(self):
        # The user confirmed a recovery of a cloud this box corrupted: there the
        # replacement is the point, and it is the only wholesale case left.
        obj = self._obj(_FakeDbx(['index4.base']))
        obj.sync(upload=True, confirmed=True)
        obj.vdb_upload_full.assert_called_once()

    def test_download_over_a_local_tree_is_refused(self):
        obj = self._obj(_FakeDbx(['index4.base']))
        path = os.path.join(obj.vdb_sync_loacal_dir, 'tvshows')
        os.makedirs(path, exist_ok=True)
        with open(os.path.join(path, 'ep.strm'), 'w', encoding='utf-8') as stream:
            stream.write('plugin://x')
        obj.sync(download=True)
        obj.vdb_download_full.assert_not_called()
        obj._reconcile_files.assert_called_once()

    def test_download_with_nothing_local_takes_the_cloud(self):
        obj = self._obj(_FakeDbx(['index4.base']))
        obj.sync(download=True)
        obj.vdb_download_full.assert_called_once()

    def test_the_plain_run_is_not_affected(self):
        obj = self._obj(_FakeDbx(['format4', 'index4.base']))
        obj.sync()
        obj.vdb_upload_full.assert_not_called()
        obj.vdb_download_full.assert_not_called()
        obj._reconcile_files.assert_called_once()


class SyncMenuCase(helpers.AddonTestCase):

    def _obj(self):
        obj = context_ex.PlgMain.__new__(context_ex.PlgMain)
        obj.dbx = mock.Mock()
        return obj

    def test_the_sync_menu_offers_no_wholesale_transfer(self):
        obj = self._obj()
        with mock.patch('context_ex.sub_menue',
                        side_effect=[TAG_TTL_SVIDDB, TAG_TTL_SYNCAUTO]) as menu, \
             mock.patch.object(obj, 'act_sync') as act, \
             mock.patch('context_ex.EmgrControl'):
            obj.mnu_dbsync()
        offered = menu.call_args_list[1][0][0]
        self.assertEqual(offered, [TAG_TTL_SYNCAUTO, TAG_TTL_SYNCSENDCH],
                         'the menu still offers a wholesale transfer')
        act.assert_called_once_with(upload=False, download=False, allreports=True,
                                    confirmed=False)
    # the confirmed recovery of a cloud this box corrupted is held by
    # test_plgmain.py::test_mnu_dbsync_unlock_corrupted - it is the only path
    # left that may replace a non-empty cloud, and it comes from a dialog the
    # user answers, not from a menu tap.


if __name__ == '__main__':
    unittest.main()
