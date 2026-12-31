# tests/test_watch_baseline.py
"""A click on any box travels to every box - the baseline is what proves it.

The document is shared and a record in it does not say who changed it, so an
unmark needed an observation: the moment this box saw its own row change.  The
baseline is that memory - identity -> (watched, dateadded of the row) - kept on
the box and never synced, because dateadded is per-box and cannot travel.

With it the rule is symmetric:

* the flag of the SAME row changed here since the last run -> the user acted
  here, the record is stamped with now and wins against any box's record;
* the row was recreated (dateadded changed, a rebuilt library) -> no change is
  reported, so a rescan cannot clear every checkmark everywhere;
* no baseline (first run after the upgrade) -> nothing is reported.

Run with: python tests/run_all.py
"""
from __future__ import annotations

import json
import os
import time
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.sync as sync_mod

FILE = 'show/ep.strm'
OWN = 100.0        # this box's dateadded of the row
OTHER = 200.0      # the row marker a rebuilt library would produce
BOX_A = 'box-a'
BOX_B = 'box-b'


def _rec(watched, uid=None, added=None, ts=0.0, id=-1, is_movie=False):
    rec = {'id': id, 'file': FILE, 'watched': watched, 'position': 0.0,
           'total': 0.0, 'ts': ts, 'is_movie': is_movie}
    if uid is not None:
        rec['uid'] = uid
    if added is not None:
        rec['added'] = added
    return rec


def _make_sync(uid=BOX_A):
    canned = '#'.join('m%d' % i for i in range(24))
    with mock.patch.object(sync_mod, 'tl', return_value=canned):
        obj = sync_mod.DbxSync()
    obj._progress_step = mock.Mock()
    obj._calc_progress_steps = mock.Mock()
    obj.addon_uid = uid
    os.makedirs(obj.vdb_sync_loacal_dir, exist_ok=True)
    return obj


class LocalChangeCase(helpers.AddonTestCase):
    def _write_base(self, obj, base):
        with open(obj.inf_base_path, 'w', encoding='utf-8') as stream:
            json.dump(base, stream)
        obj._watch_base_cache = None

    def test_a_same_row_change_is_an_observation(self):
        obj = _make_sync()
        self._write_base(obj, {FILE: [1, OWN]})
        changes = obj._baseline_changes([_rec(0, uid=BOX_A, added=OWN)], {FILE: OWN})
        self.assertEqual(changes, {FILE})

    def test_a_raise_is_an_observation_too(self):
        obj = _make_sync()
        self._write_base(obj, {FILE: [0, OWN]})
        changes = obj._baseline_changes([_rec(1, uid=BOX_A, added=OWN)], {FILE: OWN})
        self.assertEqual(changes, {FILE})

    def test_a_rebuilt_row_is_not_a_change(self):
        # a clean-and-rescan recreates the row: the marker changes, and the
        # missing flag is the library's loss, not the user's click
        obj = _make_sync()
        self._write_base(obj, {FILE: [1, OWN]})
        changes = obj._baseline_changes([_rec(0, uid=BOX_A, added=OTHER)],
                                           {FILE: OTHER})
        self.assertEqual(changes, set())

    def test_without_a_baseline_nothing_is_reported(self):
        obj = _make_sync()
        obj._watch_base_cache = {}
        changes = obj._baseline_changes([_rec(0, uid=BOX_A, added=OWN)], {FILE: OWN})
        self.assertEqual(changes, set())

    def test_an_unchanged_row_is_not_reported(self):
        obj = _make_sync()
        self._write_base(obj, {FILE: [1, OWN]})
        changes = obj._baseline_changes([_rec(1, uid=BOX_A, added=OWN)], {FILE: OWN})
        self.assertEqual(changes, set())


class RuleCase(helpers.AddonTestCase):
    def test_an_observed_change_beats_a_foreign_record(self):
        obj = _make_sync(BOX_A)
        document = _rec(1, uid=BOX_B, added=OTHER, ts=500.0)   # watch from box B
        own = _rec(0, uid=BOX_A, added=OWN, ts=0.0)            # unmarked here
        observed = 1795670000.0
        winner = obj._flag_rule({FILE: OWN}, True, {FILE: observed})(document, own)
        self.assertIs(winner, own)
        self.assertEqual(winner['watched'], 0)
        self.assertEqual(winner['ts'], observed,
                         'the observation is the clock the merge orders by')

    def test_without_the_observation_the_foreign_record_keeps_its_flag(self):
        obj = _make_sync(BOX_A)
        document = _rec(1, uid=BOX_B, added=OTHER, ts=500.0)
        own = _rec(0, uid=BOX_A, added=OWN, ts=0.0)
        winner = obj._flag_rule({FILE: OWN}, True, {})(document, own)
        self.assertEqual(winner['watched'], 1,
                         'without an observation the document keeps its flag')
        self.assertEqual(winner['uid'], BOX_A,
                         'the row identity stays this box\'s row')

    def test_the_join_with_the_cloud_lets_the_newer_stamp_win(self):
        # the record the local side stamped in the first join is newer than the
        # document's, so the unmark is what gets uploaded
        obj = _make_sync(BOX_A)
        local_side = _rec(0, uid=BOX_A, added=OWN, ts=2000.0)
        cloud = _rec(1, uid=BOX_B, added=OTHER, ts=500.0)
        merged = obj._flag_rule({FILE: OWN}, False)(local_side, cloud)
        self.assertEqual(merged['watched'], 0)


class BaselineFileCase(helpers.AddonTestCase):
    def test_the_baseline_records_the_state_and_the_row(self):
        obj = _make_sync()
        obj._save_watch_base([_rec(0, uid=BOX_A, added=OWN)], {FILE: OWN})
        with open(obj.inf_base_path, encoding='utf-8') as stream:
            saved = json.load(stream)
        self.assertEqual(saved[FILE], [0, OWN])
        obj._watch_base_cache = None
        self.assertEqual(obj._load_watch_base()[FILE], [0, OWN])

    def test_an_unchanged_baseline_is_not_rewritten(self):
        obj = _make_sync()
        obj._save_watch_base([_rec(1, uid=BOX_A, added=OWN)], {FILE: OWN})
        with mock.patch.object(sync_mod.DOS, 'file2', wraps=sync_mod.DOS.file2) as write:
            for _ in range(3):
                obj._save_watch_base([_rec(1, uid=BOX_A, added=OWN)], {FILE: OWN})
        write.assert_not_called()

    def test_a_broken_baseline_does_not_stop_the_run(self):
        obj = _make_sync()
        with open(obj.inf_base_path, 'w', encoding='utf-8') as stream:
            stream.write('{not json')
        obj._watch_base_cache = None
        self.assertEqual(obj._load_watch_base(), {})
