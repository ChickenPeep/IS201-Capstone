"""The Report screen: the day's outcome numbers as tiles, and the outcomes chart drawn live inside the window."""
from __future__ import annotations

import time
import tkinter as tk
import warnings

from matplotlib import font_manager
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

from freight_desk.gui import format as fmt
from freight_desk.gui import parts, theme, widgets
from freight_desk.gui.parts import label
from freight_desk.report import build_chart_figure, summarize, touchless_share
from freight_desk.gui.scale import px

CHART_DPI = px(100)          # the embedded chart's resolution; the saved PNG keeps report.py's own
CHART_EVERY_S = 3.0       # while orders stream in, redraw the chart at most this often
NEED_YOU_TILE = 1         # the number that opens Needs you


class ChartCanvas(FigureCanvasTkAgg):
    """matplotlib's Tk canvas, kept at the size and resolution the report draws it at.

    The stock canvas rescales its figure to the screen's pixel ratio when it first appears. On Windows that
    ratio comes from tk scaling, which app.py pins to 1.0, and on Linux from the screen's DPI; the rescale
    then shrinks the figure to the 1-pixel height the widget has before it is laid out, so the card showed
    no chart (the saved PNG, drawn without Tk, was fine). The window's layout is in fixed pixels, so the
    chart is too: this rescale is turned off.
    """

    def _update_device_pixel_ratio(self, event=None) -> None:
        """Keep the figure as drawn (see the class note)."""


def chart_ink() -> dict:
    """Return the window's chart colors, with the font only when matplotlib has it (so it never warns)."""
    ink = theme.chart_ink(theme.active_name())
    try:
        font_manager.findfont(ink["font"], fallback_to_default=False)
    except ValueError:
        ink["font"] = None
    return ink


def chart_rows(figure, shown_height: int) -> list[tuple[float, float]]:
    """Return each drawn row of the chart (bar, its label and its count) as (top, bottom) pixels in the widget."""
    renderer = figure.canvas.get_renderer()
    scale = shown_height / max(1.0, figure.bbox.height)
    items = list(figure.texts)  # the title (suptitle) is one of the figure's own texts
    for ax in figure.axes:
        items += [*ax.patches, *ax.texts, *ax.get_yticklabels(), *ax.get_xticklabels()]
        items += [ax.get_legend()] if ax.get_legend() else []
    rows = []
    for item in items:
        box = item.get_window_extent(renderer)
        if box.height > 0:
            rows.append(((figure.bbox.height - box.y1) * scale, (figure.bbox.height - box.y0) * scale))
    return rows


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
        self._chart_sig = None
        self._chart_at = 0.0
        self._chart_job = None
        self.canvas: ChartCanvas | None = None

        head = self.head = parts.frame(self)  # the title row (toasts appear at its right end)
        head.pack(fill="x", pady=(0, px(16)))
        label(head, "Today's report", kind="title").pack(side="left")
        self.saved_label = label(head, "", tone="muted")
        self.saved_label.pack(side="left", padx=(px(12), 0), pady=(px(6), 0))
        self.summary_label = label(self, "", tone="muted", wrap=True)
        self.summary_label.pack(fill="x", pady=(0, px(16)))

        self.page = parts.ScrollFrame(self, edges=True)
        self.page.pack(fill="x")
        self.bind("<Configure>", lambda _e: self._fit_page(), add="+")
        self.page.inner.bind("<Configure>", lambda _e: self._fit_page(), add="+")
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
        self.chart_card = widgets.Card(self.page.inner, padding=px(16))
        self.chart_card.pack(fill="x", pady=(px(16), 0))

    def refresh(self) -> None:
        """Update the tiles now and the chart when its numbers changed (at most every few seconds while busy)."""
        store = self.window.desk.store
        summary = summarize(store)
        sig = repr(summary)
        if sig != self._summary_sig:
            self._summary_sig = sig
            for tile, (value, words) in zip(self.tiles, kpi_values(summary)):
                tile.set(value, words)
            desk = self.window.desk
            parts.set_text(
                self.summary_label, f"Outcomes so far for {fmt.day_name_text(desk.day.name)}, "
                     f"{fmt.short_date(desk.day.operating_date)}. Save report writes the summary, three CSV files "
                     "and this chart (always in light colors, ready to print).")
        self._chart_soon(sig)

    def _chart_soon(self, sig: str) -> None:
        """Redraw the chart now, or once the few-second pause since the last redraw is over."""
        if sig == self._chart_sig or self._chart_job is not None:
            return
        wait = CHART_EVERY_S - (time.monotonic() - self._chart_at)
        if wait <= 0:  # right after the numbers are on screen, so the screen opens before the chart is drawn
            self._chart_job = self.after(1, self._chart_later)
        else:
            self._chart_job = self.after(int(wait * 1000), self._chart_later)

    def _chart_later(self) -> None:
        """Run a postponed chart redraw."""
        self._chart_job = None
        if self.winfo_ismapped():
            self._draw_chart()

    def _draw_chart(self) -> None:
        """Embed a fresh outcomes chart, sized to the card and drawn in the window's own colors and font."""
        desk = self.window.desk
        self._chart_sig, self._chart_at = self._summary_sig, time.monotonic()
        figure = build_chart_figure(desk.store, desk.settings, ink=chart_ink())
        figure.set_dpi(CHART_DPI)
        width = self.chart_card.body.winfo_width()
        if width > px(200):  # draw at the card's width, so text is laid out for the size it is shown at
            figure.set_size_inches(width / CHART_DPI, figure.get_figheight())
            with warnings.catch_warnings():  # a tight layout that can't improve warns and keeps the report's own
                warnings.filterwarnings("ignore", message="Tight layout not applied", category=UserWarning)
                figure.tight_layout()
        if self.canvas is not None:
            self.canvas.get_tk_widget().destroy()
        self.canvas = ChartCanvas(figure, master=self.chart_card.body)
        widget = self.canvas.get_tk_widget()
        widget.configure(background=parts.colors()["surface"], highlightthickness=0, borderwidth=0)
        widget.pack(fill="x")
        self.canvas.draw()
        widget.spans = chart_rows(figure, widget.winfo_reqheight())
        self.after_idle(self._fit_page)

    def _fit_page(self) -> None:
        """End the scrolling page between tiles and chart rows, never through a label (a hairline marks more)."""
        space = self.winfo_height() - self.page.winfo_y()
        if space <= 1:
            return
        needed = self.page.inner.winfo_reqheight()
        height = needed if needed <= space else parts.clean_cut(self.page.inner, space)
        if int(self.page.canvas.cget("height")) != max(1, height):
            self.page.canvas.configure(height=max(1, height))

    def show_saved(self, folder_text: str) -> None:
        """Say where the last report was saved."""
        self.saved_label.configure(text=f"Saved to {folder_text}")

    def reset(self) -> None:
        """Forget the last save and the drawn chart, for a new day."""
        self.saved_label.configure(text="")
        self._summary_sig = self._chart_sig = None

    def cancel(self) -> None:
        """Stop a postponed chart redraw (when the window closes)."""
        if self._chart_job is not None:
            self.after_cancel(self._chart_job)
            self._chart_job = None
