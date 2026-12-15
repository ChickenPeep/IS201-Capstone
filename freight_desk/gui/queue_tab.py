"""The "Needs you" screen: the queue of order cards (soonest due first) and the decision panel for the selected one."""
from __future__ import annotations

import logging
import tkinter as tk

from freight_desk.gui import decision, dialogs, parts, widgets
from freight_desk.gui import format as fmt
from freight_desk.gui.parts import SPACE, label
from freight_desk.models import NEEDS_YOU
from freight_desk.gui.scale import px

CARD_GAP = px(12)  # space between queue cards
PANEL_GAP = px(24)  # space between the decision panel's facts and its choices
FACTS_MIN = px(180)  # the choices are pinned in view only while the facts still get this much (reason, school, evidence)

log = logging.getLogger(__name__)


class QueueView(tk.Frame):
    """The default screen. Only orders the tool couldn't resolve appear here, one decision each."""

    LIST_WIDTH = px(368)

    def __init__(self, parent: tk.Misc, window) -> None:
        """Build the empty screen; refresh() fills it from the store."""
        c = parts.colors()
        super().__init__(parent, background=c["bg"])
        self.window = window
        self.gate = parts.KeyGate()  # Ruling 26: no keyboard action within 750 ms of the last action or key press
        self.cards: dict[str, dict] = {}  # order_id → {"wrapper", "card", "sig"}
        self.order_ids: list[str] = []
        self.selected: str | None = None
        self.options: list[dict] = []
        self.buttons: list[widgets.Button] = []
        self.message: tk.Label | None = None
        self.flow: parts.Flow | None = None
        self._panel_sig = None
        self._prefer_index = 0
        self._picked = False  # True once the coordinator picks a card; until then the top card stays selected
        self._built = False
        self._pinned = True  # choices pinned under the facts; False on a short window, where the whole panel scrolls
        self._choices: tk.Frame | None = None  # what holds the choices: the footer, or a frame under the facts
        self._unpinned_at = 0  # the panel height at which the choices stopped being pinned

        head = self.head = parts.frame(self)  # the title row (toasts appear at its right end)
        head.pack(fill="x", pady=(0, px(16)))
        label(head, "Needs you", kind="title").pack(side="left")
        self.count_label = label(head, "", tone="muted")
        self.count_label.pack(side="left", padx=(px(12), 0), pady=(px(6), 0))

        self.body = parts.frame(self)
        self.body.pack(fill="both", expand=True)
        self.list = parts.ScrollFrame(self.body, takefocus=True, edges=True)
        self.list.configure(width=self.LIST_WIDTH)
        self.list.pack(side="left", anchor="n")
        self.list.pack_propagate(False)
        self.body.bind("<Configure>", lambda _e: self._fit_list(), add="+")
        self.list.inner.bind("<Configure>", lambda _e: self._fit_list(), add="+")
        self.panel_card = widgets.Card(self.body, padding=px(24))
        self.panel_card.pack(side="left", fill="both", expand=True, padx=(px(24), 0))
        self.panel = parts.ScrollFrame(self.panel_card.body, edges=True)
        self.panel.pack(fill="x", pady=(0, PANEL_GAP))
        self.footer = parts.frame(self.panel_card.body)  # the choices: right under the facts, or pinned when they scroll
        self.footer.pack(fill="x")
        self.panel_card.body.bind("<Configure>", lambda _e: self._fit_panel(), add="+")
        self.panel.inner.bind("<Configure>", lambda _e: self._fit_panel(), add="+")
        self.footer.bind("<Configure>", lambda _e: self._fit_panel(), add="+")  # the choices can change height
        # after they are drawn (price tiles go side by side once their row has its width)

        self.empty = parts.frame(self)
        self._build_empty()

    # ---------------------------------------------------------------- empty state

    def _build_empty(self) -> None:
        """Build the calm message shown when nothing needs the coordinator."""
        c = parts.colors()
        holder = parts.frame(self.empty)
        holder.place(relx=0.5, rely=0.38, anchor="center")
        soft, strong = widgets.pill_colors("booked", c["bg"])
        mark = tk.Canvas(holder, width=px(72), height=px(72), background=c["bg"], highlightthickness=0, borderwidth=0)
        mark.create_oval(0, 0, px(72) - 1, px(72) - 1, fill=soft, outline="")
        mark.create_text(px(36), px(37), text="✓", fill=strong, font=widgets.bold("title"))
        mark.pack()
        self.empty_title = label(holder, "", kind="title")
        self.empty_title.configure(anchor="center", justify="center")
        self.empty_title.pack(pady=(px(16), 0))
        self.empty_body = label(holder, "", tone="muted")
        self.empty_body.configure(anchor="center", justify="center")
        self.empty_body.pack(pady=(SPACE, 0))
        widgets.Button(holder, "See all orders", kind="secondary",
                       command=lambda: self.window.show("orders")).pack(pady=(px(24), 0))

    def _show_empty(self, empty: bool) -> None:
        """Swap between the queue and the empty-state message."""
        if empty:
            counts = self.window.desk.counts()
            title, body = fmt.empty_state(counts["total"], counts["handled"])
            self.empty_title.configure(text=title)
            self.empty_body.configure(text=body)
            if not self.empty.winfo_manager():  # packed or not (winfo_ismapped is False while the screen is hidden)
                self.body.pack_forget()
                self.empty.pack(fill="both", expand=True)
        elif not self.body.winfo_manager():
            self.empty.pack_forget()
            self.body.pack(fill="both", expand=True)

    # ---------------------------------------------------------------- cards

    def _signature(self, order) -> tuple:
        """Return what a queue card shows, so a card is rebuilt only when that changes."""
        return (order.reason_code, order.due_date, order.pallets, order.weight_lb, order.order_value_usd,
                order.school_name, self.window.desk.clock.today)

    def _fill_card(self, card: widgets.Card, order) -> None:
        """Draw one queue card: PO and due date, school, size, and the reason as a pill."""
        for child in card.body.winfo_children():
            child.destroy()
        today = self.window.desk.clock.today
        body = card.body
        top = parts.frame(body)
        top.pack(fill="x")
        label(top, fmt.po_label(order.order_id), bold=True).pack(side="left")
        urgent = fmt.due_urgent(order.due_date, today)
        label(top, fmt.due_short(order.due_date, today), kind="caption", tone="danger" if urgent else "muted",
              bold=urgent).pack(side="right")
        label(body, order.school_name or "School name missing").pack(fill="x", pady=(px(4), 0))
        label(body, fmt.size_text(order), kind="caption", tone="muted").pack(fill="x", pady=(px(2), 0))
        pill_row = parts.frame(body)
        pill_row.pack(fill="x", pady=(SPACE, 0))
        widgets.Pill(pill_row, fmt.reason_short(order.reason_code), "needs_you").pack(side="left")
        order_id = order.order_id
        parts.bind_tree(card, "<Button-1>", lambda _e: self.select(order_id, focus_list=True))
        card.configure(cursor=widgets.hand_cursor(card))

    def _new_card(self, order, before: tk.Misc | None, animate: bool) -> dict:
        """Create a card for a newly queued order, sliding it open unless this is the first fill."""
        wrapper = parts.frame(self.list.inner)
        wrapper.keep_whole = True  # the list ends between cards, never through one
        options = {"before": before} if before is not None else {}
        wrapper.pack(fill="x", **options)
        card = widgets.Card(wrapper, padding=px(16), hover=True)
        card.pack(fill="x", pady=(0, CARD_GAP))
        self._fill_card(card, order)
        entry = {"wrapper": wrapper, "card": card, "sig": self._signature(order)}
        if animate:
            wrapper.update_idletasks()
            parts.animate_height(wrapper, 1, card.winfo_reqheight() + CARD_GAP,
                                 done=lambda: wrapper.pack_propagate(True))
        return entry

    def _drop_card(self, order_id: str) -> None:
        """Remove a card that left the queue, closing it up smoothly."""
        entry = self.cards.pop(order_id)
        wrapper = entry["wrapper"]
        parts.animate_height(wrapper, max(1, wrapper.winfo_height()), 1, done=wrapper.destroy, ms=160)

    # ---------------------------------------------------------------- refresh

    def refresh(self) -> None:
        """Bring the queue in line with the store: new cards slide in, finished ones close up, order by due date."""
        orders = self.window.desk.store.orders(NEEDS_YOU)
        by_id = {o.order_id: o for o in orders}
        ids = [o.order_id for o in orders]
        for order_id in [i for i in self.cards if i not in by_id]:
            self._drop_card(order_id)
        for position, order in enumerate(orders):
            entry = self.cards.get(order.order_id)
            if entry is None:
                following = next((self.cards[i]["wrapper"] for i in ids[position + 1:] if i in self.cards), None)
                self.cards[order.order_id] = self._new_card(order, following, animate=self._built)
            elif entry["sig"] != self._signature(order):
                self._fill_card(entry["card"], order)
                entry["sig"] = self._signature(order)
        kept = [i for i in self.order_ids if i in by_id]
        if kept != [i for i in ids if i in kept]:  # an edit moved a card: lay the list out again in due order
            for order_id in ids:
                self.cards[order_id]["wrapper"].pack_forget()
            for order_id in ids:
                self.cards[order_id]["wrapper"].pack(fill="x")
        self.order_ids = ids
        self._built = True
        self.count_label.configure(text=f"{len(ids)} {'order' if len(ids) == 1 else 'orders'} · soonest due first"
                                   if ids else "")
        self._show_empty(not ids)
        if ids and not self._picked and self.selected != ids[0]:  # an order due sooner arrived on top
            self.select(ids[0])
            self.list.to_top()  # the new top card is still sliding open, so show the top rather than measure it
        elif self.selected not in by_id:
            self.selected = None
            if ids:
                self.select(ids[min(self._prefer_index, len(ids) - 1)])
            else:
                self._clear_panel()
        else:
            self._render_panel(by_id[self.selected])

    def reset(self) -> None:
        """Forget every card and the selection, for a new day (refresh() then builds the new day's queue)."""
        for entry in self.cards.values():
            entry["wrapper"].destroy()
        self.cards, self.order_ids = {}, []
        self.selected, self._prefer_index, self._built, self._picked = None, 0, False, False
        self._clear_panel()

    # ---------------------------------------------------------------- selection and the panel

    def select(self, order_id: str, focus_list: bool = False) -> None:
        """Select a card and show its decision panel."""
        if self.selected in self.cards and self.selected != order_id:
            self.cards[self.selected]["card"].set_selected(False)
        if focus_list:  # a click or an arrow key: the coordinator's own pick, kept as orders arrive
            self._picked = True
        if order_id != self.selected:
            self._pinned = True  # each order starts pinned; _fit_panel unpins it if its choices leave too little room
        self.selected = order_id
        entry = self.cards.get(order_id)
        if entry is None:
            return
        entry["card"].set_selected(True)
        self._prefer_index = self.order_ids.index(order_id) if order_id in self.order_ids else 0
        self.list.scroll_into_view(entry["wrapper"])
        order = self.window.desk.store.get_order(order_id)
        if order is not None:
            self._render_panel(order)
        if focus_list:
            self.focus_list()

    def focus_list(self) -> None:
        """Give the keyboard to the queue list (never to a card's button: Ruling 26)."""
        self.list.canvas.focus_set()

    def move(self, step: int) -> None:
        """Select the card above (step -1) or below (step +1)."""
        if not self.order_ids:
            return
        index = self.order_ids.index(self.selected) if self.selected in self.order_ids else -1
        self.select(self.order_ids[max(0, min(len(self.order_ids) - 1, index + step))], focus_list=True)

    def _fit_list(self) -> None:
        """Make the card list end between two cards (a hairline marks more below), not through one."""
        space = self.body.winfo_height()
        height = parts.clean_cut(self.list.inner, space, minimum=px(120)) if space > 1 else 1
        if int(self.list.cget("height")) != max(1, height):
            self.list.configure(height=max(1, height))

    def _fit_panel(self) -> None:
        """Put the choices right under the facts; when the facts don't fit, cut them between lines, never through one.

        On a short window the pinned choices would leave the facts almost no room (the reason and school cut away),
        so the choices move under the facts and the whole panel scrolls instead.
        """
        body = self.panel_card.body.winfo_height()
        if body > 1 and self._choices is not None and self._choices.winfo_exists():
            if self._pinned:
                pinned = body - self._choices.winfo_reqheight() - PANEL_GAP >= FACTS_MIN
            else:  # pinned again only once the window grows; measuring the moved choices could flip it back and forth
                pinned = body > self._unpinned_at + px(40)
            if pinned != self._pinned:
                self._unpinned_at = body
                self._pinned = pinned
                self._panel_sig = None
                if self.selected is not None:
                    self.after_idle(self._redraw_selected)
        space = body - self.footer.winfo_reqheight() - PANEL_GAP
        needed = self.panel.inner.winfo_reqheight()
        # minimum=1: with very little room (large text, tall tiles) still end between lines, never through one
        height = needed if needed <= space else parts.clean_cut(self.panel.inner, space, minimum=1)
        if int(self.panel.canvas.cget("height")) != max(1, height):
            self.panel.canvas.configure(height=max(1, height))

    def _redraw_selected(self) -> None:
        """Draw the selected order's panel again (after the choices moved between pinned and scrolling)."""
        order = self.window.desk.store.get_order(self.selected) if self.selected else None
        if order is not None:
            self._render_panel(order)

    def _clear_panel(self) -> None:
        """Empty the decision panel."""
        for holder in (self.panel.inner, self.footer):
            for child in holder.winfo_children():
                child.destroy()
        self.footer.configure(height=1)  # an emptied frame keeps its old size in tk; shrink it (unpinned, it stays empty)
        self.options, self.buttons, self.message, self.flow, self._panel_sig = [], [], None, None, None
        self._choices = None

    def _render_panel(self, order) -> None:
        """Draw the decision panel for an order, unless it already shows exactly this."""
        options = self.window.desk.engine.options_for(order.order_id)
        sig = repr((order.to_dict(), options, self.window.desk.clock.today, self._pinned))
        if sig == self._panel_sig:
            return
        self._clear_panel()
        content = parts.frame(self.panel.inner)
        content.pack(fill="both", expand=True)
        if self._pinned:
            choices = self.footer
        else:
            facts = parts.frame(content)
            facts.pack(fill="x")
            choices = parts.frame(content)
            choices.pack(fill="x", pady=(PANEL_GAP, 0))
            content = facts
        self._choices = choices
        drawn = decision.render(content, choices, self.window.desk, order, options,
                                self.window.desk.clock.today, self.run_option)
        self.options, self.buttons = options, drawn["buttons"]
        self.message, self.flow = drawn["message"], drawn["flow"]
        self._panel_sig = sig
        self.panel.to_top()

    # ---------------------------------------------------------------- keyboard

    def on_enter(self) -> None:
        """Enter runs the recommended option (unless held over from the last action)."""
        index = fmt.primary_index(self.options)
        if self.gate.allow() and index is not None:
            self.run_option(index)

    def on_digit(self, number: int) -> None:
        """1–9 run that option (unless held over from the last action)."""
        if self.gate.allow() and 1 <= number <= min(9, len(self.options)):
            self.run_option(number - 1)

    # ---------------------------------------------------------------- actions

    def run_option(self, index: int) -> None:
        """Run one option for the selected order: open the edit dialog, ask about the cap, or act."""
        if self.selected is None or index >= len(self.options):
            return
        order_id, option = self.selected, self.options[index]
        desk = self.window.desk
        if option["action"] == "edit_field":
            order = desk.store.get_order(order_id)
            dialogs.EditField(self.window.root, fmt.po_label(order_id), order, fmt.default_edit_field(order.reason_code),
                              on_save=lambda field, raw: self._edit(order_id, field, raw),
                              on_close=self.focus_list)
        elif option.get("above_cap"):
            order = desk.store.get_order(order_id)
            carrier_id = option["args"].get("carrier_id")
            amount = fmt.over_cap_amount(order, desk.store.events(order_id), carrier_id)
            dialogs.ConfirmOverCap(self.window.root, fmt.over_cap_question(amount),
                                   fmt.over_cap_detail(order, carrier_id, desk.carrier_name(carrier_id), amount),
                                   on_yes=lambda: self._act(order_id, option), on_close=self.focus_list)
        else:
            self._act(order_id, option)

    def _act(self, order_id: str, option: dict) -> None:
        """Run a simple option; a refusal shows its plain message under the buttons."""
        try:
            after = self.window.desk.act(order_id, option)
        except ValueError as error:
            self.show_problem(str(error.args[0]) if error.args else fmt.FALLBACK_PROBLEM)
            return
        except Exception:  # noqa: BLE001 - anything unplanned: one plain line here, the details in the log
            log.exception("Queue option %r failed on %s", option.get("label"), order_id)
            self.show_problem(fmt.FALLBACK_PROBLEM)
            return
        self._after_action(after)

    def _edit(self, order_id: str, field: str, raw: str) -> None:
        """Save an edited field (a ValueError goes back to the dialog), then finish like any other action."""
        after = self.window.desk.edit(order_id, field, raw)
        self.after_idle(lambda: self._after_action(after))

    def show_problem(self, text: str) -> None:
        """Show why an action didn't happen, in plain words, just above the buttons."""
        if self.message is not None and self.message.winfo_exists():
            parts.set_text(self.message, text)
            if not self.message.winfo_manager():
                self.message.pack(fill="x", pady=(px(12), 0), before=self.flow)

    def _after_action(self, after) -> None:
        """Confirm the decision with a toast, close the card if the order left the queue, and select the next one."""
        self.gate.hold()
        self._picked = True  # they are working down the list: keep the next card, don't jump back to the top
        text, kind = fmt.outcome_toast(after, self.window.desk.carrier_name(after.carrier_id))
        self.window.toast.show(text + self.window.desk.price_note, kind)
        self._panel_sig = None
        self.window.refresh()
        self.focus_list()
