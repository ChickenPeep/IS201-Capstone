from __future__ import annotations

import contextlib
import dataclasses
import io
import re
import shutil
import tempfile
import time
import tkinter as tk
import unittest
from datetime import date
from pathlib import Path

from freight_desk.gui import dialogs, parts, theme, widgets
from freight_desk.gui.desk import Desk
from freight_desk.models import HELD, NEEDS_YOU
from freight_desk.settings import load_settings
from tests.helpers import make_order
from tests.test_gui_desk import temp_paths

REPO = Path(__file__).resolve().parent.parent


class SourceTests(unittest.TestCase):
    def test_colors_and_fonts_are_declared_only_in_theme(self):
        gui = REPO / "freight_desk" / "gui"
        for path in sorted(gui.glob("*.py")):
            if path.name == "theme.py":
                continue
            source = path.read_text(encoding="utf-8")
            with self.subTest(file=path.name):
                self.assertIsNone(re.search(r"#[0-9A-Fa-f]{6}\b", source), "colors belong in theme.py")
                self.assertIsNone(re.search(r"\(\s*[\"'](Helvetica|Arial|Verdana|Menlo)", source),
                                  "fonts belong in theme.py")

    def test_gui_modules_stay_readable(self):
        for path in sorted((REPO / "freight_desk" / "gui").glob("*.py")):
            with self.subTest(file=path.name):
                self.assertLessEqual(len(path.read_text(encoding="utf-8").splitlines()), 620)


class KeyGateTests(unittest.TestCase):
    def test_a_held_key_acts_once_and_an_action_starts_a_lockout(self):
        now = [10.0]
        gate = parts.KeyGate(750, clock=lambda: now[0])
        self.assertTrue(gate.allow())
        for _ in range(40):  # a key held for 1.2 s, repeating every 30 ms
            now[0] += 0.03
            self.assertFalse(gate.allow())
        now[0] += 0.8
        self.assertTrue(gate.allow())
        gate.hold()  # an action just happened
        now[0] += 0.5
        self.assertFalse(gate.allow())
        now[0] += 0.8
        self.assertTrue(gate.allow())


class WindowSmokeTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"no display: {error}")
        try:  # mapped (so geometry and events work) but invisible
            self.root.attributes("-alpha", 0.0)
        except tk.TclError:
            pass
        self.folder = Path(tempfile.mkdtemp())
        # clean_day's first order arrives at 7:51, so 30-minute steps reach it on the third tick.
        settings = dataclasses.replace(load_settings(REPO / "data" / "reference" / "settings.json"),
                                       default_day="clean_day", tick_minutes=30)
        self.desk = Desk(temp_paths(self.folder), settings)
        theme.apply(self.root, settings.theme)
        self.saved_motion = widgets.REDUCED_MOTION
        widgets.REDUCED_MOTION = True
        from freight_desk.gui.main_window import MainWindow
        self.window = MainWindow(self.root, self.desk)
        self.root.update()

    def tearDown(self):
        widgets.REDUCED_MOTION = self.saved_motion
        if not self.window.closed:
            self.window.close()
        theme._reset()
        shutil.rmtree(self.folder, ignore_errors=True)

    def _pump(self, seconds: float = 0.1) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.root.update()

    def _queue_one(self) -> str:
        order = make_order(po_number="9900077", ship_date=date(2026, 7, 30), due_date=date(2026, 7, 28),
                           customer_id="C053", school_name="Willowquist Middle School", street="8710 LAKESHORE RD",
                           city="MARSHFIELD", zip="54449", sku="SCI-400", pallets=5, weight_lb=2882.0)
        self.desk.engine.ingest([order])
        self.desk.engine.tick()
        self.assertEqual(self.desk.store.get_order("9900077").status, NEEDS_YOU)
        self.window.refresh()
        self._pump()
        return "9900077"

    def test_demo_ticks_count_up_and_every_view_shows(self):
        for _ in range(3):
            self.window.demo_tick()
        status = self.window.status_label.cget("text")
        self.assertRegex(status, r"^[1-9]\d* orders? ")
        for name in ("orders", "report", "queue"):
            self.window.show(name)
            self._pump()
            self.assertEqual(self.window.current, name)
        self.assertGreater(len(self.window.orders.list.orders), 0)
        self.assertIsNotNone(self.window.report.canvas)

    def test_the_empty_queue_says_so_calmly(self):
        self.window.demo_tick()
        self.window.show("queue")
        self._pump()
        self.assertEqual(self.window.queue.empty_title.cget("text"), "Nothing needs you right now")

    def test_an_option_runs_on_a_queued_order_and_the_next_is_selected(self):
        order_id = self._queue_one()
        queue = self.window.queue
        self.assertEqual(queue.selected, order_id)
        labels = [o["label"] for o in queue.options]
        self.assertEqual(len(queue.buttons), len(labels))
        hold = labels.index("Hold")
        queue.buttons[hold].invoke()
        self._pump(0.2)
        self.assertEqual(self.desk.store.get_order(order_id).status, HELD)
        self.assertNotIn(order_id, queue.cards)
        self.assertEqual(self.window.toast.text, "PO 9900077 is on hold")
        self.assertIs(self.root.focus_get(), queue.list.canvas)

    def test_keyboard_actions_wait_out_the_lockout(self):
        order_id = self._queue_one()
        queue = self.window.queue
        queue.gate.hold()  # as if an action just happened
        queue.on_digit(2)  # Hold is option 2 here, but the lockout swallows it
        self.assertEqual(self.desk.store.get_order(order_id).status, NEEDS_YOU)

    def test_the_edit_dialog_opens_shows_refusals_inline_and_closes(self):
        order_id = self._queue_one()
        queue = self.window.queue
        edit = next(i for i, o in enumerate(queue.options) if o["action"] == "edit_field")
        queue.run_option(edit)
        self._pump()
        dialog = next(w for w in self.root.winfo_children() if isinstance(w, dialogs.EditField))
        self.assertEqual(dialog.field, "due_date")  # opens on the field the reason points at
        dialog.value_var.set("not a date")
        dialog.save()
        self.assertIn("date", dialog.message.cget("text"))
        dialog.close()
        self._pump()
        self.assertFalse(any(isinstance(w, dialogs.EditField) for w in self.root.winfo_children()))
        self.assertEqual(self.desk.store.get_order(order_id).status, NEEDS_YOU)

    def test_closing_leaves_no_stray_callbacks(self):
        self.window.toggle_feed()
        self._pump(0.2)
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors):
            self.window.close()
            self.assertTrue(self.window.closed)
        self.assertEqual(errors.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
