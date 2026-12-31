# tests/test_batch_x.py
"""Regression tests for Batch-X (case-insensitive extension matching).

The checkfile contract note is documentation-only. The non-silent
dead-link exclude mirrors the tested silent branch one-to-one
(test_mnu_chknew_dedlink pins `links == []` there); the shared suite
pins no-regression here. Existing test files are untouched.

Run with:  python tests/run_all.py
"""

from __future__ import annotations

import unittest

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import li  # noqa: E402  (root standalone module, like ctx.py does)
import resources.lib.models.li2_ as li2_  # noqa: E402


class BatchXVidExtCase(helpers.AddonTestCase):
    """uppercase extensions match the lowercase tables."""

    def test_li_upper_mkv(self):
        self.assertTrue(li.is_vid_ext("Film.MKV"))

    def test_li2_upper_mkv(self):
        self.assertTrue(li2_.is_vid_ext("Film.MKV"))

    def test_lower_still_matches(self):
        self.assertTrue(li.is_vid_ext("film.mkv"))
        self.assertTrue(li2_.is_vid_ext("film.mkv"))

    def test_non_video_rejected(self):
        self.assertFalse(li.is_vid_ext("film.txt"))
        self.assertFalse(li2_.is_vid_ext("film.txt"))


if __name__ == "__main__":
    unittest.main()
