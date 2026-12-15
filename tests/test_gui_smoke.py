from __future__ import annotations

import contextlib
import dataclasses
import io
import re
import shutil
import tempfile
import time
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

try:
    import tkinter as tk
except ImportError:  # some Pythons (e.g. Homebrew without python-tk) have no tkinter
    raise unittest.SkipTest("tkinter is not installed, so the window tests are skipped") from None

from freight_desk.gui import decision, dialogs, drawing, parts, theme, widgets, wording
from freight_desk.gui import format as fmt
from freight_desk.gui.desk import Desk
from freight_desk.models import DROPPED, HELD, NEEDS_YOU
from freight_desk.settings import load_settings
from tests.helpers import make_order
from tests.test_gui_desk import temp_paths

REPO = Path(__file__).resolve().parent.parent


def shown(text: str) -> str:
    """Read label text as words: wrapping labels join some words with no-break spaces."""
    return text.replace("\u00a0", " ")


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
                self.assertLessEqual(len(path.read_text(encoding="utf-8").splitlines()), 400)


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


class ScrollBeforeShownTests(unittest.TestCase):
    def test_scrolling_to_the_first_row_before_the_window_shows_keeps_it_in_view(self):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"no display: {error}")
        self.addCleanup(root.destroy)
        root.withdraw()  # as app.py builds the window: hidden until it is the right size
        area = parts.ScrollFrame(root)
        area.pack(fill="both", expand=True)
        rows = [tk.Frame(area.inner, height=100, width=200) for _ in range(12)]
        for row in rows:
            row.pack(fill="x")
        area.scroll_into_view(rows[0])  # the queue selects its first card while the window is still hidden
        root.geometry("300x400")
        try:
            root.attributes("-alpha", 0.0)
        except tk.TclError:
            pass
        root.deiconify()
        end = time.monotonic() + 0.3
        while time.monotonic() < end:
            root.update()
        self.assertEqual(area.canvas.yview()[0], 0.0, "the first row is at the top, not scrolled past")


class WindowSmokeTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"no display: {error}")
        widgets.pin_text_scaling(self.root)  # as app.py does, so Windows lays out the same 13px text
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
        self.saved_motion = drawing.REDUCED_MOTION
        drawing.REDUCED_MOTION = True
        from freight_desk.gui.main_window import MainWindow
        self.window = MainWindow(self.root, self.desk)
        self.root.update()

    def tearDown(self):
        drawing.REDUCED_MOTION = self.saved_motion
        if not self.window.closed:
            self.window.close()
        theme._reset()
        shutil.rmtree(self.folder, ignore_errors=True)

    def _pump(self, seconds: float = 0.1) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.root.update()

    def _queue_one(self, po: str = "9900077") -> str:
        order = make_order(po_number=po, ship_date=date(2026, 7, 30), due_date=date(2026, 7, 28),
                           customer_id="C053", school_name="Willowquist Middle School", street="8710 LAKESHORE RD",
                           city="MARSHFIELD", zip="54449", sku="SCI-400", pallets=5, weight_lb=2882.0)
        self.desk.engine.ingest([order])
        self.desk.engine.tick()
        self.assertEqual(self.desk.store.get_order(po).status, NEEDS_YOU)
        self.window.refresh()
        self._pump()
        return po

    def test_demo_ticks_count_up_and_every_view_shows(self):
        for _ in range(3):
            self.window.demo_tick()
        status = self.window.status_label.cget("text")
        self.assertRegex(status, r"^[1-9]\d* orders? ")
        for name in ("orders", "changes", "report", "queue"):
            self.window.show(name)
            self._pump()
            self.assertEqual(self.window.current, name)
        self.assertGreater(len(self.window.orders.list.orders), 0)
        self.assertTrue(self.window.report.chart.rows or self.window.report.chart.message)

    def test_the_change_log_shows_who_changed_what_without_opening_an_order(self):
        from freight_desk.gui import changes_tab
        po = self._queue_one()
        for _ in range(3):
            self.window.demo_tick()
        self.desk.act(po, {"action": "hold"})
        self.window.show("changes")
        self._pump()
        view = self.window.changes
        rows = view.rows
        self.assertEqual(rows[0]["order_id"], po, "newest first: the hold just made")
        self.assertEqual(rows[0]["who"], self.desk.settings.coordinator_name)
        self.assertFalse(rows[0]["auto"])
        self.assertEqual(rows[0]["what"], "Put the order on hold")
        fixes = self.desk.store.fixes()
        self.assertEqual(sum(r["auto"] for r in rows), len(fixes), "every automatic fix is listed")
        self.assertTrue(all(r["who"] == changes_tab.AUTO_WHO for r in rows if r["auto"]))
        self.assertEqual(len(view.list.boxes), len(rows), "every change is drawn")
        texts = lambda row: [view.list.itemcget(i, "text") for i in view.list.find_withtag(f"row{row}")  # noqa: E731
                             if view.list.type(i) == "text"]
        from freight_desk.gui import actor
        self.assertIn(rows[0]["who"], texts(0))
        self.assertIn(actor.initials(rows[0]["who"]), texts(0), "a person's row carries their initials mark")
        for index, row in enumerate(rows):
            if row["auto"]:
                self.assertIn(actor.AUTO_INITIALS, texts(index), "the tool's rows carry the FD mark")
        view._pick_filter(2)  # By people
        self.assertTrue(view.rows and not any(r["auto"] for r in view.rows))
        view._pick_filter(1)  # Automatic
        self.assertTrue(all(r["auto"] for r in view.rows))
        view._pick_filter(0)
        self._pump()
        self.assertIn(fmt.po_label(po), texts(0), "the PO leads the row")
        top, bottom = view.list.boxes[0]
        view.list.event_generate("<ButtonRelease-1>", x=40, y=(top + bottom) // 2)  # a click anywhere on the row opens its PO
        self._pump()
        self.assertEqual((self.window.current, self.window.orders.selected), ("orders", po))

    def test_a_booked_order_a_person_edited_reads_fixed(self):
        po = self._queue_one()
        self.assertEqual(fmt.status_pill("BOOKED"), ("Booked", "booked"))
        after = self.desk.edit(po, "due_date", "2026-08-20")
        self.assertEqual(after.status, "BOOKED")
        self.assertIn(po, self.desk.edited_ids())
        self.window.show("orders", select=po)
        self._pump()
        self.assertIn(po, self.window.orders.list.edited)
        self.assertEqual(fmt.status_pill(after.status, True), ("Fixed", "fixed"))
        pills = [w for w in self.window.orders.detail.inner.winfo_children()[0].winfo_children()[0].winfo_children()
                 if isinstance(w, widgets.Pill)]
        self.assertEqual([p.text for p in pills], ["Fixed"])
        from freight_desk.gui import actor
        head = self.window.orders.detail.inner.winfo_children()[0].winfo_children()[0]
        words = [shown(w.cget("text")) for w in head.winfo_children() if isinstance(w, tk.Label)]
        self.assertEqual(words, [f"by {self.desk.settings.coordinator_name}"], "the pill says Fixed, the words say who")
        self.assertEqual(self.window.orders.list.people.get(po), self.desk.settings.coordinator_name)
        self.assertEqual(actor.headline("BOOKED", []), ("automatically", True, ""))
        self.assertEqual(actor.headline("HELD", [{"who": "Sam", "action": "hold"}])[0], "Last change by Sam")
        self.assertIsNone(actor.headline("NEEDS_YOU", []))
        self.assertEqual(actor.initials("Gabriel Torres"), "GT")
        self.desk.act(po, {"action": "hold"})
        self.assertEqual(fmt.status_pill("HELD", True), ("On hold", "held"), "only a booked order reads Fixed")

    def test_by_people_finds_the_orders_a_person_worked_on_latest_first(self):
        from freight_desk.gui import orders_tab
        first, second = self._queue_one("9900077"), self._queue_one("9900078")
        for _ in range(3):
            self.window.demo_tick()
        self.desk.act(first, {"action": "hold"})
        self.desk.act(second, {"action": "hold"})
        self.window.show("orders")
        orders = self.window.orders
        index = [name for name, _ in orders_tab.FILTERS].index("By people")
        self.assertEqual(index, 1, "right after All, one click away")
        orders.chips.select(index)
        orders._pick_filter(index)
        self._pump()
        self.assertEqual([o.order_id for o in orders.list.orders], [second, first], "the latest change comes first")
        self.assertEqual(orders.chips.counts[index], 2)
        self.assertIn("latest change first", orders.count_label.cget("text"))

    def test_the_change_log_marks_an_undone_fix(self):
        self.desk.engine.ingest([make_order(po_number="9900500", ship_date=date(2026, 7, 30), due_date=None)])
        self.desk.engine.tick()
        fix = self.desk.store.fixes("9900500")[0]  # the blank due date was filled
        self.desk.undo(fix["order_id"], fix["id"])
        self.window.show("changes")
        self._pump()
        autos = [r for r in self.window.changes.rows if r["auto"] and r["order_id"] == fix["order_id"]]
        self.assertEqual(sum(r["undone"] for r in autos), 1, "the undone fix is marked, and only that one")
        self.assertTrue(all(r["note"] for r in autos), "an automatic fix says why it was made")
        person = self.window.changes.rows[0]
        self.assertTrue(person["what"].startswith("Undid the automatic fix"))

    def test_a_narrow_status_line_breaks_only_between_its_parts(self):
        self.window._status_text = "198 orders · 188 handled on their own · 10 need you"
        # Narrower than the compact line in this screen's font (fonts measure differently on Windows and Mac).
        font = self.window.status_label.cget("font")
        compact = int(self.root.tk.call("font", "measure", font, "198 orders · 188 on their own · 10 need you"))
        self.window._fit_status(compact * 2 // 3)
        lines = self.window.status_label.cget("text").split("\n")
        self.assertGreater(len(lines), 1)
        self.assertEqual(" ".join(lines), "198 orders · 188 on their own · 10 need you")  # compact, then broken
        self.window._fit_status(2000)
        self.assertNotIn("\n", self.window.status_label.cget("text"))

    def test_short_units_stay_together_when_a_line_wraps(self):
        text = parts.keep_together("Ships to 740 Fairground Ct, Marinette with Prairie Line by Aug 7")
        self.assertIn("740\u00a0Fairground", text)
        self.assertIn("Prairie\u00a0Line", text)
        self.assertTrue(text.endswith("Aug\u00a07"))

    def test_every_wrapping_text_is_guarded_against_lone_words(self):
        tile = widgets.KpiTile(self.root, "94%", "shipped with no human touch")
        self.assertTrue(tile.caption_label.cget("text").endswith("human\u00a0touch"))
        tile.set("95%", "cost of carrier declines")
        self.assertTrue(tile.caption_label.cget("text").endswith("carrier\u00a0declines"))
        dialog = dialogs.ConfirmOverCap(self.root, "This is $22.41 over the cap. Book anyway?",
                                        "Great Lakes Transit charges $665.36 for PO 4600186.", on_yes=lambda: None)
        texts = [w.cget("text") for w in dialog.content.winfo_children() if isinstance(w, tk.Label)]
        self.assertTrue(texts and texts[0].endswith("PO\u00a04600186."), texts)
        dialog.close()

    def test_a_tile_detail_keeps_each_separator_with_the_part_after_it(self):
        self.assertEqual(decision.detail_pieces("740 Fairground Ct, Marinette · arrives Aug 3 · 2 days"),
                         ["740 Fairground Ct, Marinette", "· arrives Aug 3", "· 2 days"])

    def test_a_status_line_too_wide_for_one_line_first_drops_a_word(self):
        full = "198 orders · 188 handled on their own · 10 need you"
        compact = "198 orders · 188 on their own · 10 need you"
        font = self.window.status_label.cget("font")
        width = int(self.root.tk.call("font", "measure", font, compact)) + 2
        self.window._status_text = full
        self.window._fit_status(width)
        self.assertEqual(self.window.status_label.cget("text"), compact)

    def test_a_wrapped_line_never_leaves_one_word_alone(self):
        self.assertEqual(parts.no_orphan("this school has never shipped here"), "this school has never shipped\u00a0here")
        self.assertEqual(parts.no_orphan("Two words"), "Two words")
        widget = parts.label(self.root, "New destination: this school has never shipped here", wrap=True)
        self.assertTrue(widget.cget("text").endswith("shipped\u00a0here"))

    def test_a_clean_cut_goes_between_a_drawings_rows_and_looks_past_card_backgrounds(self):
        holder = parts.frame(self.root)
        holder.place(x=0, y=0, width=300, height=400)
        card = widgets.Card(holder, padding=16)
        card.pack(fill="x")
        chart = tk.Canvas(card.body, height=200, highlightthickness=0)
        chart.pack(fill="x")
        chart.spans = [(0, 20), (40, 60), (80, 100), (120, 140)]  # rows inside the drawing, like chart_rows()
        self._pump()
        offset = chart.winfo_rooty() - holder.winfo_rooty()
        self.assertEqual(parts.clean_cut(holder, offset + 90, minimum=1), offset + 80)  # between rows 2 and 3
        self.assertEqual(parts.clean_cut(holder, offset + 110, minimum=1), offset + 110)  # already between rows

    def test_the_report_page_ends_between_chart_rows(self):
        self.root.geometry("1100x700")
        self.window.show("report")
        self._pump(0.3)
        report = self.window.report
        chart = report.chart
        chart.set_rows([(f"Problem {n}", 30 - n, n % 3) for n in range(24)])  # more rows than the window holds
        self._pump(0.3)
        cut = int(report.page.canvas.cget("height"))
        offset = chart.winfo_rooty() - report.page.inner.winfo_rooty()
        self.assertLess(cut, offset + chart.winfo_reqheight(), "the window is too short for the whole chart")
        self.assertGreater(cut, offset + chart.spans[1][1], "the chart's first rows stay in view")
        for top, bottom in chart.spans:
            with self.subTest(row=(top, bottom)):
                self.assertFalse(offset + top < cut < offset + bottom, "a chart row is sliced by the scroll edge")

    def test_the_report_chart_is_whole_and_inside_its_card_with_windows_text_scaling(self):
        # The old matplotlib chart shrank to 1px when tk scaling was pinned on Windows; this one is drawn by Tk.
        self.root.geometry("1280x800")
        scaling = self.root.tk.call("tk", "scaling")
        self.root.tk.call("tk", "scaling", 1.0)
        try:
            for _ in range(16):
                self.window.demo_tick()
            self.window.show("report")
            self._pump(0.3)
            chart = self.window.report.chart
            self.assertGreaterEqual(chart.winfo_height(), chart.spans[-1][1], "every row has room")
            for box in chart.bar_boxes:
                self.assertLessEqual(box[2], chart.winfo_width(), "a bar runs past the card")
        finally:
            self.root.tk.call("tk", "scaling", scaling)

    def test_the_empty_queue_says_so_calmly(self):
        self.window.demo_tick()
        self.window.show("queue")
        self._pump()
        self.assertEqual(self.window.queue.empty_title.cget("text"), "Nothing needs you right now")

    def test_the_top_card_stays_selected_while_orders_due_sooner_arrive(self):
        later = self._queue_one("9900078")  # due Jul 28
        self.assertEqual(self.window.queue.selected, later)
        sooner = make_order(po_number="9900079", ship_date=date(2026, 7, 30), due_date=date(2026, 7, 27),
                            customer_id="C053", school_name="Willowquist Middle School",
                            street="8710 LAKESHORE RD", city="MARSHFIELD", zip="54449", sku="SCI-400",
                            pallets=5, weight_lb=2882.0)
        self.desk.engine.ingest([sooner])  # arrives later in the day but is due sooner, so it goes on top
        self.desk.engine.tick()
        self.window.refresh()
        self._pump()
        queue = self.window.queue
        self.assertEqual(queue.order_ids[0], "9900079")
        self.assertEqual(queue.selected, "9900079")
        self.assertEqual(queue.list.canvas.yview()[0], 0.0)  # and the list shows it, scrolled to the top

    def test_a_card_the_coordinator_picked_stays_selected_when_others_arrive(self):
        first = self._queue_one("9900078")
        self.window.queue.select(first, focus_list=True)  # as a click does
        self._queue_one("9900080")
        sooner = make_order(po_number="9900079", ship_date=date(2026, 7, 30), due_date=date(2026, 7, 27),
                            customer_id="C053", school_name="Willowquist Middle School",
                            street="8710 LAKESHORE RD", city="MARSHFIELD", zip="54449", sku="SCI-400",
                            pallets=5, weight_lb=2882.0)
        self.desk.engine.ingest([sooner])
        self.desk.engine.tick()
        self.window.refresh()
        self._pump()
        self.assertEqual(self.window.queue.selected, first)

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
        self.assertIs(queue.list.canvas.focus_lastfor(), queue.list.canvas)  # true whether or not the app is active

    def test_a_held_order_can_be_released_from_all_orders(self):
        order_id = self._queue_one()
        orders = self.window.orders
        self.window.show("orders", select=order_id)
        self._pump()
        self.assertEqual(orders.held_buttons, [], "an order in Needs you is decided there, not here")
        self.desk.act(order_id, {"action": "hold"})
        self.window.refresh()
        self._pump()
        self.assertEqual(orders.selected, order_id)
        self.assertEqual([b._text for b in orders.held_buttons], ["Release", "Edit a field…", "Cancel"])
        self.assertEqual([b.kind for b in orders.held_buttons], ["primary", "secondary", "danger"])
        now = [100.0]
        orders.gate.clock = lambda: now[0]
        orders.gate.hold()  # an action just happened: a press now is ignored (Ruling 26)
        orders.held_buttons[0].invoke()
        self.assertEqual(self.desk.store.get_order(order_id).status, HELD)
        now[0] += 1.0
        orders.held_buttons[0].invoke()
        self._pump(0.2)
        self.assertEqual(self.desk.store.get_order(order_id).status, NEEDS_YOU)
        self.assertEqual(self.window.toast.text, "PO 9900077 still needs you: " + fmt.reason_short(
            self.desk.store.get_order(order_id).reason_code))
        self.assertEqual(orders.held_buttons, [])

    def test_a_refused_held_order_choice_shows_one_plain_line_above_its_buttons(self):
        order_id = self._queue_one()
        self.desk.act(order_id, {"action": "hold"})
        self.window.show("orders", select=order_id)
        self._pump()
        orders = self.window.orders
        with mock.patch.object(self.desk, "act", side_effect=ValueError("This order isn't on hold")):
            orders.run_held_option(order_id, 0)
        self._pump()
        self.assertEqual(shown(orders.held_message.cget("text")), "This order isn't on hold")
        self.assertTrue(orders.held_message.winfo_ismapped())
        self.assertEqual(self.desk.store.get_order(order_id).status, HELD)

    def test_filter_chips_move_under_the_search_box_rather_than_run_off_the_edge(self):
        orders = self.window.orders
        self.window.show("orders")
        for size, below in (("1600x900", False), ("1100x700", True), ("1600x900", False)):
            self.root.geometry(size)
            self._pump(0.3)
            with self.subTest(size=size):
                self.assertEqual(orders.chips_below, below)
                chips, tools = orders.chips, orders.tools
                self.assertLessEqual(chips.winfo_x() + chips.winfo_reqwidth(), tools.winfo_width(), "no chip is cut off")

    def _undo_buttons(self) -> list:
        found, waiting = [], [self.window.orders.detail.inner]
        while waiting:
            widget = waiting.pop()
            if isinstance(widget, widgets.Button) and widget._text == "Undo":
                found.append(widget)
            waiting.extend(widget.winfo_children())
        return found

    def test_undo_shows_only_while_the_order_is_open(self):
        order = make_order(po_number="9900500", ship_date=date(2026, 7, 30), due_date=None)
        self.desk.engine.ingest([order, dataclasses.replace(order, entered=dict(order.entered))])
        self.desk.engine.tick()
        self.assertEqual(self.desk.store.get_order("9900500#2").status, DROPPED)
        self.window.show("orders", select="9900500#2")
        self._pump()
        self.assertIn("DUPLICATE_PO", [f["code"] for f in self.desk.store.fixes("9900500#2")])
        self.assertEqual(self._undo_buttons(), [], "a dropped copy is closed: no Undo, not even for the drop")
        self.window.show("orders", select="9900500")
        self._pump()
        self.assertTrue(self.desk.store.fixes("9900500"), "the first copy had its blank due date filled")
        self.assertEqual(len(self._undo_buttons()), len(self.desk.store.fixes("9900500")))
        self.desk.act("9900500", {"action": "cancel"})
        self.window.refresh()
        self._pump()
        self.assertEqual(self._undo_buttons(), [], "a cancelled order is closed: no Undo")

    def test_the_toast_never_covers_a_control(self):
        from freight_desk.gui import chrome
        self.root.geometry("1280x800")
        self._queue_one("9900077"), self._queue_one("9900078")
        for _ in range(4):
            self.window.demo_tick()
        for view in ("queue", "orders", "changes", "report"):
            self.window.show(view)
            self._pump()
            message = ("Fix undone. PO 9900077 is in Needs you with both values, and its booking was given back"
                       if view == "orders" else "PO 9900077 is on hold")  # a two-line toast in one screen
            self.window.toast.show(message, "info")
            self._pump()
            banner = self.window.toast.window
            if view == "orders":
                self.assertGreater(banner.winfo_height(), 48, "the long message wraps onto two lines")
            box = (banner.winfo_rootx(), banner.winfo_rooty(),
                   banner.winfo_rootx() + banner.winfo_width(), banner.winfo_rooty() + banner.winfo_height())
            controls, stack = [], [self.root]
            while stack:
                widget = stack.pop()
                stack.extend(widget.winfo_children())
                if isinstance(widget, (widgets.Button, chrome.NavItem, chrome.Chips, tk.Entry)) and \
                        widget.winfo_ismapped() and widget is not banner:
                    controls.append(widget)
            self.assertTrue(controls)
            below_header = self.window.views[view].pack_slaves()[1]  # what comes right under the screen's title
            self.assertLessEqual(box[3], below_header.winfo_rooty(), "the toast sits in the title row, clear of work")
            for widget in controls:
                x, y = widget.winfo_rootx(), widget.winfo_rooty()
                apart = (x >= box[2] or x + widget.winfo_width() <= box[0] or y >= box[3]
                         or y + widget.winfo_height() <= box[1])
                with self.subTest(view=view, control=str(widget)):
                    self.assertTrue(apart, "the toast covers a control")

    def test_a_clean_cut_never_slices_a_line(self):
        holder = parts.frame(self.root)
        holder.place(x=0, y=0, width=300, height=400)
        rows = [parts.label(holder, f"Line {n}") for n in range(8)]
        for row in rows:
            row.pack(fill="x", pady=(0, 4))
        self._pump()
        third = rows[2]
        top = third.winfo_rooty() - holder.winfo_rooty()
        self.assertEqual(parts.clean_cut(holder, top + third.winfo_height() // 2, minimum=1), top)
        between = top + third.winfo_height() + 2
        self.assertEqual(parts.clean_cut(holder, between, minimum=1), between)
        group = parts.frame(holder)  # a frame marked keep_whole is cut above or below, never through
        group.keep_whole = True
        group.pack(fill="x")
        parts.label(group, "First").pack(fill="x")
        parts.label(group, "Second").pack(fill="x")
        self._pump()
        group_top = group.winfo_rooty() - holder.winfo_rooty()
        self.assertEqual(parts.clean_cut(holder, group_top + group.winfo_height() - 2, minimum=1), group_top)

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

    def test_a_real_held_key_after_hold_is_swallowed_until_the_lockout_passes(self):
        first, second = self._queue_one("9900077"), self._queue_one("9900078")
        queue = self.window.queue
        now = [100.0]
        queue.gate.clock = lambda: now[0]
        self.assertEqual(queue.selected, first)
        queue.buttons[[o["label"] for o in queue.options].index("Hold")].invoke()  # Hold, through the button
        self._pump(0.1)
        self.assertEqual(self.desk.store.get_order(first).status, HELD)
        self.assertEqual(queue.selected, second)
        self.assertEqual(queue.options[1]["label"], "Hold")  # so key 2 means Hold for the second order too
        self.root.focus_force()  # Tk routes a generated key to the focused window, so make this app the active one
        queue.list.canvas.focus_set()
        queue.list.canvas.event_generate("<Key-2>")  # the same key, pressed straight away
        self._pump(0.05)
        self.assertEqual(self.desk.store.get_order(second).status, NEEDS_YOU)
        now[0] += 0.8  # the lockout has passed
        queue.list.canvas.event_generate("<Key-2>")
        self._pump(0.1)
        self.assertEqual(self.desk.store.get_order(second).status, HELD)

    def test_an_unexpected_queue_failure_shows_one_plain_line_and_is_logged(self):
        order_id = self._queue_one()
        queue = self.window.queue
        hold = [o["label"] for o in queue.options].index("Hold")
        with mock.patch.object(self.desk, "act", side_effect=KeyError(order_id)), \
                self.assertLogs("freight_desk", level="ERROR") as logs:
            queue.run_option(hold)
        self.assertEqual(shown(queue.message.cget("text")), fmt.FALLBACK_PROBLEM)
        self.assertNotIn(order_id, queue.message.cget("text"))
        self.assertIn(order_id, "\n".join(logs.output))
        with mock.patch.object(self.desk, "act", side_effect=ValueError("That carrier said no")):
            queue.run_option(hold)
        self.assertEqual(shown(queue.message.cget("text")), "That carrier said no")

    def test_an_unexpected_undo_failure_shows_one_plain_line(self):
        self.window.orders.message = parts.label(self.window.orders.detail.inner, "")
        with mock.patch.object(self.desk, "undo", side_effect=RuntimeError("database is locked")), \
                self.assertLogs("freight_desk", level="ERROR"):
            self.window.orders._undo("9900077", 1)
        self.assertEqual(shown(self.window.orders.message.cget("text")), fmt.FALLBACK_PROBLEM)

    def test_an_unexpected_edit_failure_shows_one_plain_line_and_keeps_the_dialog(self):
        order_id = self._queue_one()
        dialog = dialogs.EditField(self.root, fmt.po_label(order_id), self.desk.store.get_order(order_id), "due_date",
                                   on_save=mock.Mock(side_effect=RuntimeError("disk I/O error")))
        with self.assertLogs("freight_desk", level="ERROR"):
            dialog.save()
        self.assertEqual(shown(dialog.message.cget("text")), fmt.FALLBACK_PROBLEM)
        self.assertTrue(dialog.winfo_exists())
        dialog.close()

    def test_a_failing_feed_step_stops_the_feed_with_a_plain_banner(self):
        self.window.running = True
        with mock.patch.object(self.desk, "demo_tick", side_effect=RuntimeError("database is locked")), \
                self.assertLogs("freight_desk", level="ERROR"):
            self.window.demo_tick()
        self.assertFalse(self.window.running)
        self.assertIsNone(self.window._feed_job)
        self.assertTrue(self.window.banner.visible)
        self.assertNotIn("locked", " ".join([self.window.banner.heading] + self.window.banner.lines))
        self.assertEqual(self.window.feed_button._text, "▶  Demo feed")

    def test_a_failed_inbox_move_shows_the_banner_and_the_watcher_keeps_going(self):
        self.desk.paths.inbox.mkdir(parents=True, exist_ok=True)
        self.desk.paths.processed.write_text("not a folder", encoding="utf-8")
        (self.desk.paths.inbox / "morning.csv").write_text("po_number\n1\n", encoding="utf-8")
        self.window.check_inbox()
        self.assertTrue(self.window.banner.visible)
        self.assertEqual(self.window.banner.heading, wording.INBOX_UNMOVABLE)
        self.assertIn("morning.csv", self.window.banner.lines[0])
        self.assertIsNotNone(self.window._inbox_job)

    def test_an_unexpected_inbox_failure_shows_a_plain_banner_and_keeps_watching(self):
        with mock.patch.object(self.desk, "poll_inbox", side_effect=RuntimeError("boom in sqlite")), \
                self.assertLogs("freight_desk", level="ERROR"):
            self.window.check_inbox()
        self.assertEqual(self.window.banner.heading, wording.INBOX_STOPPED)
        self.assertNotIn("boom", " ".join(self.window.banner.lines))
        self.assertIsNotNone(self.window._inbox_job)  # still watching

    def test_a_failed_report_save_goes_to_the_banner(self):
        self.desk.paths.reports.parent.mkdir(parents=True, exist_ok=True)
        self.desk.paths.reports.write_text("not a folder", encoding="utf-8")
        with self.assertLogs("freight_desk", level="ERROR"):
            self.window.save_report()
        self.assertTrue(self.window.banner.visible)
        self.assertEqual(self.window.report.saved_label.cget("text"), "")

    def test_a_failed_new_day_keeps_today_and_says_so_in_the_banner(self):
        self.desk.paths.archive.parent.mkdir(parents=True, exist_ok=True)
        self.desk.paths.archive.write_text("not a folder", encoding="utf-8")
        self.window.start_day("summer_rush_day")
        self.assertTrue(self.window.banner.visible)
        self.assertIn("still open", " ".join(self.window.banner.lines))
        self.assertEqual(self.desk.day.name, "clean_day")

    def test_a_new_day_resets_every_screen(self):
        order_id = self._queue_one()
        self.window.show("orders", select=order_id)
        self.window.save_report()
        self.assertTrue(self.window.report.saved_label.cget("text"))
        self.window.start_day("summer_rush_day")
        self._pump()
        self.assertEqual(self.window.queue.cards, {})
        self.assertIsNone(self.window.queue.selected)
        self.assertIsNone(self.window.orders.selected)
        self.assertEqual(self.window.orders.search_var.get(), "")
        self.assertEqual(self.window.report.saved_label.cget("text"), "")

    def test_the_decision_panel_hands_back_its_button_row(self):
        self._queue_one()
        self.assertIsInstance(self.window.queue.flow, parts.Flow)
        self.assertIn(self.window.queue.buttons[0], self.window.queue.flow.items)
        self.assertTrue(callable(decision.render))

    def test_all_orders_search_finds_a_carrier_by_name(self):
        for _ in range(12):
            self.window.demo_tick()
        booked = [o.order_id for o in self.desk.store.orders() if o.carrier_id == "FOXV"]
        self.assertTrue(booked, "clean_day books Fox Valley within 12 steps; without that this test proves nothing")
        self.window.show("orders")
        self.window.orders.search_var.set("Fox Valley")
        self.window.orders._search_now()
        shown = [o.order_id for o in self.window.orders.list.orders]
        self.assertEqual(sorted(shown), sorted(booked))
        self.assertEqual(self.window.orders.list.notes, {}, "every row has the same carrier, so no row repeats it")

    def test_a_search_that_hides_the_selected_order_clears_the_detail_and_starts_at_the_top(self):
        for _ in range(12):
            self.window.demo_tick()
        orders = self.window.orders
        self.window.show("orders")
        self._pump()
        last = next(o.order_id for o in reversed(orders.list.orders) if o.carrier_id != "FOXV")
        orders.list.select(last)
        self._pump()
        self.assertGreater(orders.list.yview()[0], 0)
        orders.search_var.set("Fox Valley")
        orders._search_now()
        self._pump()
        self.assertNotIn(last, [o.order_id for o in orders.list.orders])
        self.assertIsNone(orders.selected)
        self.assertEqual(orders.list.yview()[0], 0.0)

    def test_a_row_never_cuts_its_due_date(self):
        from freight_desk.gui.order_list import OrderList
        order_list = OrderList(self.root, lambda _id: None)
        order_list.place(x=0, y=0, width=300, height=200)
        long_name = make_order(order_id="9900500", school_name="Oakenshaw Point Elementary School of the Arts")
        order_list.set_orders([long_name], date(2026, 7, 28), notes={"9900500": "Great Lakes Transit"})
        self._pump()
        texts = [order_list.itemcget(i, "text") for i in order_list.find_withtag("row0")
                 if order_list.type(i) == "text"]
        due = fmt.due_short(long_name.due_date, date(2026, 7, 28))
        self.assertTrue(any(due in text for text in texts), texts)

    def test_the_carrier_note_follows_the_date_and_stays_when_carriers_differ(self):
        from freight_desk.models import BOOKED
        for po, carrier in (("9900601", "BADG"), ("9900602", "KETL")):
            self.desk.store.save_order(make_order(po_number=po, order_id=po, carrier_id=carrier, status=BOOKED))
        orders = self.window.orders
        self.window.show("orders")
        orders.search_var.set("Freight")
        orders._search_now()
        self._pump()
        self.assertEqual(orders.list.notes, {"9900601": "Badger Freight", "9900602": "Kettle Moraine Freight"})
        texts = [orders.list.itemcget(i, "text") for i in orders.list.find_withtag("row0")
                 if orders.list.type(i) == "text" and "Freight" in orders.list.itemcget(i, "text")]
        due = fmt.due_short(orders.list.orders[0].due_date, self.desk.clock.today)
        self.assertTrue(texts and texts[0].index(due) < texts[0].index("Freight"), texts)

    def test_saving_on_the_report_screen_shows_the_label_not_a_toast(self):
        self.window.show("report")
        self.window.save_report()
        self.assertTrue(self.window.report.saved_label.cget("text"))
        self.assertIsNone(self.window.toast.window)
        self.window.show("queue")
        self.window.save_report()
        self.assertIsNotNone(self.window.toast.window)

    def test_the_order_list_redraws_once_per_refresh_and_hover_repaints_two_rows(self):
        for _ in range(6):
            self.window.demo_tick()
        self.window.show("orders")
        self._pump()
        order_list = self.window.orders.list
        self.assertGreater(len(order_list.orders), 3)
        with mock.patch.object(order_list, "redraw", wraps=order_list.redraw) as redraw:
            self.window.orders.refresh()
        self.assertEqual(redraw.call_count, 1)
        order_list._set_hover(1)
        with mock.patch.object(order_list, "redraw") as redraw, \
                mock.patch.object(order_list, "_paint_row", wraps=order_list._paint_row) as paint:
            order_list._set_hover(2)
        redraw.assert_not_called()
        self.assertEqual(sorted(call.args[0] for call in paint.call_args_list), [1, 2])
        first_shape = lambda row: order_list.type(order_list.find_withtag(f"row{row}")[0])  # noqa: E731
        self.assertEqual([first_shape(row) for row in (1, 2, 3)], ["line", "polygon", "line"])

    def test_hidden_screens_keep_their_size_through_a_resize_and_switching_is_instant(self):
        self.window.show("orders")
        self._pump()
        queue_size = (self.window.queue.winfo_width(), self.window.queue.winfo_height())
        self.root.geometry(f"{self.root.winfo_width() + 60}x{self.root.winfo_height() + 40}")
        self._pump()
        self.assertEqual((self.window.queue.winfo_width(), self.window.queue.winfo_height()), queue_size,
                         "a hidden screen is not laid out again while the window is resized")
        self.window.show("queue")
        self._pump()
        self.assertEqual(self.window.queue.winfo_width(), self.window.stack.winfo_width(), "shown, it fills the area")

    def test_the_order_list_draws_only_the_rows_near_the_view_and_the_rest_as_they_scroll_in(self):
        for _ in range(30):
            self.window.demo_tick()
        self.window.show("orders")
        self._pump()
        order_list = self.window.orders.list
        on_screen = order_list.winfo_height() // order_list.ROW + 1
        self.assertGreater(len(order_list.orders), 4 * on_screen)
        drawn = {int(tag[3:]) for item in order_list.find_all() for tag in order_list.gettags(item) if tag.startswith("row")}
        self.assertLess(len(drawn), len(order_list.orders))
        last = len(order_list.orders) - 1
        self.assertNotIn(last, drawn)
        order_list.yview_moveto(1.0)
        self._pump()
        self.assertTrue(order_list.find_withtag(f"row{last}"))
        with mock.patch.object(order_list, "redraw", wraps=order_list.redraw) as redraw:
            self.root.geometry(f"{self.root.winfo_width()}x{self.root.winfo_height() + 40}")  # taller only
            self._pump()
        redraw.assert_not_called()

    def test_the_wheel_scrolls_a_card_from_anywhere_on_it(self):
        from freight_desk.gui import parts as gui_parts
        self.window.show("changes")
        self._pump()
        view = self.window.changes
        self.assertIs(gui_parts.scroll_target_for(view.list), view.list)
        card_padding = view.list.master.master  # the Card around the list, outside the list itself
        target = gui_parts.scroll_target_for(card_padding)
        self.assertIn(target, (view.list, None), "over a card's padding, only that card's own list may scroll")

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
