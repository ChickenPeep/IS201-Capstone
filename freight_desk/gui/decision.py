"""The decision panel on "Needs you": one order, one decision, with everything needed to make it on one panel (§1.1)."""
from __future__ import annotations

import tkinter as tk
from datetime import date

from freight_desk.gui import format as fmt
from freight_desk.gui import parts, widgets
from freight_desk.gui.parts import SPACE, label

MAX_TILES = 3  # more priced options than this are compared as rows instead of side-by-side tiles


def _bullets(parent: tk.Misc, lines: list[str], kind: str = "body", tone: str = "text") -> None:
    """Add one line per item, each behind a muted bullet, wrapping to the panel's width."""
    for line in lines:
        row = parts.frame(parent)
        row.pack(fill="x", pady=(4, 0))
        label(row, "•", kind=kind, tone="muted").pack(side="left", anchor="n", padx=(0, SPACE))
        label(row, fmt.plain_message(line), kind=kind, tone=tone, wrap=True).pack(side="left", fill="x", expand=True)


def _caption(parent: tk.Misc, text: str, top: int = 24) -> None:
    """Add a small bold section caption above a block."""
    label(parent, text, kind="caption", tone="muted", bold=True).pack(fill="x", pady=(top, SPACE))


def _ship_line(desk, order) -> str:
    """Describe where the order goes and when that place receives freight."""
    parts_of_line = [f"Ships to {fmt.address_text(order.street, order.city, order.state, order.zip)}"]
    known = desk.ship_to(order)
    if known is not None:
        if known.receiving_hours:
            parts_of_line.append(f"receiving {fmt.hours_text(known.receiving_hours)}")
        parts_of_line.append("has a dock" if known.has_dock else "no dock, needs a liftgate")
        if known.closed_from and known.closed_to:
            parts_of_line.append(f"closed {fmt.short_date(known.closed_from)} to {fmt.short_date(known.closed_to)}")
    return fmt.DOT.join(parts_of_line)


def _suggestion(parent: tk.Misc, suggestion: dict) -> None:
    """Show the suggested fix and its evidence in a softly tinted box."""
    c = parts.colors()
    soft = widgets.pill_colors("fixed", c["surface"])[0]
    box = parts.frame(parent, ground=soft)
    box.pack(fill="x", pady=(16, 0))
    inner = parts.frame(box, ground=soft)
    inner.pack(fill="x", padx=16, pady=12)
    label(inner, "Suggested fix", kind="caption", tone="accent", bold=True).pack(fill="x")
    label(inner, fmt.suggestion_text(suggestion), bold=True, wrap=True).pack(fill="x", pady=(4, 0))
    _bullets(inner, list(suggestion.get("evidence", [])), kind="caption", tone="muted")


def _tile(parent: tk.Misc, card: dict, recommended: bool) -> widgets.Card:
    """Build one side-by-side price tile."""
    tile = widgets.Card(parent, padding=16)
    tile.set_selected(recommended)
    body = tile.body
    top = parts.frame(body)
    top.pack(fill="x")
    label(top, card["label"], kind="caption", tone="muted", bold=True).pack(side="left")
    if recommended:
        label(top, "Recommended", kind="caption", tone="accent", bold=True).pack(side="right")
    label(body, card["price"], kind="title").pack(fill="x", pady=(4, 0))
    if card["detail"]:
        label(body, card["detail"], kind="caption", tone="muted", wrap=True).pack(fill="x", pady=(4, 0))
    for flag in card["flags"]:
        label(body, flag, kind="caption", tone="danger", wrap=True).pack(fill="x", pady=(4, 0))
    return tile


def _tiles(parent: tk.Misc, cards: list[dict], recommended: int | None) -> None:
    """Lay out up to three price tiles side by side, equal widths."""
    row = parts.frame(parent)
    row.pack(fill="x")
    for index, card in enumerate(cards):
        row.columnconfigure(index, weight=1, uniform="tile")
        tile = _tile(row, card, index == recommended)
        tile.grid(row=0, column=index, sticky="nsew", padx=(0 if index == 0 else SPACE, 0))


def _rows(parent: tk.Misc, cards: list[dict], recommended: int | None, row_buttons: dict) -> None:
    """Compare many priced options as rows (name, details and warnings, price) with each one's Book button on its row."""
    # Rows follow the buttons' numbering, so the recommended carrier (button 1) is on top.
    position = {card_index: number for number, card_index in enumerate(row_buttons)}
    ordered = sorted(range(len(cards)), key=lambda i: position.get(i, len(cards) + i))
    for drawn, index in enumerate(ordered):
        card = cards[index]
        if drawn:
            parts.rule(parent).pack(fill="x")
        row = parts.frame(parent)
        row.pack(fill="x", pady=SPACE)
        make_button = row_buttons.get(index)
        if make_button is not None:
            make_button(row).pack(side="right", anchor="center")
        right = parts.frame(row)
        right.pack(side="right", anchor="center", padx=(16, 8))
        label(right, card["price"], bold=True).pack(anchor="e")
        if index == recommended:
            label(right, "Recommended", kind="caption", tone="accent", bold=True).pack(anchor="e")
        left = parts.frame(row)
        left.pack(side="left", fill="x", expand=True)
        label(left, card["label"], bold=True).pack(fill="x")
        line = parts.frame(left)
        line.pack(fill="x")
        if card["detail"]:
            label(line, card["detail"], kind="caption", tone="muted").pack(side="left")
        if card["flags"]:
            joiner = fmt.DOT if card["detail"] else ""
            label(line, joiner + fmt.DOT.join(card["flags"]), kind="caption", tone="danger").pack(side="left")


def _carrier_option(options: list[dict], order_option: dict) -> int | None:
    """Return the position of the choice that books this priced option's carrier, or None."""
    carrier_id = order_option.get("carrier_id")
    if not carrier_id:
        return None
    return next((i for i, o in enumerate(options)
                 if o["action"] == "choose_carrier" and o.get("args", {}).get("carrier_id") == carrier_id), None)


def render(parent: tk.Misc, footer: tk.Misc, desk, order, options: list[dict], today: date, on_option) -> dict:
    """Draw the decision panel for one queued order; return {"buttons", "message", "flow"}.

    The facts, evidence and prices go in parent (which scrolls); the choice buttons go in footer, which stays
    in view at the bottom of the panel. A carrier's Book button sits on its own row when many carriers are
    compared. on_option(index) runs when a button is pressed; buttons are in the same order as options, so
    number shortcuts and buttons always agree.
    """
    head = parts.frame(parent)
    head.pack(fill="x")
    widgets.Pill(head, fmt.reason_short(order.reason_code), "needs_you").pack(side="left")
    urgent = fmt.due_urgent(order.due_date, today)
    label(head, fmt.due_text(order.due_date, today), kind="caption", tone="danger" if urgent else "muted",
          bold=urgent).pack(side="right")
    label(parent, f"{fmt.po_label(order.order_id)} · {order.school_name or 'School name missing'}", kind="title",
          wrap=True).pack(fill="x", pady=(12, 0))
    label(parent, fmt.size_text(order), tone="muted").pack(fill="x", pady=(4, 0))

    parts.rule(parent).pack(fill="x", pady=16)
    label(parent, order.reason_text, kind="section", wrap=True).pack(fill="x")
    _bullets(parent, list(order.evidence))
    label(parent, _ship_line(desk, order), kind="caption", tone="muted", wrap=True).pack(fill="x", pady=(12, 0))
    if order.suggestion:
        _suggestion(parent, order.suggestion)

    specs = fmt.button_specs(options)
    buttons: list[widgets.Button | None] = [None] * len(specs)

    def make(index: int, text: str | None = None):
        """Return a function building option index's button inside a given parent."""
        spec = specs[index]

        def build(holder: tk.Misc) -> widgets.Button:
            buttons[index] = widgets.Button(holder, text or spec["option"]["label"], kind=spec["kind"],
                                            shortcut=spec["shortcut"], command=lambda: on_option(index))
            return buttons[index]
        return build

    if order.options:
        cards = fmt.price_cards(order, desk.declined_carriers(order.order_id))
        recommended = fmt.recommended_card(order, options)
        if len(cards) <= MAX_TILES:
            _caption(parent, "Prices, side by side")
            _tiles(parent, cards, recommended)
        else:
            _caption(parent, "Your decision: pick a carrier")
            choices = {i: _carrier_option(options, o) for i, o in enumerate(order.options)}
            linked = sorted((choice, i) for i, choice in choices.items() if choice is not None)
            row_buttons = {card_index: make(choice, "Book") for choice, card_index in linked}
            _rows(parent, cards, recommended, row_buttons)

    parts.rule(footer).pack(fill="x")
    message = label(footer, "", tone="danger", wrap=True)  # packed above the button row only when there is a problem
    flow = parts.Flow(footer, gap=SPACE // 2)
    flow.pack(fill="x", pady=(12, 0))
    for group in ("decide", "more"):
        members = [i for i, spec in enumerate(specs) if spec["group"] == group and buttons[i] is None]
        if group == "more" and members and flow.items:
            flow.add(parts.frame(flow, width=SPACE * 2, height=1))  # a little air between the decision and the rest
        for index in members:
            flow.add(make(index)(flow))
    return {"buttons": buttons, "message": message, "flow": flow}
