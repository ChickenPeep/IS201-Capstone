from __future__ import annotations

import re
import unittest

try:
    import tkinter as tk
except ImportError:  # some Pythons (e.g. Homebrew without python-tk) have no tkinter
    raise unittest.SkipTest("tkinter is not installed, so the window tests are skipped") from None
from pathlib import Path

from freight_desk.gui import drawing, parts, theme, widgets

WIDGETS_SOURCE = Path(widgets.__file__)



def _hue_distance(a: str, b: str) -> float:
    """Return how far apart two colors' hues are, in degrees (0-180)."""
    import colorsys
    hues = [colorsys.rgb_to_hsv(*(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)))[0] * 360 for c in (a, b)]
    gap = abs(hues[0] - hues[1]) % 360
    return min(gap, 360 - gap)


class FakeTimer:
    """Stands in for Tk's after(): records each scheduled step, and run() plays them in order without waiting."""

    def __init__(self):
        self.jobs: dict[str, tuple] = {}
        self.delays: list[int] = []
        self._next = 0

    def after(self, ms, callback, *args):
        self._next += 1
        job = f"fake{self._next}"
        self.jobs[job] = (callback, args)
        self.delays.append(ms)
        return job

    def after_cancel(self, job):
        self.jobs.pop(job, None)

    def run(self, steps: int = 10_000):
        for _ in range(steps):
            if not self.jobs:
                return
            job = min(self.jobs, key=lambda name: int(name[4:]))
            callback, args = self.jobs.pop(job)
            callback(*args)

class FakeRoot:
    """Stands in for a Tk root: answers windowingsystem with the given name and records every tk.call."""

    def __init__(self, system: str):
        self.tk = self
        self.system = system
        self.calls: list[tuple] = []

    def call(self, *args):
        self.calls.append(args)
        return self.system if args == ("tk", "windowingsystem") else ""


class SourceTests(unittest.TestCase):
    def test_no_color_literals_in_widgets(self):
        source = WIDGETS_SOURCE.read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"#[0-9A-Fa-f]{6}\b", source), "colors belong in theme.py")

    def test_enable_hidpi_is_harmless_here(self):
        self.assertIsNone(widgets.enable_hidpi())

    def test_text_scaling_is_pinned_on_windows_only(self):
        for system, pinned in (("win32", True), ("aqua", False), ("x11", False)):
            root = FakeRoot(system)
            widgets.pin_text_scaling(root)
            expected = [("tk", "windowingsystem")] + ([("tk", "scaling", 1.0)] if pinned else [])
            self.assertEqual(root.tk.calls, expected, system)

    def test_wheel_steps_on_windows_always_divide_by_120(self):
        for delta, steps in ((120, -1), (-120, 1), (360, -3), (60, -1), (-30, 1), (1, -1), (200, -2), (0, 0)):
            self.assertEqual(parts.wheel_steps(delta, None, "win32"), steps, delta)

    def test_wheel_steps_use_small_raw_deltas_only_on_a_mac(self):
        self.assertEqual(parts.wheel_steps(3, None, "aqua"), -3)
        self.assertEqual(parts.wheel_steps(-2, None, "aqua"), 2)
        self.assertEqual(parts.wheel_steps(240, None, "aqua"), -2)
        self.assertEqual(parts.wheel_steps(0, 4, "x11"), -1)  # X11 sends buttons 4 and 5 instead of a delta
        self.assertEqual(parts.wheel_steps(0, 5, "x11"), 1)
        self.assertEqual(parts.wheel_steps(3, None, "x11"), -1)

    def test_the_wheel_router_scrolls_by_whole_notches_on_windows(self):
        class Area(parts.ScrollTarget):
            def __init__(self):
                self.master, self.moves = None, []

            def scroll(self, units):
                self.moves.append(units)

        area = Area()

        class Root(FakeRoot):
            def __init__(self):
                super().__init__("win32")
                self.bound = {}

            def bind_all(self, sequence, callback, add=None):
                self.bound[sequence] = callback

            def winfo_containing(self, x, y):
                return area

        root = Root()
        parts.route_mousewheel(root)
        wheel = root.bound["<MouseWheel>"]
        for delta in (30, 30, 30, -120):  # a precision touchpad's small pieces, then one notch back up
            wheel(type("Event", (), {"delta": delta, "num": "??", "x_root": 0, "y_root": 0})())
        self.assertEqual(area.moves, [-1, -1, -1, 1])

    def test_the_window_picks_its_scale_before_any_screen_is_imported(self):
        source = (Path(widgets.__file__).parents[2] / "app.py").read_text(encoding="utf-8")
        lines = [line.strip() for line in source.splitlines()]
        made = lines.index("root = tk.Tk()")
        setup = next(i for i, line in enumerate(lines) if line.startswith("scale.setup(root)"))
        first_screen = next(i for i, line in enumerate(lines) if line.startswith("from freight_desk.gui.main_window"))
        self.assertLess(made, setup)
        self.assertLess(setup, first_screen)

    def test_spacing_sits_on_the_4px_half_grid(self):
        spacings = [widgets.Pill.PAD_X, widgets.Button.PAD_X, widgets.Button.HINT_GAP, widgets.Button.CAP_EDGE,
                    widgets.Toast.PAD, widgets.Toast.PAD_Y, widgets.Toast.GLYPH_GAP, widgets.Toast.MARGIN, widgets.FOCUS_GAP]
        self.assertEqual([value % 4 for value in spacings], [0] * len(spacings))
        self.assertEqual(widgets.Button.HEIGHT % 8, 0)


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

    def test_held_has_its_own_tint_apart_from_cancelled_and_dropped(self):
        for name in theme.PRESETS:
            ground = theme.palette(name)["surface"]
            held = widgets.pill_colors("held", ground, name)
            with self.subTest(name=name):
                for other in ("cancelled", "dropped", "needs_you", "booked"):
                    self.assertNotEqual(held[0], widgets.pill_colors(other, ground, name)[0], other)
                needs = widgets.pill_colors("needs_you", ground, name)
                self.assertGreaterEqual(_hue_distance(held[1], needs[1]), 25, "held must not read as needs you")


class WidgetTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"no display: {error}")
        widgets.pin_text_scaling(self.root)  # as app.py does, so Windows lays out the same 13px text
        try:  # mapped (so synthetic events are delivered) but invisible
            self.root.attributes("-alpha", 0.0)
        except tk.TclError:
            pass
        self.root.geometry("600x400")
        theme.apply(self.root, "dispatch")
        self.saved_motion = drawing.REDUCED_MOTION

    def tearDown(self):
        drawing.REDUCED_MOTION = self.saved_motion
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
        button.event_generate("<Return>", time=1000)
        button.event_generate("<space>", time=1900)
        self.assertEqual(calls, [1, 1])
        self.assertTrue(button.has_focus_ring)

    def _focused_button(self, calls):
        button = self._shown(widgets.Button(self.root, "Book", command=lambda: calls.append(1)))
        button.focus_force()
        self.root.update()
        return button

    def test_holding_a_key_fires_once(self):
        calls = []
        button = self._focused_button(calls)
        # Tk autorepeat: a release before every repeated press, about 30 ms apart, held for a second.
        for ms in range(1000, 2000, 30):
            button.event_generate("<KeyPress-space>", time=ms)
            button.event_generate("<KeyRelease-space>", time=ms + 15)
        self.assertEqual(calls, [1])

    def test_two_deliberate_presses_fire_twice(self):
        calls = []
        button = self._focused_button(calls)
        button.event_generate("<KeyPress-Return>", time=1000)
        button.event_generate("<KeyRelease-Return>", time=1080)
        button.event_generate("<KeyPress-Return>", time=1900)
        self.assertEqual(calls, [1, 1])

    def test_a_slow_os_key_repeat_still_fires_once(self):
        # Ruling 26: some systems wait 500-700 ms before a held key starts repeating.
        self.assertEqual(widgets.Button.KEY_DEBOUNCE_MS, 750)
        calls = []
        button = self._focused_button(calls)
        button.event_generate("<KeyPress-Return>", time=1000)
        button.event_generate("<KeyRelease-Return>", time=1690)
        button.event_generate("<KeyPress-Return>", time=1700)
        self.assertEqual(calls, [1])

    def test_debounce_falls_back_to_the_clock_without_event_times(self):
        calls, now = [], [10.0]
        button = self._focused_button(calls)
        button.clock = lambda: now[0]
        for _ in range(10):  # held key, events carry no time
            button.event_generate("<space>")
            button.event_generate("<KeyRelease-space>")
            now[0] += 0.03
        self.assertEqual(calls, [1])
        now[0] += 0.9
        button.event_generate("<space>")
        self.assertEqual(calls, [1, 1])

    def test_mouse_clicks_are_not_debounced(self):
        calls = []
        button = self._focused_button(calls)
        button.event_generate("<KeyPress-space>", time=1000)
        for _ in range(2):
            button.event_generate("<ButtonPress-1>", x=10, y=10)
            button.event_generate("<ButtonRelease-1>", x=10, y=10)
        self.assertEqual(calls, [1, 1, 1])

    def test_disabling_clears_hover(self):
        button = self._shown(widgets.Button(self.root, "Book"))
        button.event_generate("<Enter>")
        button.set_enabled(False)
        button.set_enabled(True)
        self.assertEqual(button.fill, theme.palette("dispatch")["accent_fill"])

    def test_ground_sets_the_color_behind_button_pill_and_card(self):
        surface = theme.palette("dispatch")["surface"]
        button = widgets.Button(self.root, "Book", ground=surface)
        pill = widgets.Pill(self.root, "Booked", "booked", ground=surface)
        card = widgets.Card(self.root, ground=surface)
        for part in (button, pill, card):
            self.assertEqual(part.cget("background").upper(), surface.upper())
        self.assertEqual(widgets.Pill(self.root, "Booked", "booked").cget("background").upper(),
                         theme.palette("dispatch")["bg"].upper())

    def test_kpi_number_uses_the_theme_display_font(self):
        tile = self._shown(widgets.KpiTile(self.root, "96%", "handled on their own"))
        self.assertEqual(tuple(self.root.tk.splitlist(tile.value_label.cget("font"))),
                         tuple(str(part) for part in theme.font("display")))

    def test_set_text_resizes_to_fit(self):
        button = self._shown(widgets.Button(self.root, "Go"))
        narrow = int(button.cget("width"))
        button.set_text("Book with the cheapest carrier")
        self.assertGreater(int(button.cget("width")), narrow)

    def test_button_is_at_least_44_tall(self):
        button = self._shown(widgets.Button(self.root, "Go", shortcut="1"))
        self.assertGreaterEqual(int(button.cget("height")), 44)
        self.assertEqual(int(button.cget("height")) % 8, 0)

    def test_a_kpi_number_shrinks_to_fit_a_narrow_tile(self):
        theme.apply(self.root, "bus")
        tile = widgets.KpiTile(self.root, "$40,598", "price error caught")
        tile.place(x=0, y=0, width=150, height=120)
        self.root.update()
        font = tile.value_label.cget("font")
        family, size = self.root.tk.splitlist(font)[:2] if not isinstance(font, tuple) else font[:2]
        self.assertLess(abs(int(size)), theme.font("display")[1])
        self.assertLessEqual(int(self.root.tk.call("font", "measure", font, "$40,598")), tile.value_label.winfo_width())

    def test_kpi_tile_set_updates_value_and_label(self):
        tile = self._shown(widgets.KpiTile(self.root, "0", "need you"))
        tile.set("3", "need you now")
        self.assertEqual(tile.value_label.cget("text"), "3")
        self.assertEqual(tile.caption_label.cget("text").replace("\u00a0", " "), "need you now")

    def test_pill_set_changes_kind_and_text(self):
        pill = self._shown(widgets.Pill(self.root, "Booked", "booked"))
        pill.set("Needs you", "needs_you")
        self.assertEqual((pill.text, pill.kind), ("Needs you", "needs_you"))

    def test_card_selected_border_uses_accent(self):
        card = self._shown(widgets.Card(self.root))
        card.set_selected(True)
        self.assertEqual(card.border_color, theme.palette("dispatch")["focus_border"])

    def test_toast_is_never_shown_before_it_is_placed(self):
        toast = widgets.Toast(self.root)
        seen = []
        original = toast._place

        def spy(offset, opacity):
            if not seen:
                seen.append((toast.window.winfo_manager(), opacity))
            original(offset, opacity)

        toast._place = spy
        toast.show("Booked with Fox Valley LTL", kind="ok")
        manager, opacity = seen[0]
        self.assertEqual(manager, "", "the banner is placed only once it has been drawn")
        self.assertEqual(opacity, 0.0)

    def test_toast_sits_inside_the_window_at_the_bottom_right(self):
        drawing.REDUCED_MOTION = True
        self.root.geometry("800x600")
        self.root.update()
        toast = widgets.Toast(self.root)
        toast.show("Booked with Fox Valley LTL", kind="ok")
        self.root.update()
        self.assertIs(toast.window.master, self.root)
        self.assertEqual(toast.window.winfo_x() + toast.window.winfo_width(), 800 - widgets.Toast.MARGIN)
        self.assertEqual(toast.window.winfo_y() + toast.window.winfo_height(), 600 - widgets.Toast.MARGIN)

    def test_destroying_the_toast_window_mid_animation_is_quiet(self):
        errors = []
        self.root.report_callback_exception = lambda *details: errors.append(details)
        toast, timer = self._toast_on_fake_timer()
        toast.show("Booked with Fox Valley LTL", kind="ok")
        timer.run(steps=3)  # part-way through the slide in
        for child in self.root.winfo_children():  # what a screen rebuild does
            child.destroy()
        self.root.update()
        timer.run()
        self.assertEqual(errors, [])
        self.assertIsNone(toast.pending)
        self.assertIsNone(toast.window)
        toast.show("Still works", kind="info")
        self.assertIsNotNone(toast.window)

    def test_toast_schedules_its_own_removal(self):
        toast, timer = self._toast_on_fake_timer()
        toast.show("Booked with Fox Valley LTL", kind="ok")
        self.assertTrue(toast.pending)
        self.assertEqual(toast.window.winfo_manager(), "place")
        timer.run()  # every frame of the slide in, the hold, and the slide out, without waiting on real time
        self.assertFalse(toast.pending)
        self.assertIsNone(toast.window, "the banner window is gone once it has left")
        self.assertIn(widgets.Toast.HOLD_MS, timer.delays)

    def _toast_on_fake_timer(self):
        """Return a Toast whose animation runs on a FakeTimer, and the timer."""
        toast, timer = widgets.Toast(self.root), FakeTimer()
        toast.schedule, toast.unschedule = timer.after, timer.after_cancel
        return toast, timer

    def test_toast_height_sits_on_the_8px_grid(self):
        toast = widgets.Toast(self.root)
        for text in ("Booked", "A much longer message that has to wrap onto a second line inside the banner"):
            toast.show(text, kind="info")
            self.assertEqual(toast._target[1] % 8, 0)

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
        drawing.REDUCED_MOTION = True
        toast = widgets.Toast(self.root)
        toast.show("Saved", kind="ok")
        self.assertEqual(toast.window.winfo_manager(), "place")
        self.assertTrue(toast.pending)


if __name__ == "__main__":
    unittest.main()
