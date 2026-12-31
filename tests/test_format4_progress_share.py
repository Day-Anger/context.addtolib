# tests/test_format4_progress_share.py
"""Every stage of the format-4 merge must get a share of the progress scale.

The merge is driven by the index, so the stages that announce themselves before
their work - the local scan, the cloud scan, the decision - have no item count
to hand the bar. Only the stages with items allocated anything, so the whole format-4 run can read 0%: the scan of the library took 39
seconds and the bar never moved, and the same was true for every background
run of the day.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import os
from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib.constants import Empty
import resources.lib.services.sync as sync_mod


class _FakeProgress:
    """Stand-in for CProgress that records the percentages Kodi would show."""

    def __init__(self, maxnum: int) -> None:
        self.maxnum = maxnum
        self.curnum = 0.0
        self.shown: list[int] = []

    def show(self, *_a, **_k) -> None:
        pass

    def step(self, _msg=Empty, stepv: float = 1) -> None:
        if not self.maxnum:
            return
        self.curnum += stepv
        raw = round(self.curnum / self.maxnum * 100)
        self.shown.append(max(0, min(100, int(raw))))

    def __del__(self) -> None:
        pass


def _sync():
    obj = sync_mod.DbxSync.__new__(sync_mod.DbxSync)
    obj.prog_st_scale = 1000
    obj.prog_step = 0
    obj.prog_st_go = 0
    obj._last_msg = Empty
    obj._last_logged_msg = Empty
    obj.prog_visible = True
    obj.progress_show_always = True
    obj.progress = _FakeProgress(obj.prog_st_scale)
    obj.prog_msgs = ['m%d' % i for i in range(24)]
    return obj


def _real_sync():
    """The real constructor (the scan needs the settings), with a fake bar."""
    canned = '#'.join('m%d' % i for i in range(24))
    with mock.patch.object(sync_mod, 'tl', return_value=canned):
        obj = sync_mod.DbxSync()
    obj.progress = _FakeProgress(obj.prog_st_scale)
    obj.prog_visible = True
    obj.progress_show_always = True
    return obj


class Format4ProgressShareCase(helpers.AddonTestCase):

    def test_a_stage_announced_without_a_count_still_gets_a_share(self):
        obj = _sync()
        obj._format4_stage('scan_local')
        self.assertGreater(obj.prog_step, 0.0,
                           'a stage with no known item count got no share')
        self.assertGreater(obj.progress.shown[-1], 0,
                           'the bar stayed at 0% for the whole scan stage')

    def test_every_stage_of_the_run_moves_the_bar(self):
        obj = _sync()
        seen = {}
        for stage, count in (('scan_local', 0), ('scan_cloud', 0),
                             ('decide', 0), ('download', 3), ('upload', 2)):
            obj._format4_stage(stage, count)
            seen[stage] = obj.progress.shown[-1]
        self.assertTrue(all(value > 0 for value in seen.values()),
                        f'bar at each stage: {seen}')
        self.assertEqual(list(seen.values()), sorted(seen.values()),
                         f'the bar went backwards: {seen}')

    def test_the_stage_allocations_stay_inside_the_scale(self):
        obj = _sync()
        for stage, count in (('scan_local', 0), ('scan_cloud', 0),
                             ('decide', 0), ('download', 900),
                             ('upload', 900), ('delete', 900)):
            obj._format4_stage(stage, count)
            for _ in range(3):
                obj._format4_step()
        self.assertLessEqual(obj.prog_st_go, obj.prog_st_scale,
                             'the stages together spent more than the scale')
        self.assertGreaterEqual(obj.prog_step, 0.0,
                                'a later stage got a negative step')

    def test_the_scan_share_is_walked_over_the_files_it_hashes(self):
        # The scan is the biggest phase of the run (54 s on the owner box for
        # 2094 rows, 6.04 s here for 1608 files), so when its size is known it
        # walks its own part of the bar file by file instead of taking one
        # nominal step and standing still for a minute.
        obj = _sync()
        obj._format4_stage('scan_local', 2000)
        for _ in range(2000):
            obj._format4_step()
        self.assertGreater(obj.progress.shown[-1], 50,
                           'the scan walked less than half the bar: %d%%'
                           % (obj.progress.shown[-1],))

    def test_the_bar_reaches_100_only_after_the_commit(self):
        # The index is the commit point: a run that transferred every file but
        # did not write the index did not finish, so the last share of the bar
        # belongs to the commit and not to the last transferred directory.
        obj = _sync()
        for stage, count in (('scan_local', 200), ('scan_cloud', 0),
                             ('decide', 0), ('download', 3), ('upload', 2),
                             ('delete', 1)):
            obj._format4_stage(stage, count)
            for _ in range(count):
                obj._format4_step()
        self.assertLess(obj.progress.shown[-1], 100,
                        'the bar reached 100%% before the index was written: %d%%'
                        % (obj.progress.shown[-1],))
        obj._format4_stage('commit', 1)
        self.assertLess(obj.progress.shown[-1], 100,
                        'the commit stage took the whole bar before the commit ran')
        obj._format4_step()
        self.assertEqual(obj.progress.shown[-1], 100,
                         'the bar did not reach 100%% at the commit')

    def test_the_commit_stage_has_a_message_of_its_own(self):
        # The stage messages are the only thing the user reads while the merge
        # runs; a commit that shows the message of the stage before it looks
        # like the run is still transferring files.
        obj = _sync()
        obj._format4_stage('commit', 1)
        self.assertEqual(obj._last_msg, 'm23')

    def test_a_stage_with_items_keeps_a_per_item_share(self):
        # the nominal share of the stages before it must not eat the budget
        # of a stage that has real work: with 100 directories the download
        # stage still walks most of the scale
        obj = _sync()
        for stage in ('scan_local', 'scan_cloud', 'decide'):
            obj._format4_stage(stage)
        obj._format4_stage('download', 100)
        remaining = obj.prog_st_scale - obj.prog_st_go
        self.assertGreater(obj.prog_step * 100, remaining * 0.5,
                           'the download stage was left with almost nothing')

    def test_the_scan_hook_accepts_the_name_the_scan_hands_it(self):
        # The scan hands its callback the file it saw; the hook takes a count.
        # Handing the hook straight to the scan made the name the count, and the
        # bar multiplied a float by a string and the run died there.
        obj = _sync()
        obj._format4_stage('scan_local', 2)
        before = obj.progress.shown[-1]
        obj._format4_step('show/a.strm')
        self.assertGreater(obj.progress.shown[-1], before,
                           'the hook was handed a name and stepped nothing')

    def test_the_scan_walks_the_bar_over_the_files_it_hands_the_hook(self):
        obj = _real_sync()
        os.makedirs(obj.vdb_sync_loacal_dir, exist_ok=True)
        for name in ('a.strm', 'b.strm'):
            with open(os.path.join(obj.vdb_sync_loacal_dir, name), 'w',
                      encoding='utf-8') as stream:
                stream.write('plugin://test')
        obj._format4_stage('scan_local', 2)
        before = obj.progress.shown[-1]
        obj._scan_local_meta(on_file=obj._format4_step)
        self.assertGreater(obj.progress.shown[-1], before,
                           'the scan handed the hook its files and the bar stood still')


if __name__ == '__main__':
    import unittest

    unittest.main()
