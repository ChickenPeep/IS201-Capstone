"""The smallest window (1100x700): nothing freezes, buttons keep their whole label, the facts stay readable."""
from __future__ import annotations

import unittest

try:
    import tkinter as tk
except ImportError:  # some Pythons (e.g. Homebrew without python-tk) have no tkinter
    raise unittest.SkipTest("tkinter is not installed, so the window tests are skipped") from None

from freight_desk.gui import decision, parts, theme
from freight_desk.gui.parts import SPACE
from tests import test_gui_smoke as smoke


class TileFitTests(unittest.TestCase):
    def test_tiles_sit_side_by_side_only_when_each_gets_its_needed_width(self):
        self.assertTrue(decision.tile_fits(1, 3, 500), "not laid out yet: side by side")
        self.assertTrue(decision.tile_fits(3 * 150 + 2 * SPACE, 3, 150))
        self.assertFalse(decision.tile_fits(3 * 150 + 2 * SPACE - 1, 3, 150))
        self.assertFalse(decision.tile_fits(363, 3, 154))


class ScrollFrameTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"no display: {error}")
        theme.apply(self.root, "dispatch")

    def tearDown(self):
        self.root.destroy()
        theme._reset()

    def test_the_contents_keep_their_width_whether_or_not_they_overflow(self):
        area = parts.ScrollFrame(self.root)
        area.pack(fill="both", expand=True)
        self.root.geometry("300x200")
        filler = tk.Frame(area.inner, height=50, width=10)
        filler.pack()
        self.root.update()
        width = area.canvas.winfo_width()
        filler.configure(height=900)  # now it overflows and the bar's thumb shows
        self.root.update()
        self.assertTrue(area.bar.needed)
        self.assertEqual(area.canvas.winfo_width(), width, "showing the bar never re-flows the text")


class SmallWindowTests(unittest.TestCase):
    """Runs the window at its minimum size, built the same way as the smoke tests' window."""

    setUp, tearDown = smoke.WindowSmokeTests.setUp, smoke.WindowSmokeTests.tearDown
    _pump, _queue_one = smoke.WindowSmokeTests._pump, smoke.WindowSmokeTests._queue_one

    def test_a_queued_order_at_the_minimum_size_stays_responsive_and_whole(self):
        self.root.geometry("1100x700")
        self._pump(0.2)
        po = self._queue_one()
        self.window.queue.select(po, focus_list=True)
        self._pump(0.5)  # a resize loop would never return from here
        for button in self.window.queue.buttons:
            if button is not None and button.winfo_ismapped():
                self.assertGreaterEqual(button.winfo_width(), button.winfo_reqwidth(), "a button keeps its whole label")


if __name__ == "__main__":
    unittest.main()
