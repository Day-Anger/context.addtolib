# tests/test_harness_contract_batch.py
"""Regression coverage for isolated test state and deterministic oracles."""

from __future__ import annotations

import sys
import unittest
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import li
import resources.lib.models.li2_ as li2_model
import resources.lib.services.ctx as ctx
import resources.lib.services.relay as relay
import resources.lib.services.sync as sync_mod
from resources.lib import common


class HarnessIsolationCase(helpers.AddonTestCase):
    def test_addon_test_case_restores_process_and_module_state(self):
        probe = helpers.AddonTestCase()
        saved_argv = list(sys.argv)
        saved_items = ctx.items
        saved_li_detvidext = li.DETVIDEXT
        saved_model_detvidext = li2_model.DETVIDEXT

        probe.setUp()
        try:
            ctx.items = object()
            li.DETVIDEXT = not saved_li_detvidext
            li2_model.DETVIDEXT = not saved_model_detvidext
            sys.argv[:] = ['leaked.py', '999']
        finally:
            probe.doCleanups()

        self.assertEqual(sys.argv, saved_argv)
        self.assertIs(ctx.items, saved_items)
        self.assertEqual(li.DETVIDEXT, saved_li_detvidext)
        self.assertEqual(li2_model.DETVIDEXT, saved_model_detvidext)


class ProviderOracleCase(helpers.AddonTestCase):
    def _make(self, provider):
        self.set_setting('syncprovider', provider)
        canned = '#'.join('m%d' % index for index in range(24))
        with mock.patch.object(sync_mod, 'tl', return_value=canned):
            return sync_mod.DbxSync()



class DeterministicEnvironmentCase(unittest.TestCase):
    def test_backup_vectors_use_an_injected_clock(self):
        fixed = (2026, 9, 4, 12, 0, 0, 0, 0, 0)
        vectors = {
            'atl.backup.26-09-04.12-30-00.CN.zip':
                ('2026', '09', '04', '12', '30', '00', 'CN'),
            'atl.backup.27-08-21.12-30-00.CN.zip':
                ('2021', '08', '27', '12', '30', '00', 'CN'),
            'atl.backup.26-12-15.12-30-00.CN.zip':
                ('2015', '12', '26', '12', '30', '00', 'CN'),
        }
        with mock.patch.object(common.time, 'localtime', return_value=fixed):
            for name, expected in vectors.items():
                with self.subTest(name=name):
                    self.assertEqual(common.parse_backupname(name), expected)

    def test_lan_helpers_are_injectable_and_offline_safe(self):
        with mock.patch.object(
            relay.LANIP, 'get_all_valid_lan_ips',
            return_value=['192.168.50.7', '10.0.0.8'],
        ):
            self.assertEqual(relay.lan_ips(), ['192.168.50.7', '10.0.0.8'])
            self.assertEqual(relay.lan_ip(), '192.168.50.7')
        with mock.patch.object(relay, 'lan_ips', return_value=[]):
            self.assertEqual(relay.lan_ip(), '127.0.0.1')


if __name__ == '__main__':
    unittest.main()
