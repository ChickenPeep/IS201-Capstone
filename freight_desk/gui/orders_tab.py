"""The All-orders screen: search and filter every order, then see its facts, automatic fixes (with Undo) and timeline."""
from __future__ import annotations

import logging
import tkinter as tk
from collections import Counter
from tkinter import ttk

from freight_desk.gui import format as fmt
from freight_desk.gui import actor, chrome, dialogs, parts, theme, widgets, wording
from freight_desk.gui.order_list import OrderList
from freight_desk.gui.parts import SPACE, label
from freight_desk.gui.desk import EDIT_ACTIONS
from freight_desk.models import CANCELLED, DROPPED, HELD, NEEDS_YOU
from freight_desk.gui.scale import px

# The All-orders chips: every status filter, then "By people" (orders a person worked on, latest first),
# second so someone who just fixed something by hand finds it in one click.
PEOPLE = "people"
FILTERS = (fmt.STATUS_FILTERS[0], ("By people", PEOPLE), *fmt.STATUS_FILTERS[1:])
UNDO_CLOSED = (DROPPED, CANCELLED)  # a dropped or cancelled order is closed: its fixes can't be undone

log = logging.getLogger(__name__)


class OrdersView(tk.Frame):
    """A CRM-style lookup: any order, everything that happened to it, oldest first."""

    LIST_WIDTH = px(400)

    def __init__(self, parent: tk.Misc, window) -> None:
        """Build the screen; refresh() fills it from the store."""
        c = parts.colors()
        super().__init__(parent, background=c["bg"])
        self.window = window
        self.status_filter: str | None = None
        self.selected: str | None = None
        self._detail_sig = None
        self._search_job = None
        self.message: tk.Label | None = None
        self.gate = parts.KeyGate()  # Ruling 26: a press within 750 ms of the last action does nothing
        self.held_options: list[dict] = []  # a held order's choices (Release, Edit, Cancel), in button order
        self.held_buttons: list[widgets.Button] = []
        self.held_message: tk.Label | None = None

        head = self.head = parts.frame(self)  # the title row (toasts appear at its right end)
        head.pack(fill="x", pady=(0, px(16)))
        label(head, "All orders", kind="title").pack(side="left")
        self.count_label = label(head, "", tone="muted")
        self.count_label.pack(side="left", padx=(px(12), 0), pady=(px(6), 0))

        tools = self.tools = parts.frame(self)
        tools.pack(fill="x", pady=(0, px(16)))
        search_box = self.search_box = parts.frame(tools)
        search_box.pack(side="left")
        label(search_box, f"Search PO, school, ZIP or carrier  ({window.shortcut_text('F')})", kind="caption",
              tone="muted").pack(fill="x")
        self.search_var = tk.StringVar()
        self.search = ttk.Entry(search_box, textvariable=self.search_var, font=theme.font("body"), width=24)
        self.search.pack(fill="x", pady=(px(4), 0))
        self.search_var.trace_add("write", lambda *_: self._search_soon())
        for key, step in (("<Down>", 1), ("<Up>", -1)):
            self.search.bind(key, lambda _e, s=step: (self.list.move(s), "break")[1])
        self.search.bind("<Return>", lambda _e: (self.list.move(0) if self.list.orders else None, "break")[1])
        self.search.bind("<Escape>", lambda _e: self.search_var.set(""))
        self.chips = chrome.Chips(tools, [name for name, _status in FILTERS], self._pick_filter)
        self.chips_below: bool | None = None  # chips beside the search box, or under it when they don't fit
        self._place_chips()
        tools.bind("<Configure>", lambda _e: self._place_chips(), add="+")

        body = parts.frame(self)
        body.pack(fill="both", expand=True)
        list_card = widgets.Card(body, padding=px(4))
        list_card.configure(width=self.LIST_WIDTH)
        list_card.pack(side="left", fill="y")
        list_card.pack_propagate(False)
        self.list = OrderList(list_card.body, self._on_select)
        bar = parts.ThinBar(list_card.body, self.list.yview)
        self.list.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y", pady=SPACE)
        self.list.pack(side="left", fill="both", expand=True, pady=px(4))
        detail_card = widgets.Card(body, padding=px(24))
        detail_card.pack(side="left", fill="both", expand=True, padx=(px(24), 0))
        self.detail = parts.ScrollFrame(detail_card.body)
        self.detail.pack(fill="both", expand=True)
        self.placeholder = label(self.detail.inner, "Pick an order on the left to see everything that happened to it.",
                                 tone="muted", wrap=True)
        self.placeholder.pack(fill="x")

    # ---------------------------------------------------------------- searching and filtering

    def _place_chips(self) -> None:
        """Put the filter chips beside the search box, or under it when larger text would push them off the edge."""
        room = self.tools.winfo_width()
        below = room > 1 and self.search_box.winfo_reqwidth() + px(24) + self.chips.winfo_reqwidth() > room
        if below == self.chips_below:
            return
        self.chips_below = below
        self.chips.pack_forget()
        if below:
            self.search_box.pack_configure(side="top", anchor="w")
            self.chips.pack(side="top", anchor="w", pady=(px(12), 0))
        else:
            self.search_box.pack_configure(side="left", anchor="center")
            self.chips.pack(side="left", padx=(px(24), 0), anchor="s", pady=(0, px(4)))

    def focus_search(self) -> None:
        """Put the cursor in the search box with its text selected."""
        self.search.focus_set()
        self.search.select_range(0, "end")

    def _search_soon(self) -> None:
        """Refresh shortly after typing stops, so each keystroke doesn't redraw the list."""
        if self._search_job is not None:
            self.after_cancel(self._search_job)
        self._search_job = self.after(150, self._search_now)

    def _search_now(self) -> None:
        """Run the pending search, showing its results from the top."""
        self._search_job = None
        self.refresh()
        self.list.yview_moveto(0)

    def _pick_filter(self, index: int) -> None:
        """Filter the list to one status, to the orders people worked on, or show all."""
        self.status_filter = FILTERS[index][1]
        self.refresh()
        self.list.yview_moveto(0)

    def refresh(self) -> None:
        """Redraw the list from the store and the detail when the selected order has changed."""
        desk = self.window.desk
        matching = desk.search_orders(self.search_var.get())
        touched = desk.decisions_by_order()
        by_status = Counter(o.status for o in matching)
        by_status[PEOPLE] = sum(o.order_id in touched for o in matching)
        self.chips.set_counts([len(matching) if status is None else by_status.get(status, 0) for _name, status in FILTERS])
        if self.status_filter == PEOPLE:  # the order just worked on comes first, so a mistake is easy to find again
            shown = [o for o in matching if o.order_id in touched]
            shown.sort(key=lambda o: (touched[o.order_id][-1]["at"], touched[o.order_id][-1]["id"]), reverse=True)
            order_words = "latest change first"
        else:
            shown = [o for o in matching if self.status_filter is None or o.status == self.status_filter]
            shown.sort(key=lambda o: (o.due_date is None, o.due_date, o.order_id))
            order_words = "soonest due first"
        self.count_label.configure(text=f"{len(shown):,} shown · {order_words}" if shown else "")
        term = self.search_var.get().strip().lower()
        by_name = {c.carrier_id for c in desk.ref.carriers if term and term in c.name.lower()}
        notes = {o.order_id: desk.carrier_name(o.carrier_id) for o in shown if o.carrier_id in by_name}
        if len(set(notes.values())) <= 1 and len(notes) == len(shown):
            notes = {}  # every row has the same carrier: the search box already says which
        self._place_chips()  # the counts may have widened the chips
        people = {order_id: rows[-1]["who"] for order_id, rows in touched.items()}
        self.list.set_orders(shown, desk.clock.today, self.selected, notes, desk.edited_ids(), people)  # one repaint; a hidden order is unselected
        self.selected = self.list.selected  # so the detail never shows an order the list no longer does
        self._render_detail()

    def show_order(self, order_id: str) -> None:
        """Select an order from elsewhere (clearing filters that would hide it)."""
        self.search_var.set("")
        if self._search_job is not None:  # clearing the box queued a search that would scroll back to the top
            self.after_cancel(self._search_job)
            self._search_job = None
        self.status_filter = None
        self.chips.select(0)
        self.selected = order_id
        self.refresh()
        self.list.select(order_id, notify=False)
        self.after_idle(lambda: self.list.select(order_id, notify=False))  # again once laid out, so its row scrolls into view

    def reset(self) -> None:
        """Clear the search, the filter and the selection, for a new day."""
        self.search_var.set("")
        if self._search_job is not None:  # no search left pending: refresh() runs when the screen shows
            self.after_cancel(self._search_job)
            self._search_job = None
        self.status_filter = None
        self.chips.select(0)
        self.selected = self.list.selected = None
        self._detail_sig = None
        self.list.yview_moveto(0)

    def _on_select(self, order_id: str | None) -> None:
        """Show the picked order's detail."""
        self.selected = order_id
        self._render_detail()

    # ---------------------------------------------------------------- detail

    def _render_detail(self) -> None:
        """Draw the selected order's facts, fixes and timeline, unless they already show exactly this."""
        desk = self.window.desk
        order = desk.store.get_order(self.selected) if self.selected else None
        if order is None:
            sig = None
        else:
            events, fixes = desk.store.events(order.order_id), desk.store.fixes(order.order_id)
            sig = repr((order.to_dict(), len(events), [f["undone"] for f in fixes], desk.clock.today))
        if sig == self._detail_sig and sig is not None:
            return
        self._detail_sig = sig
        for child in self.detail.inner.winfo_children():
            child.destroy()
        self.held_options, self.held_buttons, self.held_message = [], [], None
        if order is None:
            label(self.detail.inner, "Pick an order on the left to see everything that happened to it.",
                  tone="muted", wrap=True).pack(fill="x")
            return
        content = parts.frame(self.detail.inner)
        content.pack(fill="both", expand=True)
        self._facts(content, order)
        self._fixes(content, order, fixes)
        self._timeline(content, events)
        self.message = label(content, "", tone="danger", wrap=True)
        self.message.pack(fill="x", pady=(px(12), 0))
        self.detail.to_top()
        self.after_idle(self.detail.to_top)  # again once the new contents are laid out, so it always opens at the top

    def _facts(self, parent: tk.Misc, order) -> None:
        """Show the order's header, size and key facts in two columns."""
        desk, today = self.window.desk, self.window.desk.clock.today
        head = parts.frame(parent)
        head.pack(fill="x")
        decisions = desk.decisions_by_order().get(order.order_id, [])
        edited = any(d["action"] in EDIT_ACTIONS for d in decisions)
        widgets.Pill(head, *fmt.status_pill(order.status, edited)).pack(side="left")
        said = actor.headline(order.status, decisions)
        if said is not None:  # who handled it: the tool on its own, or a person by hand
            words, auto, who = said
            actor.Mark(head, who, auto).pack(side="left", padx=(px(12), px(6)))
            label(head, words, tone="muted" if auto else "text", bold=not auto).pack(side="left")
        label(parent, order.school_name or "School name missing", kind="title", wrap=True).pack(fill="x", pady=(px(12), 0))
        label(parent, f"{fmt.po_label(order.order_id)}{fmt.DOT}{fmt.size_text(order)}", tone="muted",
              wrap=True).pack(fill="x", pady=(px(4), 0))
        due = fmt.due_text(order.due_date, today).removeprefix("Due ")
        facts = [("Due", due[:1].upper() + due[1:]),
                 ("Ships", fmt.short_date(order.ship_date) if order.ship_date else "No ship date"),
                 ("Arrives", fmt.short_date(order.delivery_date) if order.delivery_date else "Not yet"),
                 ("Carrier", desk.carrier_name(order.carrier_id) or "Not booked"),
                 ("Price", fmt.money(order.price) if order.price is not None else "Not yet"),
                 ("Address", fmt.address_text(order.street, order.city, order.state, order.zip))]
        grid = parts.frame(parent)
        grid.pack(fill="x", pady=(px(16), 0))
        grid.columnconfigure((0, 1, 2), weight=1, uniform="facts")
        for index, (name, value) in enumerate(facts):
            cell = parts.frame(grid)
            cell.grid(row=index // 3, column=index % 3, sticky="nwe", pady=(0, px(12)), padx=(0, px(16)))
            label(cell, name, kind="caption", tone="muted").pack(fill="x")
            label(cell, value, wrap=True).pack(fill="x")
        if order.status == NEEDS_YOU:
            box = parts.frame(parent)
            box.pack(fill="x", pady=(px(4), 0))
            label(box, wording.readable(order.reason_text, {}), tone="danger", wrap=True).pack(fill="x")
            widgets.Button(box, "Decide in Needs you", kind="secondary",
                           command=lambda: self.window.show("queue", select=order.order_id)).pack(anchor="w",
                                                                                                  pady=(SPACE, 0))
        elif order.status == HELD:
            self._held_choices(parent, order)

    # ---------------------------------------------------------------- a held order's choices

    def _held_choices(self, parent: tk.Misc, order) -> None:
        """Offer a held order's choices (Release first, then Edit and Cancel) with the queue's buttons."""
        box = parts.frame(parent)
        box.pack(fill="x", pady=(px(4), 0))
        label(box, "On hold: the tool leaves this order alone until you release it.", tone="muted",
              wrap=True).pack(fill="x")
        self.held_options = self.window.desk.engine.options_for(order.order_id)
        self.held_message = label(box, "", tone="danger", wrap=True)  # packed above the buttons only on a problem
        flow = self.held_flow = parts.Flow(box, gap=SPACE // 2)
        flow.pack(fill="x", pady=(SPACE, 0))
        for index, spec in enumerate(fmt.button_specs(self.held_options)):
            button = widgets.Button(flow, spec["option"]["label"], kind=spec["kind"],
                                    command=lambda i=index, o=order.order_id: self.run_held_option(o, i))
            self.held_buttons.append(flow.add(button))

    def run_held_option(self, order_id: str, index: int) -> None:
        """Run one of a held order's choices: Edit opens the edit dialog, the others act at once."""
        if index >= len(self.held_options) or not self.gate.allow():
            return
        option, desk = self.held_options[index], self.window.desk
        if option["action"] == "edit_field":
            self.gate.hold()  # the dialog opening counts as an action
            order = desk.store.get_order(order_id)
            dialogs.EditField(self.window.root, fmt.po_label(order_id), order, fmt.default_edit_field(order.reason_code),
                              on_save=lambda field, raw: self._held_edit(order_id, field, raw))
            return
        try:
            after = desk.act(order_id, option)
        except ValueError as error:
            self._held_problem(str(error.args[0]) if error.args else fmt.FALLBACK_PROBLEM)
            return
        except Exception:  # noqa: BLE001 - anything unplanned: one plain line here, the details in the log
            log.exception("Held-order option %r failed on %s", option.get("label"), order_id)
            self._held_problem(fmt.FALLBACK_PROBLEM)
            return
        self._held_done(after)

    def _held_edit(self, order_id: str, field: str, raw: str) -> None:
        """Save an edited field (a ValueError goes back to the dialog), then finish like any other action."""
        after = self.window.desk.edit(order_id, field, raw)
        self.after_idle(lambda: self._held_done(after))

    def _held_done(self, after) -> None:
        """Confirm a held order's action with a toast and redraw the screen."""
        self.gate.hold()
        self.window.toast.show(*fmt.outcome_toast(after, self.window.desk.carrier_name(after.carrier_id)))
        self._detail_sig = None
        self.window.refresh()

    def _held_problem(self, text: str) -> None:
        """Show why a held order's action didn't happen, just above its buttons."""
        if self.held_message is not None and self.held_message.winfo_exists():
            parts.set_text(self.held_message, text)
            if not self.held_message.winfo_ismapped():
                self.held_message.pack(fill="x", pady=(SPACE, 0), before=self.held_flow)

    def _section(self, parent: tk.Misc, title: str, count: int | None = None) -> None:
        """Add a section heading with a rule above it."""
        parts.rule(parent).pack(fill="x", pady=(px(20), px(16)))
        row = parts.frame(parent)
        row.pack(fill="x", pady=(0, SPACE))
        label(row, title, kind="section").pack(side="left")
        if count is not None:
            label(row, f"{count}", tone="muted").pack(side="left", padx=(SPACE, 0))

    def _fixes(self, parent: tk.Misc, order, fixes: list[dict]) -> None:
        """List the automatic fixes: before → after, the evidence, and an Undo button (or Undone).

        A dropped or cancelled order is closed, so its fixes (the drop itself included) show no Undo."""
        if not fixes:
            return
        names = wording.customer_names(self.window.desk.ref)
        self._section(parent, "Automatic fixes", len(fixes))
        for fix in fixes:
            row = parts.frame(parent)
            row.pack(fill="x", pady=(0, px(12)))
            side = parts.frame(row)
            side.pack(side="right", anchor="n", padx=(px(16), 0))
            if fix["undone"]:
                widgets.Pill(side, "Undone", "cancelled").pack(pady=(px(4), 0))
            elif order.status not in UNDO_CLOSED:
                widgets.Button(side, "Undo", kind="secondary",
                               command=lambda f=fix: self._undo(order.order_id, f["id"])).pack()
            text = parts.frame(row)
            text.pack(side="left", fill="x", expand=True)
            label(text, wording.fix_text(fix, names), bold=True, wrap=True).pack(fill="x", pady=(px(4), 0))
            for line in fix["evidence"]:
                line = wording.readable(line, names)
                label(text, f"• {line[:1].upper()}{line[1:]}", kind="caption", tone="muted", wrap=True).pack(
                    fill="x", pady=(px(2), 0))

    def _timeline(self, parent: tk.Misc, events: list[dict]) -> None:
        """Show every event, oldest first: time, a glyph in a soft circle, and the message."""
        self._section(parent, "Timeline", len(events))
        names = wording.customer_names(self.window.desk.ref)
        c = parts.colors()
        ground = c["surface"]
        time_width = int(self.tk.call("font", "measure", theme.font("caption"), "12:00 PM")) + SPACE
        for event in events:
            row = parts.frame(parent)
            row.pack(fill="x", pady=(0, SPACE))
            slot = parts.frame(row, width=time_width, height=px(24))
            slot.pack_propagate(False)
            slot.pack(side="left", anchor="n")
            label(slot, fmt.clock_text(event["at"]), kind="caption", tone="muted").pack(side="left")
            glyph, tone = fmt.event_glyph(event["kind"])
            dot = tk.Canvas(row, width=px(24), height=px(24), background=ground, highlightthickness=0, borderwidth=0)
            soft = theme.tint(parts.tone_color(tone, ground), 0.85, toward=ground)
            dot.create_oval(0, 0, px(24) - 1, px(24) - 1, fill=soft, outline="")
            dot.create_text(px(12), px(12), text=glyph, fill=parts.tone_color(tone, soft), font=widgets.bold("caption"))
            dot.pack(side="left", anchor="n", padx=(0, px(12)))
            # Cleaning events keep their capitals: the change they record may be only the capitals.
            words = fmt.plain_message(event["message"]) if event["kind"] == "CLEANED" else \
                wording.readable(event["message"], names)
            label(row, words, wrap=True).pack(side="left", fill="x", expand=True, pady=(px(2), 0))

    def _undo(self, order_id: str, fix_id: int) -> None:
        """Undo an automatic fix; the order goes to Needs you showing both values."""
        try:
            self.window.desk.undo(order_id, fix_id)
        except ValueError as error:
            self._problem(str(error.args[0]) if error.args else fmt.FALLBACK_PROBLEM)
            return
        except Exception:  # noqa: BLE001 - anything unplanned: one plain line here, the details in the log
            log.exception("Undoing fix %s on %s failed", fix_id, order_id)
            self._problem(fmt.FALLBACK_PROBLEM)
            return
        self.window.toast.show(f"Fix undone. {fmt.po_label(order_id)} is in Needs you with both values.", "info")
        self._detail_sig = None
        self.window.refresh()

    def _problem(self, text: str) -> None:
        """Show why an Undo didn't happen, under the order's timeline."""
        if self.message is not None and self.message.winfo_exists():
            parts.set_text(self.message, text)
