from __future__ import annotations

import unittest

try:
    import tkinter as tk
except ImportError:  # some Pythons have no tkinter
    raise unittest.SkipTest("tkinter is not installed, so the chart tests are skipped") from None

from freight_desk.gui import chart, drawing, theme

ROWS = [("Misplaced decimal in weight", 8, 0), ("Wrong ZIP code", 4, 1), ("New destination", 0, 2)]


class HoverTextTests(unittest.TestCase):
    def test_says_who_handled_the_orders_in_one_line(self):
        self.assertEqual(chart.hover_text(8, 0), "All 8 fixed automatically")
        self.assertEqual(chart.hover_text(1, 0), "1 fixed automatically")
        self.assertEqual(chart.hover_text(4, 1), "4 of 5 fixed automatically")
        self.assertEqual(chart.hover_text(0, 2), "All 2 set aside for the coordinator")
        self.assertEqual(chart.hover_text(0, 1), "1 set aside for the coordinator")


class OutcomeChartTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"no display: {error}")
        drawing.pin_text_scaling(self.root)
        theme.apply(self.root, "dispatch")
        self.saved_motion = drawing.REDUCED_MOTION
        drawing.REDUCED_MOTION = True
        self.root.geometry("900x600")
        self.chart = chart.OutcomeChart(self.root)
        self.chart.pack(fill="x")

    def tearDown(self):
        drawing.REDUCED_MOTION = self.saved_motion
        self.root.destroy()
        theme._reset()

    def show(self, rows, message=""):
        self.chart.set_rows(rows, message)
        self.root.update()

    def texts(self) -> list[str]:
        return [self.chart.itemcget(item, "text") for item in self.chart.find_all()
                if self.chart.type(item) == "text"]

    def fills(self) -> set[str]:
        return {self.chart.itemcget(item, "fill").upper() for item in self.chart.find_all()
                if self.chart.type(item) in ("polygon", "rectangle")}

    def test_each_row_has_its_name_and_one_number_its_total(self):
        self.show(ROWS)
        texts = self.texts()
        for name, fixed, aside in ROWS:
            self.assertIn(name, texts)
            self.assertIn(str(fixed + aside), texts)
        self.assertIn(chart.CHART_TITLE, texts)
        self.assertIn(chart.FIXED, texts)
        self.assertIn(chart.SET_ASIDE, texts)
        self.assertEqual(len(texts), 3 + 2 * len(ROWS))

    def test_bars_start_on_one_baseline_and_their_lengths_follow_the_totals(self):
        self.show(ROWS)
        boxes = self.chart.bar_boxes
        self.assertEqual(len({box[0] for box in boxes}), 1)
        lengths = [box[2] - box[0] for box in boxes]
        self.assertAlmostEqual(lengths[1] / lengths[0], 5 / 8, delta=0.01)
        self.assertAlmostEqual(lengths[2] / lengths[0], 2 / 8, delta=0.01)
        for box in boxes:
            self.assertLessEqual(box[3] - box[1], 24, "bars stay thin")
            self.assertLess(box[2], self.chart.winfo_width())

    def test_both_colors_are_the_theme_pair_and_the_gap_is_the_card_color(self):
        self.show(ROWS)
        fixed, set_aside = theme.CHART_COLORS("dispatch")
        self.assertEqual(self.fills(), {fixed, set_aside, theme.palette("dispatch")["surface"].upper()})

    def test_the_height_asked_for_holds_every_row_and_the_page_can_cut_between_rows(self):
        self.show(ROWS)
        spans = self.chart.spans
        self.assertEqual(len(spans), 1 + len(ROWS))  # the title line (the legend sits beside it) and the rows
        self.assertLessEqual(spans[-1][1], self.chart.winfo_reqheight())
        for (_top, bottom), (next_top, _b) in zip(spans, spans[1:]):
            self.assertLessEqual(bottom, next_top)

    def test_rows_tighten_to_fit_but_never_below_the_minimum(self):
        self.show(ROWS)
        full = self.chart.winfo_reqheight()
        self.chart.fit(full - 12)
        self.assertLess(self.chart.winfo_reqheight(), full)
        self.chart.fit(10)
        rows_height = self.chart.spans[-1][1] - self.chart.spans[1][0]
        self.assertEqual(rows_height, len(ROWS) * chart.ROW_MIN)
        self.chart.fit(5000)
        self.assertEqual(self.chart.winfo_reqheight(), full)

    def test_pointing_at_a_row_lights_it_and_says_who_handled_it(self):
        self.show(ROWS)
        top, bottom = self.chart.spans[2]
        self.chart._on_motion(type("Event", (), {"x": 300, "y": (top + bottom) // 2})())
        self.assertIn("4 of 5 fixed automatically", self.texts())
        self.assertIn(theme.palette("dispatch")["hover"].upper(), self.fills())
        self.chart._set_hover(None)
        self.assertNotIn("4 of 5 fixed automatically", self.texts())

    def test_a_narrow_card_puts_the_legend_under_the_title(self):
        self.show(ROWS)
        wide = self.chart.winfo_reqheight()
        self.root.geometry("420x600")
        self.root.update()
        self.assertGreater(self.chart.winfo_reqheight(), wide)
        self.assertEqual(len(self.chart.spans), 2 + len(ROWS))

    def test_no_rows_shows_the_message_and_no_bars(self):
        self.show([], "No orders yet today.")
        self.assertIn("No orders yet today.", self.texts())
        self.assertEqual(self.chart.bar_boxes, [])
        self.assertEqual(self.fills(), set())

    def test_bars_grow_to_their_lengths_when_motion_is_on(self):
        drawing.REDUCED_MOTION = False
        self.show(ROWS)
        self.assertLess(self.chart._shown[ROWS[0][0]][0], 8)
        self.assertIsNotNone(self.chart._job)
        self.chart._started -= 10  # as if the animation's time had passed
        self.chart._step()
        self.assertEqual(self.chart._shown[ROWS[0][0]], (8.0, 0.0))
        self.assertIsNone(self.chart._job)


if __name__ == "__main__":
    unittest.main()
