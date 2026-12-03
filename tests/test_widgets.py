from __future__ import annotations

import re
import time
import tkinter as tk
import unittest
from pathlib import Path

from freight_desk.gui import theme, widgets

WIDGETS_SOURCE = Path("freight_desk/gui/widgets.py")


class SourceTests(unittest.TestCase):
    def test_no_color_literals_in_widgets(self):
        source = WIDGETS_SOURCE.read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"#[0-9A-Fa-f]{6}\b", source), "colors belong in theme.py")

    def test_enable_hidpi_is_harmless_here(self):
        self.assertIsNone(widgets.enable_hidpi())


class ShapeTests(unittest.TestCase):
    def test_rounded_rect_stays_inside_its_box(self):
        points = widgets.rounded_rect_points(2, 3, 102, 43, 10)
        xs, ys = points[0::2], points[1::2]
        self.assertAlmostEqual(min(xs), 2)
        self.assertAlmostEqual(max(xs), 102)
        self.assertAlmostEqual(min(ys), 3)
        self.assertAlmostEqual(max(ys), 43)

    def test_radius_is_clamped_to_half_the_short_side(self):
        points = widgets.rounded_rect_points(0, 0, 100, 20, 50)
        self.assertEqual(len(points) % 2, 0)
        self.assertTrue(all(0 <= y <= 20 for y in points[1::2]))


class PillColorTests(unittest.TestCase):
    def test_every_kind_reads_on_page_and_card_in_every_preset(self):
        for name in theme.PRESETS:
            colors = theme.palette(name)
            for kind in widgets.PILL_KINDS:
                for ground in (colors["surface"], colors["bg"]):
                    with self.subTest(name=name, kind=kind, ground=ground):
                        fill, text = widgets.pill_colors(kind, ground, name)
                        self.assertGreaterEqual(theme.contrast(text, fill), theme.AA_TEXT)
                        self.assertNotEqual(fill.upper(), ground.upper(), "the pill needs a visible tint")

    def test_unknown_kind_is_refused(self):
        with self.assertRaises(ValueError):
            widgets.pill_colors("lost", "#FFFFFF", "dispatch")


class WidgetTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"no display: {error}")
        try:  # mapped (so synthetic events are delivered) but invisible
            self.root.attributes("-alpha", 0.0)
        except tk.TclError:
            pass
        self.root.geometry("600x400")
        theme.apply(self.root, "dispatch")
        self.saved_motion = widgets.REDUCED_MOTION

    def tearDown(self):
        widgets.REDUCED_MOTION = self.saved_motion
        self.root.destroy()
        theme._reset()

    def _shown(self, widget):
        widget.pack(padx=20, pady=20)
        self.root.update()
        return widget

    def test_every_widget_builds_and_destroys_in_every_preset(self):
        for name in theme.PRESETS:
            with self.subTest(name=name):
                theme.apply(self.root, name)
                self.assertEqual(theme.active_name(), name)
                card = widgets.Card(self.root, padding=16)
                tk.Label(card.body, text="Inside a card").pack()
                parts = [card, widgets.KpiTile(self.root, "97%", "handled on their own")]
                parts += [widgets.Pill(self.root, kind.replace("_", " "), kind) for kind in widgets.PILL_KINDS]
                parts += [widgets.Button(self.root, "Book", kind=k, command=lambda: None, shortcut="1")
                          for k in ("primary", "secondary", "danger")]
                for part in parts:
                    part.pack()
                self.root.update()
                toast = widgets.Toast(self.root)
                toast.show("Booked with Fox Valley LTL", kind="ok")
                self.root.update()
                toast.destroy()
                for part in parts:
                    part.destroy()

    def test_button_hover_and_press_change_the_fill(self):
        button = self._shown(widgets.Button(self.root, "Book", command=lambda: None))
        rest = button.fill
        button.event_generate("<Enter>")
        hover = button.fill
        button.event_generate("<ButtonPress-1>", x=10, y=10)
        pressed = button.fill
        self.assertNotEqual(rest, hover)
        self.assertNotEqual(hover, pressed)
        button.event_generate("<ButtonRelease-1>", x=10, y=10)
        button.event_generate("<Leave>")
        self.assertEqual(button.fill, rest)

    def test_each_kind_has_its_own_resting_fill(self):
        colors = theme.palette("dispatch")
        primary = self._shown(widgets.Button(self.root, "A", kind="primary"))
        secondary = self._shown(widgets.Button(self.root, "B", kind="secondary"))
        danger = self._shown(widgets.Button(self.root, "C", kind="danger"))
        self.assertEqual(primary.fill, colors["accent_fill"])
        self.assertEqual(secondary.fill, colors["surface"])
        self.assertEqual(danger.fill, colors["surface"])
        danger.event_generate("<Enter>")
        self.assertEqual(danger.fill, colors["danger_fill"])

    def test_click_inside_calls_command_once_and_outside_does_not(self):
        calls = []
        button = self._shown(widgets.Button(self.root, "Book", command=lambda: calls.append(1)))
        button.event_generate("<Enter>")
        button.event_generate("<ButtonPress-1>", x=10, y=10)
        button.event_generate("<ButtonRelease-1>", x=10, y=10)
        self.assertEqual(calls, [1])
        button.event_generate("<ButtonPress-1>", x=10, y=10)
        button.event_generate("<B1-Motion>", x=900, y=10)
        button.event_generate("<ButtonRelease-1>", x=900, y=10)
        self.assertEqual(calls, [1])

    def test_disabled_button_does_not_call_command(self):
        calls = []
        button = self._shown(widgets.Button(self.root, "Book", command=lambda: calls.append(1)))
        button.set_enabled(False)
        button.event_generate("<Enter>")
        button.event_generate("<ButtonPress-1>", x=10, y=10)
        button.event_generate("<ButtonRelease-1>", x=10, y=10)
        button.invoke()
        self.assertEqual(calls, [])
        self.assertEqual(button.fill, theme.palette("dispatch")["accent_disabled"])
        button.set_enabled(True)
        button.invoke()
        self.assertEqual(calls, [1])

    def test_return_and_space_activate_a_focused_button(self):
        calls = []
        button = self._shown(widgets.Button(self.root, "Book", command=lambda: calls.append(1)))
        button.focus_force()
        self.root.update()
        button.event_generate("<Return>")
        button.event_generate("<space>")
        self.assertEqual(calls, [1, 1])
        self.assertTrue(button.has_focus_ring)

    def test_set_text_resizes_to_fit(self):
        button = self._shown(widgets.Button(self.root, "Go"))
        narrow = int(button.cget("width"))
        button.set_text("Book with the cheapest carrier")
        self.assertGreater(int(button.cget("width")), narrow)

    def test_button_is_at_least_44_tall(self):
        button = self._shown(widgets.Button(self.root, "Go", shortcut="1"))
        self.assertGreaterEqual(int(button.cget("height")), 44)
        self.assertEqual(int(button.cget("height")) % 8, 0)

    def test_kpi_tile_set_updates_value_and_label(self):
        tile = self._shown(widgets.KpiTile(self.root, "0", "need you"))
        tile.set("3", "need you now")
        self.assertEqual(tile.value_label.cget("text"), "3")
        self.assertEqual(tile.caption_label.cget("text"), "need you now")

    def test_pill_set_changes_kind_and_text(self):
        pill = self._shown(widgets.Pill(self.root, "Booked", "booked"))
        pill.set("Needs you", "needs_you")
        self.assertEqual((pill.text, pill.kind), ("Needs you", "needs_you"))

    def test_card_selected_border_uses_accent(self):
        card = self._shown(widgets.Card(self.root))
        card.set_selected(True)
        self.assertEqual(card.border_color, theme.palette("dispatch")["focus_border"])

    def test_toast_schedules_its_own_removal(self):
        toast = widgets.Toast(self.root)
        toast.FADE_MS, toast.HOLD_MS = 30, 60
        toast.show("Booked with Fox Valley LTL", kind="ok")
        self.assertTrue(toast.pending)
        self.assertEqual(toast.window.state(), "normal")
        deadline = time.monotonic() + 2.0
        while toast.pending and time.monotonic() < deadline:
            self.root.update()
            time.sleep(0.01)
        self.assertFalse(toast.pending)
        self.assertIsNone(toast.window, "the banner window is gone once it has left")

    def test_second_show_cancels_the_first(self):
        toast = widgets.Toast(self.root)
        toast.show("First", kind="info")
        first_job = toast.pending
        toast.show("Second", kind="danger")
        pending = self.root.tk.splitlist(self.root.tk.call("after", "info"))
        self.assertNotIn(first_job, pending)
        self.assertIn(toast.pending, pending)
        self.assertEqual(toast.text, "Second")

    def test_reduced_motion_shows_at_once(self):
        widgets.REDUCED_MOTION = True
        toast = widgets.Toast(self.root)
        toast.show("Saved", kind="ok")
        self.assertEqual(toast.window.state(), "normal")
        self.assertTrue(toast.pending)


if __name__ == "__main__":
    unittest.main()
