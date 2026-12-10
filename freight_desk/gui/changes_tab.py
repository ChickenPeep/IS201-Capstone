"""The Change log screen: every change to every order in one list, newest first, with who made it and what changed."""
from __future__ import annotations

import tkinter as tk

from freight_desk.gui import actor, chrome, parts, theme, widgets, wording
from freight_desk.gui import format as fmt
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
        self.row_frames: list[tk.Frame] = []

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
        self.page = parts.ScrollFrame(card.body, edges=True)
        self.page.pack(fill="both", expand=True)

    def _pick_filter(self, index: int) -> None:
        """Show all changes, only the tool's, or only people's."""
        self.filter = index
        self._sig = None
        self.refresh()
        self.page.to_top()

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
        self._draw()

    def _draw(self) -> None:
        """Rebuild the rows: time, a who pill, the order, and what changed (before → after)."""
        for child in self.page.inner.winfo_children():
            child.destroy()
        self.row_frames = []
        if not self.rows:
            label(self.page.inner, EMPTY, tone="muted", wrap=True).pack(fill="x", padx=px(16), pady=px(16))
            return
        orders = {o.order_id: o for o in self.window.desk.store.orders()}
        time_width = widgets.measure(self, theme.font("caption"), "12:00 PM") + SPACE
        who_width = max(widgets.measure(self, widgets.bold("caption"), r["who"]) for r in self.rows)
        who_width += px(actor.SIZE) + px(8) + 2 * SPACE
        cursor = widgets.hand_cursor(self)
        for index, row in enumerate(self.rows):
            if index:
                parts.rule(self.page.inner).pack(fill="x", padx=px(16))
            box = parts.frame(self.page.inner)  # the row's hover ground: it lights up so the row reads as a link
            box.pack(fill="x", padx=px(4))
            line = parts.frame(box)
            line.pack(fill="x", padx=px(12), pady=px(12))
            slot = parts.frame(line, width=time_width, height=px(24))
            slot.pack_propagate(False)
            slot.pack(side="left", anchor="n")
            label(slot, fmt.clock_text(row["at"]), kind="caption", tone="muted").pack(side="left")
            who = parts.frame(line, width=who_width, height=px(24))
            who.pack_propagate(False)
            who.pack(side="left", anchor="n")
            actor.Mark(who, row["who"], row["auto"]).pack(side="left")
            label(who, row["who"], kind="caption", bold=True, tone="muted" if row["auto"] else "text").pack(
                side="left", padx=(px(8), 0))
            label(line, OPEN, kind="caption", bold=True, tone="accent").pack(side="right", anchor="n",
                                                                           padx=(px(16), 0), pady=(px(2), 0))
            if row["undone"]:
                widgets.Pill(line, "Undone", "cancelled").pack(side="right", anchor="n", padx=(px(16), 0))
            text = parts.frame(line)
            text.pack(side="left", fill="x", expand=True)
            order = orders.get(row["order_id"])
            head = parts.frame(text)
            head.pack(fill="x", pady=(px(2), 0))
            label(head, fmt.po_label(row["order_id"]), kind="caption", bold=True, tone="accent").pack(side="left")
            if order is not None and order.school_name:
                label(head, f"{fmt.DOT}{order.school_name}", kind="caption", tone="muted").pack(side="left")
            label(text, row["what"], bold=True, wrap=True).pack(fill="x", pady=(px(2), 0))
            if row["note"]:
                label(text, f"Why: {row['note']}", kind="caption", tone="muted", wrap=True).pack(fill="x", pady=(px(2), 0))
            parts.bind_tree(box, "<ButtonRelease-1>", lambda _e, o=row["order_id"]: self.open(o))
            parts.bind_tree(box, "<Enter>", lambda _e, b=box: self._hover(b))
            parts.bind_tree(box, "<Leave>", lambda _e, b=box: self.after_idle(self._hover, b))
            stack = [box]
            while stack:  # the pointing hand anywhere on the row, so it reads as something to click
                widget = stack.pop()
                widget.configure(cursor=cursor)
                stack.extend(widget.winfo_children())
            box.line = line
            self.row_frames.append(line)

    def _hover(self, box: tk.Frame) -> None:
        """Tint a row while the pointer is over it (and clear it when the pointer leaves), like a link."""
        if not box.winfo_exists():
            return
        under = self.winfo_containing(*self.winfo_pointerxy())
        inside = under is not None and str(under).startswith(str(box))
        if getattr(box, "lit", False) == inside:
            return
        c = parts.colors()
        ground = c["hover"] if inside else c["surface"]
        box.lit = inside
        stack = [box]
        while stack:  # repaint the row's frames, labels and marks on the new ground (pills keep their own)
            widget = stack.pop()
            if isinstance(widget, (tk.Frame, tk.Label, actor.Mark)):
                widget.configure(background=ground)
            stack.extend(widget.winfo_children())

    def open(self, order_id: str) -> None:
        """Open one order on All orders, showing its facts and full timeline."""
        self.window.show("orders", select=order_id)

    def reset(self) -> None:
        """Forget the filter and the drawn rows, for a new day."""
        self.filter = 0
        self.chips.select(0)
        self._sig = None
        self.page.to_top()
