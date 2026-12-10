"""The All-orders list: every order as a row (PO, status pill, school and due date) drawn on one canvas.

One canvas keeps a full day's 200+ orders fast to redraw while the demo feed runs.
"""
from __future__ import annotations

import tkinter as tk

from freight_desk.gui import format as fmt
from freight_desk.gui import actor, parts, theme, widgets
from freight_desk.gui.scale import px


def draw_pill(canvas: tk.Canvas, right: float, middle: float, text: str, kind: str, ground: str,
              tag: str = "") -> float:
    """Draw a status pill ending at x=right, centered on middle (tagged tag); return its width."""
    font = widgets.bold("caption")
    width = int(canvas.tk.call("font", "measure", font, text)) + 2 * widgets.Pill.PAD_X
    height = px(24)
    fill, color = widgets.pill_colors(kind, ground)
    canvas.create_polygon(widgets.rounded_rect_points(right - width, middle - height / 2, right, middle + height / 2,
                                                      height / 2), fill=fill, outline="", tags=tag)
    canvas.create_text(right - width / 2, middle, text=text, fill=color, font=font, tags=tag)
    return width


def elide(canvas: tk.Canvas, font: tuple, text: str, width: int) -> str:
    """Shorten text with '…' so it fits width pixels in font."""
    measure = lambda words: int(canvas.tk.call("font", "measure", font, words))  # noqa: E731
    if measure(text) <= width:
        return text
    while text and measure(text + "…") > width:
        text = text[:-1]
    return text.rstrip() + "…"


class OrderList(tk.Canvas, parts.ScrollTarget):
    """A scrolling list of order rows with hover, a selected row, click to select and ↑/↓ to move."""

    ROW = px(64)
    PAD = px(16)
    MIN_SCHOOL = px(96)  # the least of the school name a row keeps before it drops a search note

    def __init__(self, parent: tk.Misc, on_select) -> None:
        """Build the empty list; on_select(order_id) runs when the selection changes."""
        c = parts.colors()
        super().__init__(parent, background=c["surface"], highlightthickness=0, borderwidth=0, takefocus=1,
                         width=1, height=1)
        self.on_select = on_select
        self.orders: list = []
        self.notes: dict[str, str] = {}
        self.edited: set[str] = set()
        self.people: dict[str, str] = {}
        self.today = None
        self.selected: str | None = None
        self._hover: int | None = None
        self._painted: set[int] = set()  # rows drawn since the last full redraw; the rest are drawn as they scroll in
        self._painted_width = 0
        self._on_view = None
        self.configure(yscrollcommand=self._view_changed)
        self.bind("<Configure>", self._resized)
        self.bind("<Motion>", self._on_motion)
        self.bind("<Leave>", lambda _e: self._set_hover(None))
        self.bind("<Button-1>", self._on_click)

    def set_orders(self, orders: list, today, selected: str | None = None, notes: dict | None = None,
                   edited: set | None = None, people: dict | None = None) -> None:
        """Show these orders with selected highlighted (cleared when it isn't among them), in one repaint.

        notes adds a word to some rows' second line, e.g. the carrier when a search matched its name;
        edited holds the orders a person changed by hand, whose Booked pill reads Fixed; people maps each order a
        person acted on to their name, shown as their initials beside the pill (orders the tool handled alone show none).
        """
        self.orders, self.today, self.notes = list(orders), today, dict(notes or {})
        self.edited = set(edited or ())
        self.people = dict(people or {})
        self.selected = selected if self.index_of(selected) is not None else None
        self.redraw()

    def _resized(self, event=None) -> None:
        """Keep the selected row in view (the list can shrink as the chips wrap), then repaint: everything when the
        width changed (rows are laid out by width), else only the rows that came into view."""
        index = self.index_of(self.selected)
        if index is not None:
            self._scroll_to(index)
        width = event.width if event is not None else self.winfo_width()
        if width != self._painted_width:
            self.redraw()
        else:
            self._paint_visible()

    def index_of(self, order_id: str | None) -> int | None:
        """Return the row number of an order, or None."""
        return next((i for i, o in enumerate(self.orders) if o.order_id == order_id), None)

    def select(self, order_id: str | None, notify: bool = True) -> None:
        """Select an order's row, scroll it into view and (by default) tell the screen."""
        self.selected = order_id
        index = self.index_of(order_id)
        if index is not None:
            self._scroll_to(index)
        self.redraw()
        if notify:
            self.on_select(order_id)

    def move(self, step: int) -> None:
        """Select the row above (step -1) or below (step +1)."""
        if not self.orders:
            return
        index = self.index_of(self.selected)
        index = 0 if index is None else max(0, min(len(self.orders) - 1, index + step))
        self.select(self.orders[index].order_id)

    def scroll(self, units: int) -> None:
        """Scroll by mouse-wheel steps."""
        if len(self.orders) * self.ROW > self.winfo_height():
            self.yview_scroll(units, "units")

    def _scroll_to(self, index: int) -> None:
        """Scroll so a row is fully visible."""
        total = max(1, len(self.orders) * self.ROW)
        top, bottom = index * self.ROW, (index + 1) * self.ROW
        view_top, view_bottom = (fraction * total for fraction in self.yview())
        if top < view_top:
            self.yview_moveto(top / total)
        elif bottom > view_bottom:
            self.yview_moveto((bottom - (view_bottom - view_top)) / total)

    def _row_at(self, y: int) -> int | None:
        """Return the row under a window y position, or None."""
        index = int(self.canvasy(y) // self.ROW)
        return index if 0 <= index < len(self.orders) else None

    def _on_motion(self, event) -> None:
        """Follow the pointer for the hover look."""
        self._set_hover(self._row_at(event.y))

    def _set_hover(self, index: int | None) -> None:
        """Record which row is hovered and repaint just the row it left and the row it entered."""
        if index == self._hover:
            return
        before, self._hover = self._hover, index
        for row in (before, index):
            if row is not None and row < len(self.orders):
                self._paint_row(row)

    def _on_click(self, event) -> None:
        """Select the clicked row and take the keyboard."""
        self.focus_set()
        index = self._row_at(event.y)
        if index is not None:
            self.select(self.orders[index].order_id)

    def follow_scroll(self, callback) -> None:
        """Also tell callback(first, last) where the list is scrolled, e.g. a ThinBar's set."""
        self._on_view = callback

    def _view_changed(self, first: str, last: str) -> None:
        """When the list scrolls, draw the rows that came into view, then pass the position on."""
        self._paint_visible()
        if self._on_view is not None:
            self._on_view(first, last)

    def _visible_rows(self) -> range:
        """Return the rows in view, plus one screenful above and below so a quick scroll never shows a gap."""
        height = max(self.winfo_height(), 1)
        top = self.canvasy(0)
        first = max(0, int((top - height) // self.ROW))
        last = min(len(self.orders), int((top + 2 * height) // self.ROW) + 1)
        return range(first, last)

    def _paint_visible(self) -> None:
        """Draw the rows in view that aren't drawn yet."""
        for index in self._visible_rows():
            if index not in self._painted:
                self._paint_row(index)

    def redraw(self) -> None:
        """Repaint the list: only the rows in view are drawn now, the others as they scroll in.

        A day has 200+ orders; drawing every row on every resize step took about 60 ms, which made dragging the
        window edge stutter. Drawing the dozen or so rows in view takes a few."""
        c = parts.colors()
        self.delete("all")
        self._painted.clear()
        width = max(self.winfo_width(), 1)
        self._painted_width = self.winfo_width()
        self.configure(scrollregion=(0, 0, width, max(len(self.orders) * self.ROW, 1)), yscrollincrement=self.ROW // 2)
        self._paint_visible()
        if not self.orders:
            self.create_text(width / 2, px(48), text="No orders match", font=theme.font("body"),
                             fill=parts.readable(c["muted_text"], c["surface"]))

    def _paint_row(self, index: int) -> None:
        """Draw one row (tagged row<index>, replacing what was drawn for it): highlight or divider, PO, pill, school."""
        c = parts.colors()
        tag = f"row{index}"
        self.delete(tag)
        self._painted.add(index)
        order = self.orders[index]
        width = max(self.winfo_width(), 1)
        body, caption = theme.font("body"), theme.font("caption")
        bold = (body[0], body[1], "bold")
        top = index * self.ROW
        chosen = order.order_id == self.selected
        ground = c["surface"]
        if chosen or index == self._hover:
            ground = theme.tint(c["accent"], 0.88, toward=c["surface"]) if chosen else c["hover"]
            self.create_polygon(widgets.rounded_rect_points(px(4), top + px(2), width - px(4), top + self.ROW - px(2), px(8)),
                                fill=ground, outline="", tags=tag)
        elif index:
            self.create_line(self.PAD, top, width - self.PAD, top, fill=c["border"], tags=tag)
        text, kind = fmt.status_pill(order.status, order.order_id in self.edited)
        pill = draw_pill(self, width - self.PAD, top + px(22), text, kind, ground, tag)
        if order.order_id in self.people:  # a person acted on it: their initials sit just before the pill
            size = px(actor.SIZE)
            pill += px(6) + actor.draw(self, width - self.PAD - pill - px(6) - size / 2, top + px(22),
                                       self.people[order.order_id], False, tag)
        po = elide(self, bold, fmt.po_label(order.order_id), width - 2 * self.PAD - pill - px(8))
        self.create_text(self.PAD, top + px(22), text=po, anchor="w", font=bold, fill=c["text"], tags=tag)
        due = fmt.due_short(order.due_date, self.today) if self.today else ""
        # The due date is never cut (the list is sorted by it): the school name gives way, then the note.
        tail = f"{fmt.DOT}{due}" + (f"{fmt.DOT}{self.notes[order.order_id]}" if order.order_id in self.notes else "")
        room = width - 2 * self.PAD
        measure = lambda words: int(self.tk.call("font", "measure", caption, words))  # noqa: E731
        if room - measure(tail) < self.MIN_SCHOOL:  # keep enough of the school to recognise; drop the note first
            tail = f"{fmt.DOT}{due}"
        school = elide(self, caption, order.school_name or "School name missing", room - measure(tail))
        line = school + tail
        self.create_text(self.PAD, top + px(44), text=line, anchor="w", font=caption,
                         fill=parts.readable(c["muted_text"], ground), tags=tag)
