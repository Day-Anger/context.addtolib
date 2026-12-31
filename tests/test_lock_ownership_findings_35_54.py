# tests/test_lock_ownership_findings_35_54.py
"""Regression tests for owner-fenced startup lock cleanup."""

from __future__ import annotations

import os
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import context_ex
import lfm_service
import resources.lib.services.ctx as ctx
import resources.lib.services.srv as srv


class LockOwnershipCase(helpers.AddonTestCase):
    def _lock_paths(self):
        lock = os.path.join(self.profile, context_ex.TAG_PAR_STRARTF)
        owner = os.path.join(self.profile, context_ex.TAG_PAR_STRARTF_OWNER)
        return lock, owner

    def test_new_lock_has_owner_sidecar_and_rejects_replaced_owner(self):
        obj = object.__new__(context_ex.PlgMain)
        obj.lock_owner_token = ''
        lock, owner = self._lock_paths()

        self.assertTrue(obj.started())
        self.assertTrue(os.path.exists(owner))
        with open(owner, 'w', encoding='utf-8') as stream:
            stream.write('another-process')

        self.assertTrue(obj.started(lock=False))
        self.assertTrue(os.path.exists(lock))
        self.assertTrue(os.path.exists(owner))

    def test_service_remover_preserves_lock_with_live_owner(self):
        lock, owner = self._lock_paths()
        with open(lock, 'w', encoding='utf-8') as stream:
            stream.write('0')
        with open(owner, 'w', encoding='utf-8') as stream:
            stream.write('another-process')

        srv.remover()

        self.assertTrue(os.path.exists(lock))
        self.assertTrue(os.path.exists(owner))

    def test_entry_error_does_not_delete_foreign_owner_lock(self):
        lock, owner = self._lock_paths()
        with open(lock, 'w', encoding='utf-8') as stream:
            stream.write('0')
        with open(owner, 'w', encoding='utf-8') as stream:
            stream.write('another-process')
        with mock.patch.object(ctx, 'main', side_effect=RuntimeError('boom')):
            with mock.patch.object(ctx, 'profile', self.profile):
                with mock.patch('deb.addraise'):
                    ctx.run()

        self.assertTrue(os.path.exists(lock))
        self.assertTrue(os.path.exists(owner))

    def test_lfm_error_keeps_foreign_owner_lock(self):
        lock, owner = self._lock_paths()
        with open(lock, 'w', encoding='utf-8') as stream:
            stream.write('0')
        with open(owner, 'w', encoding='utf-8') as stream:
            stream.write('another-process')
        with mock.patch.object(context_ex, 'PlgMain',
                               side_effect=RuntimeError('boom')) as plg:
            plg.last_lock_token = 'another-process'
            plg.release_lock_if_owned.return_value = False
            with mock.patch('deb.addraise'):
                lfm_service.starter()

        self.assertTrue(os.path.exists(lock))
        self.assertTrue(os.path.exists(owner))


if __name__ == '__main__':
    import unittest
    unittest.main()
