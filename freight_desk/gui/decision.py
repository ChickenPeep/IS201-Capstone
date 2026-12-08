"""The decision panel on "Needs you": one order, one decision, with everything needed to make it on one panel (§1.1)."""
from __future__ import annotations

import tkinter as tk
from datetime import date

from freight_desk.gui import format as fmt
from freight_desk.gui import parts, theme, widgets, wording
from freight_desk.gui.parts import SPACE, label
from freight_desk.gui.scale import px

TILE_PADDING = px(16)
MAX_TILES = 3  # more priced options than this are compared as rows instead of side-by-side tiles

# What a price tile's own button says, by the action it runs.
_TILE_BUTTON = {"confirm": "Book as ordered", "accept_suggestion": "Use this address", "choose_carrier": "Book"}
# Which action books a priced option that isn't a carrier choice, by the option's label.
_LABEL_ACTION = {"As ordered": "confirm", "Suggested address": "accept_suggestion"}


def _bullets(parent: tk.Misc, lines: list[str], kind: str = "body", tone: str = "text") -> None:
    """Add one line per item, each behind a muted bullet, wrapping to the panel's width."""
    for line in lines:
        row = parts.frame(parent)
        row.pack(fill="x", pady=(px(4), 0))
        label(row, "•", kind=kind, tone="muted").pack(side="left", anchor="n", padx=(0, SPACE))
        label(row, line, kind=kind, tone=tone, wrap=True).pack(side="left", fill="x", expand=True)


def _caption(parent: tk.Misc, text: str, top: int = px(24)) -> None:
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


def _suggestion(parent: tk.Misc, order, names: dict) -> None:
    """Show the suggested fix and its evidence in a softly tinted box."""
    c = parts.colors()
    soft = widgets.pill_colors("fixed", c["surface"])[0]
    box = parts.frame(parent, ground=soft)
    box.keep_whole = True  # a panel too short for it cuts above the tinted box, never inside it
    box.pack(fill="x", pady=(px(16), 0))
    inner = parts.frame(box, ground=soft)
    inner.pack(fill="x", padx=px(16), pady=px(12))
    label(inner, "Suggested fix", kind="caption", tone="accent", bold=True).pack(fill="x")
    label(inner, wording.readable(fmt.suggestion_text(order.suggestion), names), bold=True, wrap=True).pack(
        fill="x", pady=(px(4), 0))
    _bullets(inner, wording.suggestion_evidence(order, names), kind="caption", tone="muted")


def _compare(parent: tk.Misc, rows: list[tuple[str, str, str]]) -> None:
    """Compare a duplicate PO with its first copy, one differing field per row."""
    _caption(parent, "How this copy differs from the first", top=px(16))
    table = parts.frame(parent)
    table.pack(fill="x")
    table.columnconfigure((1, 2), minsize=px(120))
    for column, words in ((1, "First copy"), (2, "This copy")):
        label(table, words, kind="caption", tone="muted").grid(row=0, column=column, sticky="w", padx=(0, px(32)))
    for number, (name, first, this) in enumerate(rows, start=1):
        label(table, name, tone="muted").grid(row=number, column=0, sticky="w", padx=(0, px(32)), pady=(px(4), 0))
        label(table, first).grid(row=number, column=1, sticky="w", padx=(0, px(32)), pady=(px(4), 0))
        label(table, this, bold=True).grid(row=number, column=2, sticky="w", padx=(0, px(32)), pady=(px(4), 0))


def detail_pieces(detail: str) -> list[str]:
    """Split a tile's detail into the parts it may wrap between, each separator kept with the part after it."""
    first, *rest = detail.split(fmt.DOT)
    return [first] + [f"{fmt.DOT.lstrip()}{piece}" for piece in rest]


def _tile(parent: tk.Misc, card: dict, note: str | None, make_button) -> widgets.Card:
    """Build one side-by-side price tile, with the button that books it at the bottom."""
    c = parts.colors()
    # A soft block, not a card inside the panel card; the recommended choice is tinted in the accent color.
    recommended = note is not None
    fill = theme.tint(c["accent"], 0.92, toward=c["surface"]) if recommended else c["bg"]
    tile = widgets.Card(parent, padding=TILE_PADDING, fill=fill, border=False,
                        outline=c["focus_border"] if recommended else None)
    body = tile.body
    tile.unwrapped = []  # what can't wrap (the button, the price): the tile is never made narrower than these
    if make_button is not None:
        button = make_button(body)
        button.pack(side="bottom", anchor="w", pady=(px(12), 0))
        tile.unwrapped.append(button)
    if note:  # the reason sits above the button, so every tile's name and price stay on the same lines
        label(body, note, kind="caption", tone="accent", bold=True, wrap=True).pack(side="bottom", fill="x",
                                                                                   pady=(px(8), 0))
    name = label(body, card["label"], kind="caption", tone="muted", bold=True, wrap=True)
    name.configure(text=card["label"])  # a long carrier name (large text) wraps at any space, never inside a word
    name.pack(fill="x")
    price = label(body, card["price"], kind="title")
    price.pack(fill="x", pady=(px(4), 0))
    tile.unwrapped.append(price)
    if card["detail"]:  # wraps between its parts ("arrives Aug 3"), never inside one
        detail = parts.Flow(body, gap=SPACE // 2)
        detail.pack(fill="x", pady=(px(4), 0))
        for words in detail_pieces(card["detail"]):
            detail.add(label(detail, words, kind="caption", tone="muted"))
    for flag in card["flags"]:
        label(body, flag, kind="caption", tone="danger", wrap=True).pack(fill="x", pady=(px(4), 0))
    return tile


def tile_fits(width: int, count: int, needed: int) -> bool:
    """Return True when count tiles side by side, SPACE apart, each get at least needed pixels of width."""
    return width <= 1 or (width - SPACE * (count - 1)) // max(1, count) >= needed


def _tiles(parent: tk.Misc, cards: list[dict], recommended: int | None, note: str | None, buttons: dict) -> tk.Frame:
    """Lay out up to three price tiles side by side, equal widths and heights; stacked when they would be too narrow.

    A tile is too narrow when its button (or price) would be squeezed: the button keeps its full label.
    """
    row = parts.frame(parent)
    row.pack(fill="x")
    tiles = [_tile(row, card, note if index == recommended else None, buttons.get(index))
             for index, card in enumerate(cards)]
    row.stacked = None

    def needed() -> int:
        """Return the narrowest a tile may be: its widest button or price, plus the tile's padding and border."""
        widest = max((part.winfo_reqwidth() for tile in tiles for part in tile.unwrapped), default=0)
        return widest + 2 * (TILE_PADDING + px(2))  # padding and border on each side

    def lay_out(_event=None) -> None:
        """Grid the tiles in one row, or one under another when the row is too narrow for them."""
        stacked = not tile_fits(row.winfo_width(), len(tiles), needed())
        if stacked == row.stacked:
            return
        row.stacked = stacked
        for column in range(2 * len(tiles)):
            row.columnconfigure(column, weight=0, minsize=0, uniform="")
        for index, tile in enumerate(tiles):
            if stacked:
                row.columnconfigure(0, weight=1)
                tile.grid(row=index, column=0, sticky="nsew", pady=(SPACE if index else 0, 0))
            else:
                if index:  # a fixed gap column, so every tile column gets the same width
                    row.columnconfigure(2 * index - 1, minsize=SPACE)
                row.columnconfigure(2 * index, weight=1, uniform="tile")
                tile.grid(row=0, column=2 * index, sticky="nsew", pady=0)

    lay_out()
    row.bind("<Configure>", lay_out, add="+")
    return row


def _rows(parent: tk.Misc, cards: list[dict], recommended: int | None, note: str | None, buttons: dict) -> None:
    """Compare many priced options as rows (name, note, details, warnings | price, Book), recommended on top."""
    position = {card_index: number for number, card_index in enumerate(buttons)}  # rows follow button numbers
    ordered = sorted(range(len(cards)), key=lambda i: position.get(i, len(cards) + i))
    for drawn, index in enumerate(ordered):
        card = cards[index]
        if drawn:
            parts.rule(parent).pack(fill="x")
        row = parts.frame(parent)
        row.pack(fill="x", pady=SPACE)
        make_button = buttons.get(index)
        if make_button is not None:
            make_button(row).pack(side="right", anchor="center")
        label(row, card["price"], bold=True).pack(side="right", anchor="center", padx=(px(16), SPACE))
        left = parts.frame(row)
        left.pack(side="left", fill="x", expand=True)
        label(left, card["label"], bold=True).pack(fill="x")
        if index == recommended and note:
            label(left, note, kind="caption", tone="accent", bold=True, wrap=True).pack(fill="x")
        if card["detail"]:
            label(left, card["detail"], kind="caption", tone="muted", wrap=True).pack(fill="x")
        if card["flags"]:
            label(left, fmt.DOT.join(card["flags"]), kind="caption", tone="danger", wrap=True).pack(fill="x")


def _option_for(options: list[dict], order_option: dict) -> int | None:
    """Return the position of the choice that books this priced option, or None."""
    action = _LABEL_ACTION.get(order_option.get("label", ""))
    if action:
        return next((i for i, o in enumerate(options) if o["action"] == action), None)
    carrier_id = order_option.get("carrier_id")
    if not carrier_id:
        return None
    return next((i for i, o in enumerate(options)
                 if o["action"] == "choose_carrier" and o.get("args", {}).get("carrier_id") == carrier_id), None)


def _header(parent: tk.Misc, desk, order, today: date, names: dict, compared: bool) -> None:
    """Draw who and what the order is, the headline, its evidence and where it ships."""
    head = parts.frame(parent)
    head.pack(fill="x")
    widgets.Pill(head, fmt.reason_short(order.reason_code), "needs_you").pack(side="left")
    urgent = fmt.due_urgent(order.due_date, today)
    label(head, fmt.due_text(order.due_date, today), kind="caption", tone="danger" if urgent else "muted",
          bold=urgent).pack(side="right")
    label(parent, order.school_name or "School name missing", kind="title", wrap=True).pack(fill="x", pady=(px(12), 0))
    label(parent, f"{fmt.po_label(order.order_id)}{fmt.DOT}{fmt.size_text(order)}", tone="muted",
          wrap=True).pack(fill="x", pady=(px(4), 0))
    parts.rule(parent).pack(fill="x", pady=px(16))
    label(parent, wording.readable(order.reason_text, names), kind="section", wrap=True).pack(fill="x")
    evidence = [] if compared else wording.evidence_lines(order, names)  # a duplicate's table says what differs
    _bullets(parent, evidence)
    address = fmt.address_text(order.street, order.city, order.state, order.zip)
    if desk.ship_to(order) is not None or not any(address in line for line in evidence):  # never said twice
        label(parent, _ship_line(desk, order), kind="caption", tone="muted", wrap=True).pack(fill="x", pady=(px(12), 0))


def render(parent: tk.Misc, footer: tk.Misc, desk, order, options: list[dict], today: date, on_option) -> dict:
    """Draw the decision panel for one queued order; return {"buttons", "message", "flow"}.

    The facts and evidence go in parent (which scrolls). The choices go in footer, which stays in view at the
    bottom of the panel: up to three priced options as tiles, each with its own button, then the other choices.
    Many carriers are compared as rows in parent instead, each with its Book button. on_option(index) runs when
    a button is pressed; buttons follow the order of options, so number shortcuts and buttons always agree.
    """
    names = wording.customer_names(desk.ref)
    rows = []
    if order.reason_code == "DUPLICATE_PO":
        rows = wording.duplicate_rows(order, desk.store.get_order(order.order_id.partition("#")[0]))
    _header(parent, desk, order, today, names, compared=bool(rows))
    if rows:
        _compare(parent, rows)
    if order.suggestion:
        _suggestion(parent, order, names)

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

    tiles = False
    if order.options:
        declined = desk.declined_carriers(order.order_id)
        cards = fmt.price_cards(order, declined)
        recommended = fmt.recommended_card(order, options)
        note = wording.recommended_note(options, declined)
        linked = sorted((choice, card) for card, choice in
                        ((i, _option_for(options, o)) for i, o in enumerate(order.options)) if choice is not None)
        card_buttons = {card: make(choice, _TILE_BUTTON.get(options[choice]["action"])) for choice, card in linked}
        if len(cards) <= MAX_TILES:
            tiles = True  # the tiles, each with its button, need no caption of their own
            _tiles(footer, cards, recommended, note, card_buttons)
        else:
            _caption(parent, "Your decision: pick a carrier")
            _rows(parent, cards, recommended, note, card_buttons)

    message = label(footer, "", tone="danger", wrap=True)  # packed above the button row only when there is a problem
    flow = parts.Flow(footer, gap=SPACE // 2)
    flow.pack(fill="x", pady=(px(12) if tiles else 0, 0))
    rest = [i for i in range(len(specs)) if buttons[i] is None]
    rest.sort(key=lambda i: (specs[i]["group"] != "decide", i))  # the decision first, then edit, hold and cancel
    for index in rest:
        flow.add(make(index)(flow))
    return {"buttons": buttons, "message": message, "flow": flow}
