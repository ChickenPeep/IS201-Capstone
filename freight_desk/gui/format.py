"""Plain-English text for the window: PO labels, sizes, dates, status lines, option buttons and toasts.

Nothing here touches tkinter, so every rule about what the coordinator reads can be tested on its own.
"""
from __future__ import annotations

import re
from datetime import date, datetime

from freight_desk.models import BOOKED, CANCELLED, DROPPED, HELD, NEEDS_YOU, NEW, READY, Order
from freight_desk.report import short_label
from freight_desk.rules.address import ADDRESS_FIELDS

DOT = " · "

# The one line shown for a failure nobody planned for; its details go to the log, never to the screen.
FALLBACK_PROBLEM = "That didn't work. Try again."

# Status → (words on the pill, pill kind). A raw status name is never shown.
STATUS_PILLS = {
    BOOKED: ("Booked", "booked"),
    NEEDS_YOU: ("Needs you", "needs_you"),
    HELD: ("On hold", "held"),
    CANCELLED: ("Cancelled", "cancelled"),
    DROPPED: ("Dropped copy", "dropped"),
    NEW: ("Checking", "fixed"),
    READY: ("Ready to book", "fixed"),
}

# The All-orders filter chips, in order: (label, status or None for every order).
STATUS_FILTERS = (
    ("All", None), ("Needs you", NEEDS_YOU), ("Booked", BOOKED), ("On hold", HELD),
    ("Cancelled", CANCELLED), ("Dropped", DROPPED),
)

# Fields the Edit dialog offers, in the order a coordinator thinks of them, with plain names.
EDIT_FIELDS = (
    ("weight_lb", "Weight (lb)"),
    ("pallets", "Pallets"),
    ("ship_date", "Ship date"),
    ("due_date", "Due date"),
    ("street", "Street"),
    ("city", "City"),
    ("state", "State"),
    ("zip", "ZIP code"),
    ("sku", "Product code"),
    ("customer_id", "Customer number"),
    ("school_name", "School name"),
    ("order_value_usd", "Order value ($)"),
)
FIELD_NAMES = dict(EDIT_FIELDS) | {"address": "Address"}

# Which field the Edit dialog opens on for each reason (weight when nothing better fits).
_DEFAULT_FIELD = {
    "WEIGHT_MISSING": "weight_lb", "WEIGHT_DECIMAL": "weight_lb", "WEIGHT_UNITS": "weight_lb",
    "WEIGHT_PALLET_MISMATCH": "weight_lb", "PALLETS_MISSING": "pallets", "TOO_BIG_FOR_LTL": "pallets",
    "SHIP_DATE_MISSING": "ship_date", "SHIP_DATE_PAST": "ship_date", "DUE_DATE_MISSING": "due_date",
    "DATES_BACKWARDS": "due_date", "SCHOOL_CLOSED": "due_date", "DEADLINE_UNREACHABLE": "due_date",
    "ADDR_ZIP_WRONG": "zip", "ADDR_CITY_MISSPELLED": "city", "ADDR_STREET_MISSPELLED": "street",
    "ADDR_MISSING_FIELD": "street", "ADDR_NEW_DESTINATION": "street", "CUSTOMER_UNKNOWN": "customer_id",
    "SKU_UNKNOWN": "sku", "UNPRICEABLE": "zip",
}

# Actions that sit in the quieter "other actions" row unless the engine recommends them.
MORE_ACTIONS = {"edit_field", "hold", "cancel"}

# Timeline event kind → (glyph, tone). Tones are palette roles: ok, danger, accent or muted.
EVENT_GLYPHS = {
    "ARRIVED": ("↓", "muted"),
    "CLEANED": ("✎", "muted"),
    "FIX": ("✓", "accent"),
    "PRICED": ("$", "muted"),
    "OFFERED": ("→", "muted"),
    "DECLINED": ("✕", "danger"),
    "DECISION": ("●", "accent"),
    "UNBOOKED": ("↺", "muted"),
    "BOOKED": ("✓", "ok"),
    "NEEDS_YOU": ("!", "danger"),
    "HELD": ("‖", "muted"),
    "CANCELLED": ("✕", "muted"),
    "DROPPED": ("=", "muted"),
}


# ---------------------------------------------------------------- small words


def _count(n: int, one: str, many: str) -> str:
    """Write a count with the right noun, e.g. 1 → '1 pallet', 3 → '3 pallets'."""
    return f"{n:,} {one if n == 1 else many}"


def money(amount: float) -> str:
    """Write dollars and cents, e.g. 1180 → '$1,180.00'."""
    return f"${amount:,.2f}"


def whole_money(amount: float) -> str:
    """Write whole dollars, e.g. 40598.4 → '$40,598'."""
    rounded = round(amount)
    return f"-${-rounded:,}" if rounded < 0 else f"${rounded:,}"


def po_label(order_id: str) -> str:
    """Show an order's PO for a person: '10517' → 'PO 10517', '10517#2' → 'PO 10517 (copy 2)'."""
    po, _, copy = order_id.partition("#")
    if copy.isascii() and copy.isdigit():
        return f"PO {po} (copy {copy})"
    return f"PO {po}"


def size_text(order: Order) -> str:
    """Describe an order's size plainly, e.g. '4 pallets · 2,800 lb · $3,900', saying so when a part is missing."""
    parts = [_count(order.pallets, "pallet", "pallets") if order.pallets is not None else "no pallet count",
             f"{order.weight_lb:,.0f} lb" if order.weight_lb is not None else "no weight"]
    if order.order_value_usd is not None:
        parts.append(whole_money(order.order_value_usd))
    return DOT.join(parts)


def _word(word: str) -> str:
    """Capitalize a word of an address, leaving numbers like 3RD as '3rd'."""
    return word.capitalize() if word.isalpha() else word.lower()


def address_text(street: str, city: str, state: str, zip_code: str) -> str:
    """Write an address in normal capitals, e.g. '740 N 3rd St, Marinette, WI 54143'."""
    street_words = " ".join(_word(w) for w in (street or "").split())
    city_words = " ".join(_word(w) for w in (city or "").split())
    return f"{street_words}, {city_words}, {(state or '').upper()} {zip_code or ''}".strip()


def _twelve_hour(text: str) -> str:
    """Turn '14:30' into '2:30 PM' (raises ValueError for anything else)."""
    moment = datetime.strptime(text.strip(), "%H:%M")
    return clock_text(moment)


def hours_text(raw: str) -> str:
    """Write receiving hours like '7:30-14:30' as '7:30 AM–2:30 PM', or return them unchanged if unreadable."""
    start, sep, end = (raw or "").partition("-")
    if not sep:
        return raw
    try:
        return f"{_twelve_hour(start)}–{_twelve_hour(end)}"
    except ValueError:
        return raw


# ---------------------------------------------------------------- dates and the clock


def short_date(day: date) -> str:
    """Write a date as 'Jul 31'."""
    return f"{day:%b} {day.day}"


def clock_text(moment: datetime) -> str:
    """Write a time as '7:05 AM'."""
    hour = moment.hour % 12 or 12
    return f"{hour}:{moment:%M} {'AM' if moment.hour < 12 else 'PM'}"


def day_title(moment: datetime) -> str:
    """Write the simulated day and time for the top bar, e.g. 'Tue, Jul 28 · 10:45 AM'."""
    return f"{moment:%a}, {short_date(moment.date())}{DOT}{clock_text(moment)}"


def day_name_text(name: str) -> str:
    """Turn a sample day's folder name into words, e.g. 'summer_rush_day' → 'Summer rush day'."""
    words = name.replace("_", " ").replace("-", " ").strip()
    return words[:1].upper() + words[1:]


def due_text(due: date | None, today: date) -> str:
    """Say when an order is due relative to today, e.g. 'Due Jul 31 · in 3 days' or 'Due tomorrow'."""
    if due is None:
        return "No due date"
    days = (due - today).days
    if days == 0:
        return "Due today"
    if days == 1:
        return "Due tomorrow"
    if days < 0:
        return f"Due {short_date(due)}{DOT}{_count(-days, 'day', 'days')} ago"
    return f"Due {short_date(due)}{DOT}in {_count(days, 'day', 'days')}"


def due_short(due: date | None, today: date) -> str:
    """Say when an order is due in a few words for a queue card, e.g. 'Aug 6 · 9 days' or '3 days late'."""
    if due is None:
        return "No due date"
    days = (due - today).days
    if days == 0:
        return "Today"
    if days == 1:
        return "Tomorrow"
    if days < 0:
        return f"{_count(-days, 'day', 'days')} late"
    return f"{short_date(due)}{DOT}{_count(days, 'day', 'days')}"


def due_urgent(due: date | None, today: date) -> bool:
    """Return True when an order is due within a day, already late, or has no due date."""
    return due is None or (due - today).days <= 1


# ---------------------------------------------------------------- status


def status_line(total: int, handled: int, need_you: int) -> str:
    """Write the top bar's one-line status, e.g. '214 orders · 205 handled on their own · 3 need you'."""
    if total == 0:
        return "No orders yet"
    return DOT.join([_count(total, "order", "orders"), f"{handled:,} handled on their own",
                     f"{need_you:,} {'needs' if need_you == 1 else 'need'} you"])


def status_pill(status: str, edited: bool = False) -> tuple[str, str]:
    """Return the words and pill kind for an order status; a booked order a person edited reads "Fixed"."""
    return ("Fixed", "fixed") if edited and status == BOOKED else STATUS_PILLS.get(status, ("In progress", "fixed"))


def reason_short(code: str | None) -> str:
    """Return the few-word name of a "Needs you" reason for a pill, never the code itself."""
    return short_label(code or "")


def empty_state(total: int, handled: int) -> tuple[str, str]:
    """Return the calm title and line for an empty "Needs you" queue."""
    if total == 0:
        return "Nothing needs you right now", "No orders yet today. Start the demo feed or import a file."
    return "Nothing needs you right now", f"{handled:,} of {total:,} orders were handled on their own today."


# ---------------------------------------------------------------- options


def button_specs(options: list[dict]) -> list[dict]:
    """Turn engine options into buttons: kind (primary/secondary/danger), shortcut '1'–'9' and row (decide/more)."""
    specs = []
    for index, option in enumerate(options):
        primary = bool(option.get("primary"))
        if primary:
            kind = "primary"
        elif option["action"] == "cancel":
            kind = "danger"
        else:
            kind = "secondary"
        group = "decide" if primary or option["action"] not in MORE_ACTIONS else "more"
        specs.append({"option": option, "kind": kind, "group": group,
                      "shortcut": str(index + 1) if index < 9 else None})
    return specs


def primary_index(options: list[dict]) -> int | None:
    """Return the position of the recommended option, or None when there isn't one."""
    return next((i for i, option in enumerate(options) if option.get("primary")), None)


def over_cap_amount(order: Order, events: list[dict], carrier_id: str) -> float | None:
    """Return how far a carrier's price is over the order's latest price cap, or None when it isn't (or the cap is unknown)."""
    caps = [e["data"]["cap"] for e in events if e["kind"] == "PRICED" and (e.get("data") or {}).get("cap") is not None]
    price = next((o.get("price") for o in order.options if o.get("carrier_id") == carrier_id), None)
    if not caps or price is None or price <= caps[-1]:
        return None
    return round(price - caps[-1], 2)


def over_cap_question(amount: float | None) -> str:
    """Write the one question asked before booking above the cap."""
    if amount is None:
        return "This is over the price cap. Book anyway?"
    return f"This is {money(amount)} over the cap. Book anyway?"


def over_cap_detail(order: Order, carrier_id: str, carrier_name: str | None, amount: float | None) -> str:
    """Write the line under the over-cap question: who charges what, and what the cap is."""
    price = next((o.get("price") for o in order.options if o.get("carrier_id") == carrier_id), None)
    who, po = carrier_name or "This carrier", po_label(order.order_id)
    if price is None:
        return f"{who} is over the price cap for {po}."
    if amount is None:
        return f"{who} charges {money(price)} for {po}."
    return f"{who} charges {money(price)}. The cap for {po} is {money(price - amount)}."


def price_cards(order: Order, declined: set[str] | None = None) -> list[dict]:
    """Describe each priced option for side-by-side comparison: label, price, detail line and plain warnings."""
    declined = declined or set()
    cards = []
    for option in order.options:
        price = option.get("price")
        where = {"As ordered": vars(order), "Suggested address": (order.suggestion or {}).get("after")}.get(
            option.get("label"))  # an address choice names the place it ships to: that is the decision
        detail = [address_text(where["street"], where["city"], "", "").rstrip(", ")] if isinstance(where, dict) \
            and where.get("street") else []
        address_choice = bool(detail)  # the same carrier either way: the place and the date are what differ
        if not address_choice and option.get("carrier_name") and option.get("carrier_name") != option.get("label"):
            detail.append(option["carrier_name"])
        if option.get("delivery_date"):
            detail.append(f"arrives {short_date(date.fromisoformat(option['delivery_date']))}")
        if option.get("transit_days") is not None and not address_choice:
            detail.append(_count(option["transit_days"], "day", "days"))
        flags = []
        if price is None:
            flags.append(option.get("note") or "Can't be priced this way")
        else:
            if option.get("above_cap"):
                flags.append("Over the price cap")
            if not option.get("workable", True):
                flags.append("Misses the due date")
            if option.get("carrier_id") in declined:
                flags.append("Declined earlier")
        cards.append({"label": option.get("label") or "Option", "price": "—" if price is None else money(price),
                      "detail": DOT.join(detail), "flags": flags})
    return cards


def recommended_card(order: Order, options: list[dict]) -> int | None:
    """Return which price card the recommended choice books (by position in order.options), or None."""
    primary = next((o for o in options if o.get("primary")), None)
    if primary is None:
        return None
    wanted = None
    if primary["action"] == "choose_carrier":
        carrier_id = primary.get("args", {}).get("carrier_id")
        return next((i for i, o in enumerate(order.options) if o.get("carrier_id") == carrier_id), None)
    if primary["action"] == "confirm":
        wanted = "As ordered"
    elif primary["action"] == "accept_suggestion":
        wanted = "Suggested address"
    return next((i for i, o in enumerate(order.options) if wanted and o.get("label") == wanted), None)


# ---------------------------------------------------------------- editing


def default_edit_field(reason_code: str | None) -> str:
    """Return the field the Edit dialog should open on for a "Needs you" reason."""
    return _DEFAULT_FIELD.get(reason_code or "", "weight_lb")


def _value_text(value: object) -> str:
    """Write one stored value as a person would type or read it."""
    if value is None:
        return ""
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else f"{value:.2f}".rstrip("0")
    if isinstance(value, dict) and all(name in value for name in ADDRESS_FIELDS):
        return address_text(value["street"], value["city"], value["state"], value["zip"])
    return str(value)


def field_text(order: Order, field: str) -> str:
    """Return an order field's current value as text for the Edit dialog's box."""
    return _value_text(getattr(order, field))


def suggestion_text(fix: dict) -> str:
    """Describe a suggested or automatic fix as 'Field: before → after'."""
    name = FIELD_NAMES.get(fix["field"], fix["field"].replace("_", " ").capitalize())
    before = _value_text(fix.get("before")) or "(blank)"
    after = _value_text(fix.get("after")) or "(blank)"
    return f"{name}: {before} → {after}"


# ---------------------------------------------------------------- feedback


def outcome_toast(order: Order, carrier_name: str | None) -> tuple[str, str]:
    """Return (text, toast kind) telling the coordinator where their decision left the order."""
    po = po_label(order.order_id)
    if order.status == BOOKED:
        price = f" for {money(order.price)}" if order.price is not None else ""
        return f"{po} booked with {carrier_name or 'the carrier'}{price}", "ok"
    if order.status == HELD:
        return f"{po} is on hold", "info"
    if order.status == CANCELLED:
        return f"{po} cancelled", "info"
    if order.status == NEEDS_YOU:
        return f"{po} still needs you: {reason_short(order.reason_code)}", "info"
    return f"{po} sent back through the checks", "info"


def event_glyph(kind: str) -> tuple[str, str]:
    """Return the timeline glyph and tone for an event kind (a plain dot for anything unknown)."""
    return EVENT_GLYPHS.get(kind, ("•", "muted"))


def plain_message(message: str) -> str:
    """Tidy an engine timeline message for reading: ISO dates become 'Jul 31'."""
    return re.sub(r"\b(\d{4})-(\d{2})-(\d{2})\b",
                  lambda m: short_date(date(int(m[1]), int(m[2]), int(m[3]))), message)
