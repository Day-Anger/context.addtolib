# tests/test_progress_counts.py
"""Exact per-file progress callbacks for deletes and library evisceration."""
from __future__ import annotations

import os
import tempfile
import unittest

import helpers


class DeleteProgressCase(helpers.AddonTestCase):
    def test_dos_remove_reports_every_deleted_file(self) -> None:
        from resources.lib.repositories import dos as DOS

        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, "sub"))
            for name in ("a.strm", os.path.join("sub", "b.strm")):
                path = os.path.join(root, name)
                with open(path, "w", encoding="utf-8") as stream:
                    stream.write("link")
            seen = []
            self.assertTrue(DOS.remove(root, on_file=seen.append))
            self.assertEqual(sorted(seen), ["a.strm", "b.strm"])

    def test_source_delete_reports_each_deleted_strm(self) -> None:
        from resources.lib.constants import TAG_PAR_TVSPACK_FILE
        from resources.lib.models.ctvsobj import TVS

        root = os.path.join(self.profile, "Show")
        os.makedirs(root)
        tvs = TVS(TAG_PAR_TVSPACK_FILE, root, False)
        tvs.append_source("S", "plugin://source")
        tvs.append_episode("orig", "E1", "plugin://episode",
                           tvs.get_src_id("plugin://source"), 1)
        with open(os.path.join(root, "E1.strm"), "w", encoding="utf-8") as stream:
            stream.write("plugin://episode")
        seen = []
        self.assertEqual(
            tvs.os_exclude_src("plugin://source", dexport=False,
                               on_file=seen.append), 0)
        self.assertEqual(seen, ["E1.strm"])
        self.assertFalse(os.path.exists(os.path.join(root, "E1.strm")))


class ModalThrottleCase(helpers.AddonTestCase):
    def test_a_throttled_bar_is_not_redrawn_for_every_file(self) -> None:
        # a deletion steps the bar on every deleted file and every redraw
        # of the bar redraws the home screen - the tiles flicker
        import xbmcgui
        from resources.lib.kodi.progress import CProgress

        p = CProgress(100, bg=False, throttle=True)
        p.show("Title")
        for name in ("a", "b", "c", "d", "e", "f"):
            p.step(name, 1)
        drawn = [c for c in xbmcgui.dialog_calls
                 if c[0] == "DialogProgress.update" and c[1] > 0]
        self.assertLess(len(drawn), 6,
                        'the bar must not be redrawn for every deleted file')

    def test_a_throttled_bar_still_reaches_the_end(self) -> None:
        from resources.lib.kodi.progress import CProgress

        p = CProgress(100, bg=False, throttle=True)
        p.show("Title")
        p.step("mes", 100)
        self.assertEqual(p._pbar._percent, 100)


class SyncProgressCase(helpers.AddonTestCase):
    def _set_bg(self, show_always: bool):
        from types import SimpleNamespace
        from resources.lib.services.sync import DbxSync

        sync = DbxSync.__new__(DbxSync)
        sync.prog_st_scale = 1000
        sync.progress_show_always = show_always
        sync.dbx = SimpleNamespace(progstepfnc=None)
        sync._set_progress()
        try:
            return sync.progress.bg, sync.progress._live
        finally:
            sync._del_progress()

    def test_a_manual_sync_keeps_the_background_bar_and_is_live(self) -> None:
        # a sync is a network run of minutes - a modal bar would take the
        # box away from the user, but the bar has to move (no throttle)
        self.assertEqual(self._set_bg(True), (True, True))

    def test_an_automatic_sync_keeps_the_throttled_background_bar(self) -> None:
        self.assertEqual(self._set_bg(False), (True, False))


class EviscerateProgressCase(helpers.AddonTestCase):
    def test_each_removed_library_episode_reports_a_step(self) -> None:
        from resources.lib.common import VideoLib

        video = VideoLib()
        video._j_get_tvss = lambda: [{"file": "/library/Show", "tvshowid": 7}]
        video._j_get_episodes = lambda _tvsid: [
            {"episodeid": 11}, {"episodeid": 12}]
        removed = []
        video._j_remove_episode = removed.append
        steps = []
        self.assertTrue(video.eviscerate_tvs(
            "/library/Show", on_step=lambda: steps.append(1)))
        self.assertEqual(removed, [11, 12])
        self.assertEqual(len(steps), 2)


if __name__ == "__main__":
    unittest.main()
