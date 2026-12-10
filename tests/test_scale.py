"""The UI scale: how big everything is drawn on a given screen."""
from __future__ import annotations

import unittest

from freight_desk.gui import scale


class ChooseScaleTests(unittest.TestCase):
    def test_the_scale_is_the_display_scaling(self):
        for dpi in (1.0, 1.25, 1.5, 2.0):
            self.assertEqual(scale.choose_scale(dpi), dpi)

    def test_the_scale_never_shrinks_the_design_or_runs_away(self):
        self.assertEqual(scale.choose_scale(0.75), 1.0)
        self.assertEqual(scale.choose_scale(9.0), 4.0)

    def test_the_screen_resolution_does_not_change_the_scale(self):
        # A bigger monitor at the same display scaling gives more room, not bigger buttons (Gabriel, Dec 10).
        import inspect
        self.assertEqual(list(inspect.signature(scale.choose_scale).parameters), ["dpi"])


class PxTests(unittest.TestCase):
    def tearDown(self):
        scale.UI_SCALE = 1.0

    def test_px_is_the_design_size_at_scale_one(self):
        self.assertEqual([scale.px(n) for n in (0, 1, 8, 13, 232)], [0, 1, 8, 13, 232])

    def test_px_scales_and_never_rounds_a_line_away(self):
        scale.UI_SCALE = 1.5
        self.assertEqual([scale.px(n) for n in (0, 1, 8, 232)], [0, 2, 12, 348])
        scale.UI_SCALE = 0.4
        self.assertEqual(scale.px(1), 1)


if __name__ == "__main__":
    unittest.main()
