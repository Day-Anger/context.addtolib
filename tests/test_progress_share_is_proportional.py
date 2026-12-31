# tests/test_progress_share_is_proportional.py
"""A stage gets its share of the bar in proportion to its items, and a stage
whose count is unknown when it is announced keeps a nominal floor.

the local scan took 950 of the 1000
and every stage after it computed a share of zero, so the bar stood at 95% from
the scan to the commit - the decision, the cloud scan and the index write each
moved the bar by nothing.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib.constants import Empty
import resources.lib.services.sync as sync_mod


class _FakeProgress:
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


def _sync() -> sync_mod.DbxSync:
    obj = sync_mod.DbxSync.__new__(sync_mod.DbxSync)
    obj.prog_st_scale = 1000
    obj.prog_step = 0
    obj.prog_st_go = 0
    obj._scale_floor = 0
    obj._last_msg = Empty
    obj._last_logged_msg = Empty
    obj.prog_visible = True
    obj.progress_show_always = True
    obj.progress = _FakeProgress(obj.prog_st_scale)
    obj.prog_msgs = ['m%d' % i for i in range(24)]
    return obj


STAGES = ('scan_local', 'scan_cloud', 'decide', 'download', 'upload',
          'delete', 'commit')


class ProportionalShareCase(helpers.AddonTestCase):

    def test_the_stages_together_are_exactly_the_scale(self):
        # Every stage announced without a count walks its own floor, so the
        # seven stages together spend the scale and nothing more.
        obj = _sync()
        for stage in STAGES:
            obj._format4_stage(stage)
            if stage == 'commit':
                # The commit announcement only shows the message; the commit
                # itself is the step that closes the bar.
                obj._format4_step()
        self.assertAlmostEqual(obj.prog_st_go, obj.prog_st_scale, places=6,
                               msg='the shares did not add up to the scale')

    def test_a_stage_with_many_items_does_not_take_everything_the_bar_has_left(self):
        # The defect the live log showed: the scan took the whole remaining bar
        # and every stage after it got a share of zero.
        obj = _sync()
        obj._format4_stage('scan_local', 2000)
        for _ in range(2000):
            obj._format4_step()
        self.assertLess(obj.prog_st_go, obj.prog_st_scale,
                        'the scan took the whole scale')
        for stage in ('scan_cloud', 'decide', 'commit'):
            obj._format4_stage(stage)
            self.assertGreater(obj.prog_step, 0.0,
                               f'{stage} was left with nothing after the scan')

    def test_a_stage_with_no_items_gets_the_nominal_share_of_what_is_left(self):
        # Every stage announced without a count is worth the same floor, so the
        # five stages from the decision to the commit split what is left evenly.
        obj = _sync()
        obj._format4_stage('decide')
        self.assertAlmostEqual(obj.prog_st_go, obj.prog_st_scale / 5.0, places=6,
                               msg='an unknown-count stage did not walk its floor')

    def test_a_stage_with_items_gets_more_than_its_floor(self):
        obj = _sync()
        obj._format4_stage('download', 100)
        walked = obj.prog_step * (100 + sync_mod.DbxSync._format4_stage_floor)
        self.assertGreater(walked, obj.prog_st_scale / 5.0,
                           'a stage with 100 items was worth no more than an '
                           'unknown one')

    def test_the_floor_of_an_unknown_count_stage_is_not_eaten_by_a_big_stage(self):
        obj = _sync()
        obj._format4_stage('scan_local', 5000)
        for _ in range(5000):
            obj._format4_step()
        obj._format4_stage('decide')
        self.assertGreater(obj.prog_step, 0.0,
                           'the decision had no share left after the scan')

    def test_the_bar_still_reaches_100_only_at_the_commit(self):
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
        obj._format4_step()
        self.assertEqual(obj.progress.shown[-1], 100,
                         'the bar did not reach 100%% at the commit')
