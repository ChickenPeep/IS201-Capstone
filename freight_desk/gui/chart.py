"""The outcomes chart drawn by the window itself: one thin bar per problem, split by who handled it.

Drawn on a Tk canvas in the window's own font and colors, so it is sharp at any size, appears at once, grows
smoothly when numbers change and answers the pointer. Save report writes the print version (report.py).
"""
from __future__ import annotations

import time
import tkinter as tk

from freight_desk.gui import drawing, theme
from freight_desk.gui.drawing import colors, draw_round, linespace, measure
from freight_desk.gui.scale import px
from freight_desk.report import CHART_TITLE, FIXED, SET_ASIDE

ROW = px(30)          # the designed distance from one bar to the next
ROW_MIN = px(24)      # rows tighten to this before the page starts to scroll
BAR = px(14)          # bar thickness: thin, so the rows keep air between them
END = px(4)           # the rounded end where the data stops (the start stays square on the baseline)
GAP = px(2)           # the card's own color between a bar's two parts
INSET = px(8)         # room around the drawing, so the hovered row's band has rounded ends inside the card
SWATCH = px(10)
GROW_MS = 420
FRAME_MS = 16


def _ease_out(t: float) -> float:
    """Fast at first, settling gently (cubic), for t from 0 to 1."""
    return 1 - (1 - t) ** 3


def hover_text(fixed: int, set_aside: int) -> str:
    """Say in one line who handled a problem's orders, for the note beside the pointer."""
    total = fixed + set_aside
    if not set_aside:
        return f"{'All ' if total > 1 else ''}{total} fixed automatically"
    if not fixed:
        return f"{'All ' if total > 1 else ''}{total} set aside for the coordinator"
    return f"{fixed} of {total} fixed automatically"


class OutcomeChart(tk.Canvas):
    """A ranked list of problems: name, bar (fixed part, then set-aside part) and the total at the bar's end."""

    def __init__(self, parent: tk.Misc, **options) -> None:
        """Build an empty chart on the parent's surface; set_rows() fills it."""
        self._c = colors()
        super().__init__(parent, background=self._c["surface"], highlightthickness=0, borderwidth=0,
                         height=1, **options)
        self.rows: list[tuple[str, int, int]] = []
        self.message = ""
        self.spans: list[tuple[int, int]] = []   # each drawn line as (top, bottom), for the page's clean cut
        self.bar_boxes: list[tuple[int, int, int, int]] = []  # each row's whole bar as (x1, y1, x2, y2)
        self._shown: dict[str, tuple[float, float]] = {}  # the bar lengths on screen now, in orders
        self._from: dict[str, tuple[float, float]] = {}
        self._started = 0.0
        self._job = None
        self._pitch = ROW
        self._hover: int | None = None
        self._legend_below = False
        self._unseen = False  # rows arrived while the screen was hidden: grow them in when it shows
        self.bind("<Map>", lambda _e: self._on_map(), add="+")
        self._fixed_color, self._aside_color = theme.CHART_COLORS(theme.active_name())
        self._drawn_width = 0
        self.bind("<Configure>", self._on_resize, add="+")
        self.bind("<Motion>", self._on_motion, add="+")
        self.bind("<Leave>", lambda _e: self._set_hover(None), add="+")
        self.bind("<Destroy>", lambda _e: self.cancel(), add="+")

    # ------------------------------------------------------------ data

    def set_rows(self, rows: list[tuple[str, int, int]], message: str = "") -> None:
        """Show these (problem, fixed, set aside) rows, largest first; with no rows, show the message instead."""
        self.rows, self.message = list(rows), message
        self._hover = None
        self._from = {name: self._shown.get(name, (0.0, 0.0)) for name, _f, _a in self.rows}
        self._shown = dict(self._from)
        self._unseen = not self.winfo_viewable()
        self._resize()
        self._start()

    def _start(self) -> None:
        """Begin moving the bars from where they are to their real lengths."""
        self.cancel()
        self._started = time.monotonic()
        self._step()

    def _on_map(self) -> None:
        """Grow the bars from the baseline the first time their numbers are seen."""
        if self._unseen:
            self._unseen = False
            self._from = {name: (0.0, 0.0) for name, _f, _a in self.rows}
            self._start()

    def fit(self, available: int) -> None:
        """Tighten the rows (down to ROW_MIN) so the whole chart fits in this many pixels when it can."""
        if not self.rows:
            return
        pitch = max(ROW_MIN, min(ROW, (available - 2 * INSET - self._head_height()) // len(self.rows)))
        if pitch != self._pitch:
            self._pitch = pitch
            self._resize()
            self._draw()

    def cancel(self) -> None:
        """Stop a running animation."""
        if self._job is not None:
            self.after_cancel(self._job)
            self._job = None

    # ------------------------------------------------------------ layout

    def _head_height(self) -> int:
        """Return the height of the title line and the column headings above the first row."""
        below = linespace(self, theme.font("caption")) + px(8) if self._legend_below else 0
        return linespace(self, theme.font("section")) + px(12) + below

    def _resize(self) -> None:
        """Ask for exactly the height the rows (or the message) need."""
        height = 2 * INSET + (self._head_height() + len(self.rows) * self._pitch if self.rows else px(168))
        if int(self.cget("height")) != height:
            self.configure(height=height)

    def _step(self) -> None:
        """Move every bar a frame closer to its real length, then draw."""
        self._job = None
        t = 1.0 if drawing.REDUCED_MOTION else min(1.0, (time.monotonic() - self._started) * 1000 / GROW_MS)
        k = _ease_out(t)
        for name, fixed, aside in self.rows:
            f0, a0 = self._from.get(name, (0.0, 0.0))
            self._shown[name] = (f0 + (fixed - f0) * k, a0 + (aside - a0) * k)
        self._draw()
        if t < 1.0:
            self._job = self.after(FRAME_MS, self._step)
        else:
            self._shown = {name: (float(f), float(a)) for name, f, a in self.rows}

    # ------------------------------------------------------------ drawing

    def _on_resize(self, event) -> None:
        """Repaint when the width changes; the chart sets its own height, so a height change needs nothing."""
        if event.width != self._drawn_width:
            self._draw()

    def _draw(self) -> None:
        """Paint the title, the column headings and every row at the canvas's current width."""
        self._drawn_width = self.winfo_width()
        self.delete("all")
        self.spans, self.bar_boxes = [], []
        c, width = self._c, self.winfo_width() - 2 * INSET  # drawn from (0, 0), then moved in by INSET
        if width <= 1:
            return
        section, body, caption = theme.font("section"), theme.font("body"), theme.font("caption")
        title_h = linespace(self, section)
        self.create_text(0, 0, text=CHART_TITLE, anchor="nw", font=section, fill=c["text"])
        self.spans.append((0, title_h))
        if not self.rows:
            self.create_text(width // 2, title_h + (px(168) - title_h) // 2, text=self.message, font=body,
                             fill=c["muted_text"], justify="center")
            self._inset()
            return

        # The legend sits level with the title at the right, or on its own line when the card is narrow.
        keys = [(FIXED, self._fixed_color), (SET_ASIDE, self._aside_color)]
        key_w = [SWATCH + px(6) + measure(self, caption, text) for text, _color in keys]
        legend_w = sum(key_w) + px(20)
        caption_h = linespace(self, caption)
        beside = measure(self, section, CHART_TITLE) + px(24) + legend_w <= width
        legend_y = (title_h - caption_h) // 2 if beside else title_h + px(8)
        x = width - legend_w if beside else 0
        for (text, color), w in zip(keys, key_w):
            swatch_top = legend_y + (caption_h - SWATCH) // 2
            draw_round(self, (x, swatch_top, x + SWATCH, swatch_top + SWATCH), px(2), color)
            self.create_text(x + SWATCH + px(6), legend_y, text=text, anchor="nw", font=caption,
                             fill=c["muted_text"])
            x += w + px(20)
        if beside == self._legend_below:  # the heading just changed height: ask for the new size
            self._legend_below = not beside
            self._resize()
        if not beside:
            self.spans.append((legend_y, legend_y + caption_h))

        top = self._head_height()
        most = max(1, max(f + a for _n, f, a in self.rows))
        label_w = max(measure(self, body, name) for name, _f, _a in self.rows)
        x0 = label_w + px(16)
        x1 = max(x0 + px(40), width - px(8) - measure(self, body, f"{most:,}"))  # room for the longest bar's number
        per_order = (x1 - x0) / most
        self.create_line(x0, top + px(2), x0, top + len(self.rows) * self._pitch - px(2), fill=c["border"])
        for index, (name, fixed, aside) in enumerate(self.rows):
            y = top + index * self._pitch
            mid = y + self._pitch // 2
            hovered = index == self._hover
            ground = c["hover"] if hovered else c["surface"]
            if hovered:
                draw_round(self, (-INSET, y + 1, width + INSET, y + self._pitch - 1), px(6), ground)
            self.create_text(0, mid, text=name, anchor="w", font=body, fill=c["text"])
            shown_f, shown_a = self._shown.get(name, (fixed, aside))
            end = x0 + (shown_f + shown_a) * per_order
            self._bar(x0, mid, shown_f * per_order, shown_a * per_order, ground)
            self.create_text(end + px(8), mid, text=f"{fixed + aside:,}", anchor="w", font=body, fill=c["text"])
            self.bar_boxes.append((x0, mid - BAR // 2, round(x0 + (fixed + aside) * per_order), mid + BAR - BAR // 2))
            self.spans.append((y, y + self._pitch))
        if self._hover is not None:
            self._note(width)
        self._inset()

    def _inset(self) -> None:
        """Move the finished drawing in from the canvas's edges, and what was measured with it."""
        self.move("all", INSET, INSET)
        self.spans = [(top + INSET, bottom + INSET) for top, bottom in self.spans]
        self.bar_boxes = [(x1 + INSET, y1 + INSET, x2 + INSET, y2 + INSET) for x1, y1, x2, y2 in self.bar_boxes]

    def _bar(self, x0: int, mid: int, fixed_w: float, aside_w: float, ground: str) -> None:
        """Draw one bar from the baseline: the fixed part, a gap, the set-aside part; only the far end is round."""
        y1, y2 = mid - BAR // 2, mid + BAR - BAR // 2
        end = x0 + fixed_w + aside_w
        if end - x0 < 1:
            return
        last = self._aside_color if aside_w >= 0.5 else self._fixed_color
        draw_round(self, (x0, y1, end, y2), END, last)
        square = min(END, end - x0)  # the baseline end stays square
        first = self._fixed_color if fixed_w >= 0.5 else last
        self.create_rectangle(x0, y1, x0 + square, y2, fill=first, width=0)
        if fixed_w >= 0.5 and aside_w >= 0.5:
            split = x0 + fixed_w
            self.create_rectangle(x0, y1, split, y2, fill=self._fixed_color, width=0)
            self.create_rectangle(split, y1, split + GAP, y2, fill=ground, width=0)

    def _note(self, width: int) -> None:
        """Draw the hovered row's one-line note past its bar's number (or before the bar's end when out of room)."""
        name, fixed, aside = self.rows[self._hover]
        text, font = hover_text(fixed, aside), theme.font("caption")
        c = self._c
        w, h = measure(self, font, text) + px(16), linespace(self, font) + px(8)
        _x1, y1, x2, y2 = self.bar_boxes[self._hover]
        left = x2 + px(8) + measure(self, theme.font("body"), f"{fixed + aside:,}") + px(12)
        if left + w > width:
            left = max(0, x2 - px(8) - w)
        mid = (y1 + y2) // 2
        draw_round(self, (left, mid - h // 2, left + w, mid - h // 2 + h), px(6), c["text"])
        self.create_text(left + px(8), mid, text=text, anchor="w", font=font, fill=c["surface"])

    # ------------------------------------------------------------ pointer

    def _on_motion(self, event) -> None:
        """Light the row under the pointer."""
        top = INSET + self._head_height()
        index = (event.y - top) // self._pitch if event.y >= top else -1
        self._set_hover(index if 0 <= index < len(self.rows) else None)

    def _set_hover(self, index: int | None) -> None:
        """Remember the hovered row and repaint when it changed."""
        if index != self._hover:
            self._hover = index
            self._draw()
