# tests/test_stale_startup_lock_recovery.py
from __future__ import annotations

import os
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import context_ex
import resources.lib.services.srv as srv


class StaleStartupLockRecoveryCase(helpers.AddonTestCase):
    def _paths(self):
        profile = self.profile
        return (
            os.path.join(profile, context_ex.TAG_PAR_STRARTF),
            os.path.join(profile, context_ex.TAG_PAR_STRARTF_OWNER),
            os.path.join(profile, context_ex.TAG_PAR_STRARTF + '.guard'),
        )

    def _write_stale_lock(self):
        lock, owner, guard = self._paths()
        with open(lock, 'w', encoding='utf-8') as stream:
            stream.write('0')
        with open(owner, 'w', encoding='utf-8') as stream:
            stream.write('stale-owner')
        with open(guard, 'w', encoding='utf-8') as stream:
            stream.write('0')
        return lock, owner, guard

    def test_started_recovers_stale_owner_lock(self):
        lock, owner, _guard = self._write_stale_lock()
        obj = object.__new__(context_ex.PlgMain)
        obj.lock_owner_token = ''

        with mock.patch.object(context_ex, 'errord') as error:
            result = obj.started()
        self.assertTrue(result)
        error.assert_not_called()
        self.assertNotEqual(obj.lock_owner_token, 'stale-owner')
        with open(lock, encoding='utf-8') as stream:
            self.assertEqual(stream.read(), '0')
        self.assertTrue(os.path.exists(owner))
        self.assertTrue(obj.started(lock=False))
        self.assertFalse(os.path.exists(lock))
        self.assertFalse(os.path.exists(owner))

    def test_service_remover_clears_stale_owner_lock(self):
        lock, owner, _guard = self._write_stale_lock()

        srv.remover()

        self.assertFalse(os.path.exists(lock))
        self.assertFalse(os.path.exists(owner))

    def test_service_remover_preserves_lock_with_held_guard(self):
        lock, owner, _guard = self._write_stale_lock()
        holder = object.__new__(context_ex.PlgMain)
        self.assertTrue(holder._acquire_startup_guard())
        try:
            srv.remover()
            self.assertTrue(os.path.exists(lock))
            self.assertTrue(os.path.exists(owner))
        finally:
            holder._release_startup_guard()

    def test_foreground_opens_read_only_while_guard_is_held(self):
        lock, _owner, _guard = self._write_stale_lock()
        holder = object.__new__(context_ex.PlgMain)
        self.assertTrue(holder._acquire_startup_guard())
        obj = object.__new__(context_ex.PlgMain)
        obj.background = False
        try:
            with mock.patch.object(context_ex, 'errord') as error:
                result = obj.started()
            self.assertTrue(result, 'the menu must open while the library is busy')
            self.assertTrue(obj.read_only)
            error.assert_not_called()
        finally:
            holder._release_startup_guard()
        self.assertTrue(os.path.exists(lock))

    def test_background_does_not_show_foreground_lock_notification(self):
        self._write_stale_lock()
        holder = object.__new__(context_ex.PlgMain)
        self.assertTrue(holder._acquire_startup_guard())
        obj = object.__new__(context_ex.PlgMain)
        obj.background = True
        try:
            with mock.patch.object(context_ex, 'errord') as error:
                result = obj.started()
            self.assertFalse(result)
            error.assert_not_called()
        finally:
            holder._release_startup_guard()
