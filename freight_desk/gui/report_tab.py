"""The Report screen: the day's outcome numbers as tiles, and the outcomes chart (gui/chart.py) under them."""
from __future__ import annotations

import tkinter as tk

from freight_desk.gui import format as fmt
from freight_desk.gui import parts, widgets
from freight_desk.gui.chart import OutcomeChart
from freight_desk.gui.parts import label
from freight_desk.gui.scale import px
from freight_desk.report import chart_message, outcome_rows, summarize, touchless_share

NEED_YOU_TILE = 1         # the number that opens Needs you


def kpi_values(summary) -> list[tuple[str, str]]:
    """Return the five (value, label) tiles for a day summary, leading with impact."""
    counted = summary.total_orders - summary.dropped
    return [
        (touchless_share(summary.touchless, counted), "shipped with no human touch"),
        (f"{summary.needs_you:,}", "need you right now"),
        (fmt.whole_money(summary.price_error_caught), "price error caught before booking"),
        (fmt.whole_money(summary.cost_of_declines), "cost of carrier declines"),
        (f"{summary.fixes_undone:,}", "automatic fixes undone"),
    ]


class ReportView(tk.Frame):
    """Today's numbers and the outcomes chart; Save report writes the files."""

    def __init__(self, parent: tk.Misc, window) -> None:
        """Build the screen; refresh() fills it from the store."""
        c = parts.colors()
        super().__init__(parent, background=c["bg"])
        self.window = window
        self._summary_sig = None

        head = self.head = parts.frame(self)  # the title row (toasts appear at its right end)
        head.pack(fill="x", pady=(0, px(16)))
        label(head, "Today's report", kind="title").pack(side="left")
        self.saved_label = label(head, "", tone="muted")
        self.saved_label.pack(side="left", padx=(px(12), 0), pady=(px(6), 0))
        self.summary_label = label(self, "", tone="muted", wrap=True)
        self.summary_label.pack(fill="x", pady=(0, px(16)))

        self.page = parts.ScrollFrame(self, edges=True)
        self.page.pack(fill="x")
        self.bind("<Configure>", lambda _e: self._queue_fit(), add="+")
        self.page.inner.bind("<Configure>", lambda _e: self._queue_fit(), add="+")
        # One panel holding the five numbers, split by thin lines: numbers to read, not five cards that look
        # clickable. Only "need you" opens something (the Needs you screen), so only it reacts to the pointer.
        strip = widgets.Card(self.page.inner, padding=px(4))
        strip.pack(fill="x")
        row = strip.body
        self.tiles = []
        for index in range(5):
            row.columnconfigure(2 * index, weight=1, uniform="kpi")
            if index:
                tk.Frame(row, background=parts.colors()["border"], width=1).grid(row=0, column=2 * index - 1,
                                                                                  sticky="ns", pady=px(12))
            tile = widgets.KpiTile(row, "—", "", border=False, hover=index == NEED_YOU_TILE)
            caption = tile.caption_label
            caption.bind("<Configure>", lambda e, w=caption: w.configure(wraplength=max(40, e.width)))
            tile.grid(row=0, column=2 * index, sticky="nsew")
            self.tiles.append(tile)
        need_you = self.tiles[NEED_YOU_TILE]
        parts.bind_tree(need_you, "<Button-1>", lambda _e: self.window.show("queue"))
        need_you.configure(cursor=widgets.hand_cursor(need_you))
        need_you.value_label.configure(foreground=parts.colors()["attention_text"])  # the same orange as its pills
        self.chart_card = widgets.Card(self.page.inner, padding=px(8))  # the chart keeps 8 more around itself
        self.chart_card.pack(fill="x", pady=(px(16), 0))
        self.chart = OutcomeChart(self.chart_card.body)
        self.chart.pack(fill="x")

    def refresh(self) -> None:
        """Update the tiles and the chart when the day's numbers changed."""
        store = self.window.desk.store
        summary = summarize(store)
        sig = repr(summary)
        if sig == self._summary_sig:
            return
        self._summary_sig = sig
        for tile, (value, words) in zip(self.tiles, kpi_values(summary)):
            tile.set(value, words)
        desk = self.window.desk
        parts.set_text(
            self.summary_label, f"Outcomes so far for {fmt.day_name_text(desk.day.name)}, "
                 f"{fmt.short_date(desk.day.operating_date)}. Save report writes the summary, three CSV files "
                 "and this chart on white, ready to print.")
        self.chart.set_rows(outcome_rows(store), chart_message(store))
        self.after_idle(self._fit_page)

    def _queue_fit(self) -> None:
        """Fit the page once the current burst of size changes is over (a window drag sends many per step)."""
        if getattr(self, "_fit_job", None) is None:
            self._fit_job = self.after_idle(self._run_fit)

    def _run_fit(self) -> None:
        """Run a queued _fit_page."""
        self._fit_job = None
        if self.winfo_exists():
            self._fit_page()

    def _fit_page(self) -> None:
        """End the scrolling page between tiles and chart rows, never through a label (a hairline marks more)."""
        space = self.winfo_height() - self.page.winfo_y()
        if space <= 1:
            return
        # Rows tighten a little before the page has to scroll: what is left under the tiles goes to the chart.
        around = self.page.inner.winfo_reqheight() - self.chart.winfo_reqheight()
        self.chart.fit(space - around)
        self.page.inner.update_idletasks()
        needed = self.page.inner.winfo_reqheight()
        height = needed if needed <= space else parts.clean_cut(self.page.inner, space)
        if int(self.page.canvas.cget("height")) != max(1, height):
            self.page.canvas.configure(height=max(1, height))

    def show_saved(self, folder_text: str) -> None:
        """Say where the last report was saved."""
        self.saved_label.configure(text=f"Saved to {folder_text}")

    def reset(self) -> None:
        """Forget the last save and the drawn numbers, for a new day."""
        self.saved_label.configure(text="")
        self._summary_sig = None

    def cancel(self) -> None:
        """Stop the chart's animation and a queued page fit (when the window closes)."""
        self.chart.cancel()
        if getattr(self, "_fit_job", None) is not None:
            self.after_cancel(self._fit_job)
            self._fit_job = None
