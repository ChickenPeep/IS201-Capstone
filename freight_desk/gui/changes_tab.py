"""The Change log screen: every change to every order in one list, newest first, with who made it and what changed."""
from __future__ import annotations

import bisect
import tkinter as tk

from freight_desk.gui import actor, chrome, parts, theme, widgets, wording
from freight_desk.gui import format as fmt
from freight_desk.gui.drawing import keep_together
from freight_desk.gui.order_list import draw_pill
from freight_desk.gui.parts import SPACE, label
from freight_desk.gui.scale import px

AUTO_WHO = "Automatic"   # the who pill on changes the tool made on its own (a person's shows their name)
FILTERS = ("All", "Automatic", "By people")
OPEN = "Open order ›"
EMPTY = "No changes yet. Automatic fixes and anything a person changes on an order show up here."


def change_rows(store, names: dict[str, str]) -> list[dict]:
    """Return every change, newest first: automatic fixes and people's decisions, each with who, what and when.

    Each row: at, order_id, who, auto (True for the tool), what (one line), note (the evidence or '') and undone."""
    rows = []
    for fix in store.fixes():
        evidence = [wording.readable(line, names) for line in fix["evidence"]]
        rows.append({"at": fix["at"], "order_id": fix["order_id"], "who": AUTO_WHO, "auto": True,
                     "what": wording.fix_text(fix, names), "note": "; ".join(evidence), "undone": fix["undone"]})
    for decision in store.decisions():
        rows.append({"at": decision["at"], "order_id": decision["order_id"], "who": decision["who"], "auto": False,
                     "what": wording.readable(decision["detail"], names), "note": "", "undone": False})
    rows.reverse()  # so among changes at the same minute the one recorded last (a person's, after a fix) comes first
    rows.sort(key=lambda r: r["at"], reverse=True)
    return rows


def keep(row: dict, filter_index: int) -> bool:
    """Return True when a row passes the chosen filter (All, Automatic or By people)."""
    return filter_index == 0 or row["auto"] == (filter_index == 1)


class ChangeList(tk.Canvas, parts.ScrollTarget):
    """Every change drawn on one canvas: time, who mark, order, what changed and why. Click a row to open its order.

    The log can hold hundreds of changes. Building a dozen Tk widgets per row (and rebuilding them all on each new
    change) left Windows drawing blank or overlapping rows while it caught up. Canvas items are far cheaper: the
    rows are text and shapes on one surface, redrawn only when the rows or the width change."""

    PAD_X = px(16)   # the row's text inset from the card's edge
    PAD_Y = px(12)   # space above and below a row's contents
    GAP = px(2)      # between the lines inside a row
    LINE = px(24)    # the time and who column's line height

    def __init__(self, parent: tk.Misc, on_open) -> None:
        """Build the empty list; on_open(order_id) runs when a row is clicked."""
        c = parts.colors()
        super().__init__(parent, background=c["surface"], highlightthickness=0, borderwidth=0, width=1, height=1,
                         cursor=widgets.hand_cursor(parent))
        self.on_open = on_open
        self.rows: list[dict] = []
        self.schools: dict[str, str] = {}
        self.boxes: list[tuple[int, int]] = []  # each row's (top, bottom) in canvas coordinates
        self._drawn_width = 0
        self._hover: int | None = None
        self._resize_job = None
        self.bind("<Configure>", self._on_resize)
        self.bind("<Motion>", lambda e: self._set_hover(self._row_at(e.y)))
        self.bind("<Leave>", lambda _e: self._set_hover(None))
        self.bind("<ButtonRelease-1>", self._on_click)
        self.bind("<Destroy>", lambda _e: self._cancel_resize(), add="+")

    def set_rows(self, rows: list[dict], schools: dict[str, str]) -> None:
        """Show these rows (newest first) in one repaint."""
        self.rows, self.schools = list(rows), dict(schools)
        self.redraw()

    def scroll(self, units: int) -> None:
        """Scroll by mouse-wheel steps, when the rows overflow."""
        if self.boxes and self.boxes[-1][1] > self.winfo_height():
            self.yview_scroll(units, "units")

    def _on_resize(self, event) -> None:
        """Re-lay the rows when the width changes, once the drag pauses (wrapping depends on the width)."""
        if event.width == self._drawn_width:
            return
        self._cancel_resize()
        if self._drawn_width <= px(80):  # first real size (it was drawn before it had one): draw now, no narrow flash
            self.redraw()
        else:
            self._resize_job = self.after(60, self.redraw)

    def _cancel_resize(self) -> None:
        if self._resize_job is not None:
            self.after_cancel(self._resize_job)
            self._resize_job = None

    def redraw(self) -> None:
        """Draw every row at the canvas's current width."""
        self._resize_job = None
        if self.winfo_width() <= 1:  # not laid out yet: _on_resize draws it once it has a width
            self._drawn_width = 0
            return
        c = parts.colors()
        self.delete("all")
        self.boxes, self._hover = [], None
        width = max(self.winfo_width(), 1)
        self._drawn_width = self.winfo_width()
        if not self.rows:
            self.create_text(self.PAD_X, self.PAD_X, text=EMPTY, anchor="nw", font=theme.font("body"),
                             fill=parts.readable(c["muted_text"], c["surface"]), width=max(width - 2 * self.PAD_X, 40))
            self.configure(scrollregion=(0, 0, width, 1))
            return
        caption, body = theme.font("caption"), theme.font("body")
        bold_caption, bold_body = widgets.bold("caption"), (body[0], body[1], "bold")
        time_w = widgets.measure(self, caption, "12:00 PM") + SPACE
        who_w = max(widgets.measure(self, bold_caption, r["who"]) for r in self.rows) + px(actor.SIZE) + px(8) + 2 * SPACE
        open_w = widgets.measure(self, bold_caption, OPEN)
        muted = parts.readable(c["muted_text"], c["surface"])
        accent = parts.readable(c["accent"], c["surface"])
        left, right = self.PAD_X, width - self.PAD_X
        text_x = left + time_w + who_w
        top = 0
        for index, row in enumerate(self.rows):
            tag = f"row{index}"
            y = top + self.PAD_Y
            self.create_rectangle(px(4), top, width - px(4), top + 1, fill=c["surface"], outline="",
                                  tags=(tag, f"bg{index}"))  # the hover ground, sized once the row's height is known
            middle = y + self.LINE / 2
            self.create_text(left, middle, text=fmt.clock_text(row["at"]), anchor="w", font=caption, fill=muted,
                             tags=tag)
            mark = actor.draw(self, left + time_w + px(actor.SIZE) / 2, middle, row["who"], row["auto"], tag)
            self.create_text(left + time_w + mark + px(8), middle, text=row["who"], anchor="w", font=bold_caption,
                             fill=muted if row["auto"] else c["text"], tags=tag)
            self.create_text(right, y + self.GAP, text=OPEN, anchor="ne", font=bold_caption, fill=accent, tags=tag)
            text_right = right - open_w - px(16)
            if row["undone"]:
                pill = draw_pill(self, text_right, middle, "Undone", "cancelled", c["surface"], tag)
                text_right -= pill + px(16)
            wrap = max(px(80), text_right - text_x)
            y += self.GAP
            po = self.create_text(text_x, y, text=fmt.po_label(row["order_id"]), anchor="nw", font=bold_caption,
                                  fill=accent, tags=tag)
            school = self.schools.get(row["order_id"])
            if school:
                x = self.bbox(po)[2]
                self.create_text(x, y, text=f"{fmt.DOT}{school}", anchor="nw", font=caption, fill=muted, tags=tag)
            y += widgets.linespace(self, caption) + self.GAP
            what = self.create_text(text_x, y, text=keep_together(row["what"]), anchor="nw", font=bold_body,
                                    fill=c["text"], width=wrap, tags=tag)
            y = self.bbox(what)[3]
            if row["note"]:
                note = self.create_text(text_x, y + self.GAP, text=keep_together(f"Why: {row['note']}"), anchor="nw",
                                        font=caption, fill=muted, width=wrap, tags=tag)
                y = self.bbox(note)[3]
            bottom = max(y, top + self.PAD_Y + self.LINE) + self.PAD_Y
            self.coords(f"bg{index}", px(4), top, width - px(4), bottom)
            if index:
                self.create_line(left, top, right, top, fill=c["border"], tags=tag)
            self.boxes.append((top, bottom))
            top = bottom
        self.configure(scrollregion=(0, 0, width, top), yscrollincrement=px(24))

    def _row_at(self, y: int) -> int | None:
        """Return the row under a window y position, or None."""
        cy = self.canvasy(y)
        index = bisect.bisect_right([top for top, _ in self.boxes], cy) - 1
        return index if 0 <= index < len(self.boxes) and cy < self.boxes[index][1] else None

    def _set_hover(self, index: int | None) -> None:
        """Tint the row under the pointer, like a link."""
        if index == self._hover:
            return
        c = parts.colors()
        if self._hover is not None:
            self.itemconfigure(f"bg{self._hover}", fill=c["surface"])
        self._hover = index
        if index is not None:
            self.itemconfigure(f"bg{index}", fill=c["hover"])

    def _on_click(self, event) -> None:
        """Open the clicked row's order."""
        index = self._row_at(event.y)
        if index is not None:
            self.on_open(self.rows[index]["order_id"])


class ChangesView(tk.Frame):
    """A read-only log: who changed which order, what it was before and after, and when. Click a row to open it."""

    def __init__(self, parent: tk.Misc, window) -> None:
        """Build the screen; refresh() fills it from the store."""
        c = parts.colors()
        super().__init__(parent, background=c["bg"])
        self.window = window
        self.filter = 0
        self._sig = None
        self.rows: list[dict] = []    # the rows shown, in order

        head = self.head = parts.frame(self)  # the title row (toasts appear at its right end)
        head.pack(fill="x", pady=(0, px(16)))
        label(head, "Change log", kind="title").pack(side="left")
        self.count_label = label(head, "", tone="muted")
        self.count_label.pack(side="left", padx=(px(12), 0), pady=(px(6), 0))

        tools = parts.frame(self)
        tools.pack(fill="x", pady=(0, px(16)))
        self.chips = chrome.Chips(tools, list(FILTERS), self._pick_filter)
        self.chips.pack(side="left")

        card = widgets.Card(self, padding=px(8))
        card.pack(fill="both", expand=True)
        self.list = ChangeList(card.body, self.open)
        bar = parts.ThinBar(card.body, self.list.yview)
        self.list.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y", padx=(SPACE // 2, 0))
        self.list.pack(side="left", fill="both", expand=True)

    def _pick_filter(self, index: int) -> None:
        """Show all changes, only the tool's, or only people's."""
        self.filter = index
        self._sig = None
        self.refresh()
        self.list.yview_moveto(0)

    def refresh(self) -> None:
        """Redraw the list when a change was added or undone since the last time."""
        desk = self.window.desk
        all_rows = change_rows(desk.store, wording.customer_names(desk.ref))
        sig = (self.filter, len(all_rows), sum(r["undone"] for r in all_rows))
        if sig == self._sig:
            return
        self._sig = sig
        auto = sum(r["auto"] for r in all_rows)
        self.chips.set_counts([len(all_rows), auto, len(all_rows) - auto])
        self.rows = [r for r in all_rows if keep(r, self.filter)]
        self.count_label.configure(text=f"{len(self.rows):,} shown · newest first" if self.rows else "")
        wanted = {r["order_id"] for r in self.rows}
        schools = {o.order_id: o.school_name for o in desk.store.orders() if o.order_id in wanted and o.school_name}
        self.list.set_rows(self.rows, schools)

    def open(self, order_id: str) -> None:
        """Open one order on All orders, showing its facts and full timeline."""
        self.window.show("orders", select=order_id)

    def reset(self) -> None:
        """Forget the filter and the drawn rows, for a new day."""
        self.filter = 0
        self.chips.select(0)
        self._sig = None
        self.list.yview_moveto(0)
