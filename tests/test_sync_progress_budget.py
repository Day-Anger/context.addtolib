# tests/test_sync_progress_budget.py
"""The progress scale must stay inside its budget.

First-run bootstrap charges `reserve` to every phase.  A phase with almost no
items must not hand out a huge per-item step, overshoot the whole scale, and
leave every later phase with a NEGATIVE step - the bar then goes backwards and
Kodi clamped it to 0% for the rest of the run (seen live on the first Dropbox
sync: "sending changes" stuck at 0%).
"""
from __future__ import annotations

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.sync as sync
from resources.lib.constants import Empty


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
        # Kodi's DialogProgress clamps its argument into 0..100
        self.shown.append(max(0, min(100, int(raw))))

    def __del__(self) -> None:
        pass


def _sync():
    obj = sync.DbxSync.__new__(sync.DbxSync)
    obj.prog_st_scale = 1000
    obj.prog_step = 0
    obj.prog_st_go = 0
    obj._last_msg = Empty
    obj.prog_visible = True
    obj.progress_show_always = True
    obj.progress = _FakeProgress(obj.prog_st_scale)
    return obj


class SyncProgressBudgetCase(helpers.AddonTestCase):
    def test_empty_phase_never_overshoots_the_scale(self):
        obj = _sync()
        obj._progress_step('scan')
        obj._calc_progress_steps(1279)          # local scan, many items
        obj._progress_step('scan-done')
        obj._calc_progress_steps(8, 0)
        obj._progress_step('a')
        obj._progress_step('b')
        obj._calc_progress_steps(0)             # empty remote set
        obj._progress_step('c')
        obj._progress_step('d')

        self.assertLessEqual(
            obj.prog_st_go, obj.prog_st_scale,
            'accumulated progress escaped the scale',
        )
        self.assertGreaterEqual(
            obj.prog_step, 0.0,
            'a later phase received a negative step, which drives the bar to 0%',
        )

    def test_upload_phase_step_is_never_negative(self):
        obj = _sync()
        # a full bootstrap: nothing remote, everything to upload
        obj._progress_step('scan')
        obj._calc_progress_steps(1279)
        obj._progress_step('scanned')
        obj._calc_progress_steps(8, 0)
        obj._progress_step('x')
        obj._progress_step('y')
        obj._calc_progress_steps(0)
        obj._progress_step('z')
        obj._calc_progress_steps(0)
        obj._calc_progress_steps(0)
        obj._progress_step('w')
        obj._calc_progress_steps(1277)          # the upload phase

        self.assertGreaterEqual(obj.prog_step, 0.0)
        obj.progress.step('uploading', obj.prog_step)
        self.assertGreater(
            obj.progress.shown[-1], 0,
            'the upload phase must not show 0%% - the reported step was %r'
            % (obj.prog_step,),
        )

    def test_percentage_never_regresses_to_zero_mid_run(self):
        obj = _sync()
        for stepscount in (1279, 8, 0, 0, 0, 0, 1277):
            obj._calc_progress_steps(stepscount)
            for _ in range(3):
                obj.progress.step('work', obj.prog_step)
        highest = max(obj.progress.shown)
        self.assertEqual(
            obj.progress.shown[-1], highest,
            'progress fell back to %d%% after reaching %d%%'
            % (obj.progress.shown[-1], highest),
        )
