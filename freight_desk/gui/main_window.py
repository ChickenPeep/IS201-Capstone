"""The Freight Desk window: sidebar, top bar, status line, the four screens, and the timers that keep orders moving."""
from __future__ import annotations

import logging
import tkinter as tk
from pathlib import Path
from tkinter import filedialog

from freight_desk.gui import chrome, dialogs, parts, widgets, wording
from freight_desk.gui import format as fmt
from freight_desk.gui.changes_tab import ChangesView
from freight_desk.gui.desk import Desk
from freight_desk.gui.orders_tab import OrdersView
from freight_desk.gui.parts import SPACE, label
from freight_desk.gui.queue_tab import QueueView
from freight_desk.gui.report_tab import ReportView
from freight_desk.gui.scale import px

FEED_MS = 1500          # one demo-feed step every 1.5 real seconds
SIDEBAR_WIDTH = px(232)
MAX_CONTENT = px(1680)      # the content column never grows wider than this (a big monitor gets more room, then margins)
GUTTER = px(24)
VIEWS = (("queue", "Needs you"), ("orders", "All orders"), ("changes", "Change log"), ("report", "Report"))

log = logging.getLogger(__name__)


class MainWindow:
    """Builds the window on a Tk root over a Desk, and runs the demo feed and inbox watcher with root.after."""

    def __init__(self, root: tk.Tk, desk: Desk) -> None:
        """Lay out the window, show "Needs you", and start watching the inbox."""
        self.root, self.desk = root, desk
        self.mac = root.tk.call("tk", "windowingsystem") == "aqua"
        self.running = False
        self.closed = False
        self._feed_job = self._inbox_job = None
        self._told_complete = desk.complete
        self.current = "queue"
        c = parts.colors()

        root.title("Freight Desk")
        # Sizes follow the screen (see scale.py), but never ask for more than the screen has.
        screen_w, screen_h = root.winfo_screenwidth(), root.winfo_screenheight()
        width, height = min(px(1280), int(screen_w * 0.92)), min(px(800), int(screen_h * 0.88))
        root.minsize(min(px(1100), width), min(px(700), height))
        root.geometry(f"{width}x{height}+{(screen_w - width) // 2}+{max(0, (screen_h - height) // 3)}")
        root.configure(background=c["bg"])
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.toast = widgets.Toast(root, anchor=self._toast_spot)
        parts.route_mousewheel(root)

        self._build_sidebar()
        self.main = parts.frame(root, ground=c["bg"])
        self.main.pack(side="left", fill="both", expand=True)
        self.column = parts.frame(self.main)
        self.main.bind("<Configure>", self._fit_column)
        self._build_top_bar()
        self.banner = chrome.Banner(self.column)
        self.banner.pack(fill="x")
        self.stack = parts.frame(self.column)
        self.stack.pack(fill="both", expand=True, pady=(0, px(24)))
        self.views = {"queue": QueueView(self.stack, self), "orders": OrdersView(self.stack, self),
                      "changes": ChangesView(self.stack, self), "report": ReportView(self.stack, self)}
        # Every screen stays placed, stacked; show() raises one. A hidden screen is pinned at a fixed size, so a
        # window resize doesn't lay it out again for nothing, and showing it at the same size needs no new layout.
        # (Unplacing hidden screens instead made Windows lay out every card again on each switch: up to 2.6 s.)
        for view in self.views.values():
            view.place(x=0, y=0, relwidth=1, relheight=1)
        self.queue, self.orders, self.report = self.views["queue"], self.views["orders"], self.views["report"]
        self.changes = self.views["changes"]
        self._bind_keys()
        if desk.day_errors:
            self.banner.show("Some of this day's files couldn't be read", desk.day_errors)
        self.show("queue")
        self._schedule_inbox()

    # ---------------------------------------------------------------- layout

    def shortcut_text(self, key: str) -> str:
        """Write a keyboard shortcut for this platform, e.g. '⌘F' on a Mac and 'Ctrl+F' elsewhere."""
        return f"⌘{key}" if self.mac else f"Ctrl+{key}"

    def _build_sidebar(self) -> None:
        """Build the left sidebar: the name, the four screens (Needs you with its count), and the day."""
        c = parts.colors()
        side = parts.frame(self.root, ground=c["surface"], width=SIDEBAR_WIDTH)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        tk.Frame(self.root, background=c["border"], width=1).pack(side="left", fill="y")
        brand = parts.frame(side)
        brand.pack(fill="x", padx=px(16), pady=(px(24), px(24)))
        mark = tk.Canvas(brand, width=px(32), height=px(32), background=c["surface"], highlightthickness=0, borderwidth=0)
        mark.create_polygon(widgets.rounded_rect_points(0, 0, px(32), px(32), px(8)), fill=c["accent"], outline="")
        mark.create_text(px(16), px(16), text="FD", fill=c["selection_text"], font=widgets.bold("caption"))
        mark.pack(side="left")
        words = parts.frame(brand)
        words.pack(side="left", padx=(px(12), 0))
        label(words, "Freight Desk", kind="section").pack(anchor="w")
        label(words, "LTL auto-booking", kind="caption", tone="muted").pack(anchor="w")
        self.nav = {}
        for index, (name, words_) in enumerate(VIEWS, start=1):
            item = chrome.NavItem(side, words_, command=lambda n=name: self.show(n),
                                 hint=self.shortcut_text(str(index)))
            item.pack(fill="x", padx=SPACE, pady=(0, px(4)))
            self.nav[name] = item
        foot = parts.frame(side)
        foot.pack(side="bottom", fill="x", padx=px(16), pady=px(24))
        label(foot, "Active day", kind="caption", tone="muted").pack(anchor="w")
        self.day_label = label(foot, "", bold=True)
        self.day_label.pack(anchor="w", pady=(px(2), 0))
        self.who_label = label(foot, "", kind="caption", tone="muted")
        self.who_label.pack(anchor="w", pady=(px(2), 0))

    def _build_top_bar(self) -> None:
        """Build the top bar: simulated day and time, the status line, and the four day-level buttons."""
        bar = parts.frame(self.column)
        bar.pack(fill="x", pady=(px(24), px(24)))
        buttons = parts.frame(bar)
        buttons.pack(side="right", anchor="n")  # packed first, so a wide font squeezes the status line, never a button
        left = parts.frame(bar)
        left.pack(side="left", fill="x", expand=True, padx=(0, SPACE))
        self.clock_label = label(left, "", kind="section")
        self.clock_label.pack(fill="x")
        self.status_label = label(left, "", tone="muted")
        self.status_label.pack(fill="x", pady=(px(2), 0))
        self._status_text = ""
        left.bind("<Configure>", lambda e: self._fit_status(e.width))
        self.save_button = widgets.Button(buttons, "Save report", kind="secondary", command=self.save_report)
        self.new_day_button = widgets.Button(buttons, "Start new day", kind="secondary", command=self.new_day)
        self.feed_button = widgets.Button(buttons, "▶  Demo feed", kind="secondary", command=self.toggle_feed)
        self.import_button = widgets.Button(buttons, "Import file", kind="secondary", command=self.import_file)
        for button in (self.save_button, self.new_day_button, self.feed_button, self.import_button):
            button.pack(side="right", padx=(SPACE // 2, 0))

    def _fit_status(self, width: int) -> None:
        """Show the status line, breaking it only between its parts (never mid-phrase) when it is too wide."""
        font, lines = self.status_label.cget("font"), [""]
        fits = lambda words: width <= 1 or int(self.root.tk.call("font", "measure", font, words)) <= width  # noqa: E731
        compact = self._status_text.replace(" handled on their own", " on their own")
        for words in (self._status_text, compact):  # one line if it can be, dropping a word before breaking
            if fits(words):
                self.status_label.configure(text=words)
                return
        for part in compact.split(fmt.DOT):
            joined = f"{lines[-1]}{fmt.DOT}{part}" if lines[-1] else part
            if lines[-1] and not fits(joined):
                lines[-1] += fmt.DOT.rstrip()
                lines.append(part)
            else:
                lines[-1] = joined
        self.status_label.configure(text="\n".join(lines))

    def _toast_spot(self) -> tuple[int, int, int]:
        """Return where a toast sits: right-aligned in the screen's title row, where there is nothing to click,
        and the lowest edge it may reach (the top of the work under the title row)."""
        view, top = self.views[self.current], self.root.winfo_rooty()
        head, slaves = view.head, view.pack_slaves()
        right = self.column.winfo_rootx() - self.root.winfo_rootx() + self.column.winfo_width()
        below = (slaves[slaves.index(head) + 1].winfo_rooty() if head in slaves[:-1]
                 else head.winfo_rooty() + head.winfo_height())
        return right, head.winfo_rooty() - top + head.winfo_height() // 2, below - top

    def _fit_column(self, event) -> None:
        """Center the content column, never wider than MAX_CONTENT, with a gutter on each side."""
        width = min(MAX_CONTENT, max(px(400), event.width - 2 * GUTTER))
        self.column.place(x=(event.width - width) // 2, y=0, width=width, relheight=1)

    # ---------------------------------------------------------------- screens

    def show(self, name: str, select: str | None = None) -> None:
        """Bring a screen to the front and refresh it; select picks an order on it."""
        self.current = name
        for key, item in self.nav.items():
            item.set_selected(key == name)
        view = self.views[name]
        width, height = self.stack.winfo_width(), self.stack.winfo_height()
        for other in self.views.values():
            if other is not view and width > 1:
                other.place_configure(relwidth=0, relheight=0, width=width, height=height)
        view.place_configure(relwidth=1, relheight=1, width=0, height=0)
        view.tkraise()
        self.refresh()
        if select is not None:
            if name == "queue" and select in self.queue.cards:
                self.queue.select(select, focus_list=True)
            elif name == "orders":
                self.orders.show_order(select)
        elif name == "queue":
            self.queue.focus_list()
        elif name == "orders":
            self.orders.list.focus_set()

    def refresh(self) -> None:
        """Redraw the top bar, the sidebar count and the screen in front from the store."""
        if self.closed:
            return
        counts = self.desk.counts()
        self.clock_label.configure(text=fmt.day_title(self.desk.clock.now()))
        self._status_text = fmt.status_line(counts["total"], counts["handled"], counts["need_you"])
        self._fit_status(self.status_label.master.winfo_width())
        self.nav["queue"].set_count(counts["need_you"])
        self.day_label.configure(text=fmt.day_name_text(self.desk.day.name))
        self.who_label.configure(text=f"{fmt.short_date(self.desk.day.operating_date)} · "
                                      f"{self.desk.settings.coordinator_name}")
        self._update_feed_button()
        self.views[self.current].refresh()

    # ---------------------------------------------------------------- the demo feed and the inbox

    def toggle_feed(self) -> None:
        """Start or pause the demo feed."""
        if self.desk.complete:
            return
        self.running = not self.running
        if self.running:
            self.demo_tick()
        elif self._feed_job is not None:
            self.root.after_cancel(self._feed_job)
            self._feed_job = None
        self._update_feed_button()

    def demo_tick(self) -> None:
        """Run one demo-feed step: move the clock on, bring in arrivals, run the loop, redraw; schedule the next."""
        self._feed_job = None
        if self.closed:
            return
        try:
            self.desk.demo_tick()
        except Exception:  # noqa: BLE001 - the feed stops with a plain banner; the details go to the log
            log.exception("A demo-feed step failed")
            self.running = False
            self.banner.show("The demo feed stopped", ["Something went wrong while moving the day on. "
                                                       "Press Demo feed to try again."])
        finally:
            if self.desk.complete:
                self.running = False
                if not self._told_complete:
                    self._told_complete = True
                    self.toast.show(f"Day complete. Every order for {fmt.day_name_text(self.desk.day.name)} is in.",
                                    "info")
            self.refresh()
            if self.running:
                self._feed_job = self.root.after(FEED_MS, self.demo_tick)

    def _update_feed_button(self) -> None:
        """Label the feed button for its state: Demo feed, Pause feed, or Day complete."""
        if self.desk.complete:
            self.feed_button.set_text("Day complete")
            self.feed_button.set_enabled(False)
        else:
            self.feed_button.set_enabled(True)
            self.feed_button.set_text("⏸  Pause feed" if self.running else "▶  Demo feed")

    def _schedule_inbox(self) -> None:
        """Check the inbox again in inbox_poll_seconds."""
        self._inbox_job = self.root.after(max(1, self.desk.settings.inbox_poll_seconds) * 1000, self.check_inbox)

    def check_inbox(self) -> None:
        """Bring in new inbox files; only file problems are shown (as a banner), never the orders handled."""
        self._inbox_job = None
        if self.closed:
            return
        try:
            results = self.desk.poll_inbox()
            problems = [error for result in results for error in result["errors"]]
            if problems:
                self.banner.show(wording.inbox_heading(results), problems)
            if results:
                self.refresh()
        except Exception:  # noqa: BLE001 - a plain banner; the details go to the log, and the watcher keeps going
            log.exception("Checking the inbox failed")
            self.banner.show(wording.INBOX_STOPPED, ["Something went wrong while looking for new order files. "
                                                     "Freight Desk will look again in a few seconds."])
        finally:
            if not self.closed:
                self._schedule_inbox()

    # ---------------------------------------------------------------- day-level buttons

    def _shown_path(self, path: Path) -> str:
        """Write a path relative to the repo when it is inside it, so messages stay short."""
        try:
            return str(path.relative_to(self.desk.paths.db.parent))
        except ValueError:
            return str(path)

    def import_file(self, path: str | None = None) -> None:
        """Bring in an order file the coordinator picks (problems go to the banner)."""
        path = path or filedialog.askopenfilename(parent=self.root, title="Import an order file",  # in the samples
                                                  initialdir=str(self.desk.paths.samples),
                                                  filetypes=[("Order files", "*.csv"), ("All files", "*")])
        if not path:
            return
        count, errors = self.desk.import_file(Path(path))
        if errors:
            self.banner.show(f"{Path(path).name} couldn't be read", errors)
        if count:
            self.toast.show(f"Brought in {count:,} {'order' if count == 1 else 'orders'} from {Path(path).name}", "ok")
        self.refresh()

    def save_report(self) -> None:
        """Write the day's report and say where it went."""
        try:
            _summary, folder = self.desk.save_report()
        except OSError as error:
            log.exception("Saving the report failed")
            self.banner.show("The report couldn't be saved",
                             [f"Its folder couldn't be written ({(error.strerror or 'unknown error').lower()}). "
                              "Check output/reports, then press Save report again."])
            return
        shown = self._shown_path(folder)
        self.report.show_saved(shown)
        if self.current != "report":  # on the Report screen its own "Saved to …" line already says so
            self.toast.show(f"Report saved to {shown}", "ok")

    def new_day(self) -> None:
        """Ask which sample day to start, then archive today and start it."""
        dialogs.NewDay(self.root, self.desk.day_names(), self.desk.day.name, on_start=self.start_day)

    def start_day(self, name: str) -> None:
        """Archive today's database, start the named day fresh and reset every screen."""
        self.running = False
        if self._feed_job is not None:
            self.root.after_cancel(self._feed_job)
            self._feed_job = None
        try:
            errors = self.desk.start_new_day(name)
        except ValueError as error:
            self.banner.show("The new day didn't start", [str(error)])
            self.refresh()
            return
        self._told_complete = False
        self.banner.hide()
        if errors:
            self.banner.show("Some of this day's files couldn't be read", errors)
        self.queue.reset()
        self.orders.reset()
        self.changes.reset()
        self.report.reset()
        self.toast.show(f"Started {fmt.day_name_text(name)}. The last day is saved in output/archive.", "ok")
        self.show("queue")

    # ---------------------------------------------------------------- keyboard

    def _bind_keys(self) -> None:
        """Bind ↑/↓, Enter, 1–9, ⌘F / Ctrl+F and ⌘1–4 / Ctrl+1–4 on the window."""
        root = self.root
        root.bind("<Up>", lambda e: self._arrow(e, -1))
        root.bind("<Down>", lambda e: self._arrow(e, 1))
        for key in ("<Return>", "<KP_Enter>"):
            root.bind(key, self._enter)
        for digit in range(1, 10):
            root.bind(f"<Key-{digit}>", lambda e, d=digit: self._digit(e, d))
        modifiers = ("Command", "Control") if self.mac else ("Control",)
        for modifier in modifiers:
            root.bind(f"<{modifier}-f>", lambda _e: self.find())
            for index, (name, _words) in enumerate(VIEWS, start=1):
                root.bind(f"<{modifier}-Key-{index}>", lambda _e, n=name: (self.show(n), "break")[1])

    def _arrow(self, event, step: int) -> None:
        """Move through the list on the screen in front."""
        if parts.typing_in(event.widget):
            return
        if self.current == "queue":
            self.queue.move(step)
        elif self.current == "orders":
            self.orders.list.move(step)

    def _enter(self, event) -> None:
        """Enter runs the recommended option on Needs you."""
        if self.current == "queue" and not parts.typing_in(event.widget):
            self.queue.on_enter()

    def _digit(self, event, digit: int) -> None:
        """1–9 run that option on Needs you."""
        if self.current == "queue" and not parts.typing_in(event.widget):
            self.queue.on_digit(digit)

    def find(self) -> str:
        """Jump to All orders with the cursor in the search box."""
        self.show("orders")
        self.orders.focus_search()
        return "break"

    # ---------------------------------------------------------------- closing

    def close(self) -> None:
        """Stop every timer, close the database and destroy the window (no stray callbacks afterwards)."""
        if self.closed:
            return
        self.closed = True
        for job in (self._feed_job, self._inbox_job):
            if job is not None:
                self.root.after_cancel(job)
        self._feed_job = self._inbox_job = None
        self.report.cancel()
        self.toast.destroy()
        self.desk.close()
        self.root.destroy()
