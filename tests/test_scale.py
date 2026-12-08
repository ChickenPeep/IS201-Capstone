"""The UI scale: how big everything is drawn on a given screen."""
from __future__ import annotations

import unittest

from freight_desk.gui import scale


class ChooseScaleTests(unittest.TestCase):
    def test_the_design_screen_is_drawn_at_its_designed_size(self):
        self.assertEqual(scale.choose_scale(1.0, 1440, 900), 1.0)

    def test_windows_display_scaling_makes_everything_bigger(self):
        # A 2880x1800 laptop at 200% has the same room as the design screen, so only the 2x remains.
        self.assertEqual(scale.choose_scale(2.0, 2880, 1800), 2.0)
        # A common 1920x1080 laptop at 150%: 1280x720 logical is a little small, so a bit under 1.5.
        self.assertAlmostEqual(scale.choose_scale(1.5, 1920, 1080), 1.2)

    def test_a_big_monitor_grows_the_window_but_not_past_the_cap(self):
        self.assertAlmostEqual(scale.choose_scale(1.0, 1920, 1080), 1.2)
        self.assertEqual(scale.choose_scale(1.0, 7680, 4320), scale.MAX_ROOM)

    def test_the_designed_window_always_fits_the_screen(self):
        for dpi, w, h in ((1.0, 1366, 768), (1.25, 1920, 1080), (1.5, 1920, 1080), (1.0, 2560, 1440), (2.0, 3840, 2160)):
            s = scale.choose_scale(dpi, w, h)
            if s / dpi > scale.MIN_ROOM:  # above the floor, the 1280x800 design fits inside the screen
                self.assertLessEqual(1280 * s, w, (dpi, w, h))
                self.assertLessEqual(800 * s, h, (dpi, w, h))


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
