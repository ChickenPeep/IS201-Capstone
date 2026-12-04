"""The words the engine records, rewritten for the coordinator at display time (the stored data stays as it is).

School names instead of customer codes, addresses in normal capitals, dates like "Jul 31", field names in plain
words, no line that repeats its headline, and honest labels and banner headings. No tkinter here.
"""
from __future__ import annotations

import re
from datetime import date, datetime

from freight_desk.gui import format as fmt
from freight_desk.models import Order

INBOX_UNREADABLE = "A file in the inbox couldn't be read"
INBOX_UNMOVABLE = "A file couldn't be moved out of the inbox: is it open in another program?"
INBOX_MIXED = "Some inbox files couldn't be moved or read"
INBOX_STOPPED = "The inbox couldn't be checked"

# Words that stay in capitals wherever they appear.
_KEEP = {"ZIP", "LTL", "PO", "SKU", "CSV", "AM", "PM", "USD", "OK"}
# Stored field names as a person says them.
_FIELD_WORDS = {"weight_lb": "weight", "order_value_usd": "order value", "customer_id": "customer number",
                "arrival_time": "arrival time", "po_number": "PO number"}
# Column names for the duplicate comparison, where they differ from the Edit dialog's.
_COMPARE_NAMES = {"arrival_time": "Arrived", "po_number": "PO number"}
# A short lead-in for evidence whose remainder doesn't read on its own once the headline is taken off.
_LEADS = {"DUPLICATE_PO": "Differs from the first copy in: "}
# Why the tool recommends a choice, by the action it runs (carrier picks blend price, on-time record and lane).
_REASONS = {"confirm": "we never change a real address without you",
            "accept_suggestion": "the school's usual address",
            "choose_carrier": "price and reliability"}

_CAPS_WORD = re.compile(r"(?<![\w-])([A-Z][A-Z']+)(?![\w-])")
_SNAKE = re.compile(r"\b([a-z]+(?:_[a-z]+)+)\b")


def _title_word(match: re.Match) -> str:
    """Write one all-capitals word in normal capitals unless it is a code that stays capitalized."""
    word = match.group(1)
    letters = word.strip("'")
    if letters in _KEEP:
        return word
    if len(letters) >= 3:
        return word.capitalize()
    before, after = match.string[:match.start()], match.string[match.end():]
    # A two-letter word is a street ending (RD, CT, LN) right after a capitalized street word, not a state code.
    if re.search(r"[A-Z][A-Za-z']{2,} $", before) and not re.match(r" \d{5}\b", after):
        return word.capitalize()
    return word


def _lb(raw: object) -> str:
    """Write a weight with its unit and thousands separators, e.g. '2630' → '2,630 lb'; '(blank)' stays."""
    try:
        value = float(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return str(raw) if raw not in (None, "") else "(blank)"
    return f"{value:,.0f} lb" if value.is_integer() else f"{value:,.1f} lb"


def _closeness(percent: int) -> str:
    """Say how alike two spellings are without a percentage."""
    if percent >= 95:
        return "a near-exact match for"
    return "a close match for" if percent >= 85 else "similar to"


def _status_words(status: str) -> str:
    """Return an order status in plain lower-case words, e.g. READY → 'ready to book'."""
    return fmt.STATUS_PILLS.get(status, (status.replace("_", " "), ""))[0].lower()


def readable(text: str, names: dict[str, str]) -> str:
    """Rewrite one engine line for reading: customer codes → school names, title-case addresses, plain dates and fields."""
    def customer(match: re.Match) -> str:
        name = names.get(match.group(1))
        if name is None:
            return match.group(0)
        return name + (match.group(2) or "")

    def code_before_its_name(match: re.Match) -> str:
        name = names.get(match.group(1))
        return "" if name and match.string[match.end():].startswith(name) else match.group(0)

    text = fmt.plain_message(text)
    text = re.sub(r"Fixed the customer: \S+ → (C\d{3})\b",
                  lambda m: f"Matched the school: {names[m.group(1)]}" if m.group(1) in names else m.group(0), text)
    text = re.sub(r"Fixed the status: [A-Z_]+ → DROPPED",
                  "Dropped as an exact duplicate of an earlier order with this PO number", text)
    text = re.sub(r"\(status ([A-Z_]+)\)", lambda m: f"({_status_words(m.group(1))})", text)
    text = re.sub(r"(Fixed the weight: )(\(blank\)|[\d.]+) → ([\d.]+)",
                  lambda m: f"{m.group(1)}{_lb(m.group(2))} → {_lb(m.group(3))}", text)
    text = re.sub(r"\bcustomer (C\d{3})('s)?(?!\w)", customer, text)
    text = re.sub(r" \((C\d{3})\)", lambda m: "" if m.group(1) in names else m.group(0), text)
    text = re.sub(r"\b(C\d{3}) ", code_before_its_name, text)
    text = re.sub(r"'([^']+)' is 100% like \1\b", r"\1 matches exactly", text, flags=re.IGNORECASE)
    text = re.sub(r"'([^']+)' is (\d+)% like (.+?)(?= and the |$)",
                  lambda m: f"{m.group(1)} is {_closeness(int(m.group(2)))} {m.group(3)}"
                            + ("," if m.string[m.end():] else ""), text)
    text = re.sub(r"\bthis customer\b", "this school", text)
    text = _SNAKE.sub(lambda m: _FIELD_WORDS.get(m.group(1), m.group(1).replace("_", " ")), text)
    text = re.sub(r"(?<![\d.,])(\d{4,})(?= lb\b)", lambda m: f"{int(m.group(1)):,}", text)
    return _CAPS_WORD.sub(_title_word, text)


def fix_text(fix: dict, names: dict[str, str]) -> str:
    """Describe an automatic fix as a person would: the school matched, the copy dropped, or 'Field: before → after'."""
    field, after = fix["field"], fix.get("after")
    if field == "customer_id":
        return f"Matched the school: {names.get(str(after), str(after))}"
    if field == "status" and after == "DROPPED":
        po = fix.get("po_number") or str(fix.get("order_id", "")).partition("#")[0]
        return f"Dropped as an exact duplicate of PO {po}"
    if field == "weight_lb":
        return f"Weight: {_lb(fix.get('before'))} → {_lb(after)}"
    return readable(fmt.suggestion_text(fix), names)


def now_text(order: Order, field: str) -> str:
    """Write an order field's current value for reading, e.g. '1,050 lb', '$2,100', 'Aug 20, 2026'."""
    value = getattr(order, field)
    if value is None or value == "":
        return "blank"
    if field == "weight_lb":
        return _lb(value)
    if field == "order_value_usd":
        return fmt.whole_money(value)
    if field == "pallets":
        return f"{value:,} {'pallet' if value == 1 else 'pallets'}"
    if isinstance(value, date):
        return f"{fmt.short_date(value)}, {value.year}"
    return readable(str(value), {})


def _sentence(text: str) -> str:
    """Start a line with a capital letter."""
    return text[:1].upper() + text[1:]


def evidence_lines(order: Order, names: dict[str, str]) -> list[str]:
    """Return an order's evidence for the decision panel, without repeating the headline above it."""
    headline = order.reason_text or ""
    usual = (order.suggestion or {}).get("after")
    if order.reason_code == "ADDR_NEW_DESTINATION" and isinstance(usual, dict) and usual.get("street"):
        # The headline already says it's new; say where it ships and where this school usually receives.
        past = next((m.group(0) for line in order.suggestion.get("evidence", [])
                     for m in [re.search(r"\(\d+ past orders?\)", line)] if m), "")
        ships = fmt.address_text(order.street, order.city, order.state, order.zip)
        usually = fmt.address_text(usual["street"], usual["city"], "", "").rstrip(", ")
        return [f"Ships to {ships}; usually {usually} {past}".rstrip()]
    lines = []
    for line in order.evidence:
        if headline and line.startswith(headline + ": "):
            line = _LEADS.get(order.reason_code or "", "") + line[len(headline) + 2:]
        lines.append(_sentence(readable(line, names)))
    return lines


def suggestion_evidence(order: Order, names: dict[str, str]) -> list[str]:
    """Return a suggested fix's evidence for its box, leaving out what the line above already said.

    A new destination's evidence line already gives the school's usual address and its past orders.
    """
    lines = [_sentence(readable(line, names)) for line in (order.suggestion or {}).get("evidence", [])]
    if order.reason_code == "ADDR_NEW_DESTINATION":  # the evidence line above already names both addresses
        ordered = fmt.address_text(order.street, order.city, order.state, order.zip)
        lines = [f"It's {line[len(ordered) + 4:]}" if line.startswith(ordered + " is ") else line
                 for line in lines if "usual address" not in line and "past order" not in line]
    return lines


def _entered_text(field: str, raw: str) -> str:
    """Write one entered value for the comparison: arrival times in 12-hour time, the rest as typed."""
    if field == "arrival_time":
        try:
            return fmt.clock_text(datetime.strptime(raw.strip(), "%H:%M"))
        except ValueError:
            return raw
    return raw


def duplicate_rows(order: Order, first: Order | None) -> list[tuple[str, str, str]]:
    """Return (field, first copy, this copy) for each field a duplicate PO differs in, as each copy was entered."""
    if first is None:
        return []
    fields: list[str] = []
    for line in order.evidence:
        _head, found, rest = line.partition("contents differ: ")
        if found:
            fields += [name.strip() for name in rest.split(",") if name.strip()]
    rows = []
    for field in fields:
        name = _COMPARE_NAMES.get(field) or fmt.FIELD_NAMES.get(field) or field.replace("_", " ").capitalize()
        rows.append((name, _entered_text(field, first.entered.get(field, "")) or "(blank)",
                     _entered_text(field, order.entered.get(field, "")) or "(blank)"))
    return rows


def recommended_note(options: list[dict], declined: set[str]) -> str | None:
    """Return the label for the recommended choice; over the cap it says why it is still the pick.

    The choice's own "Over the price cap" warning shows right under this label, so it isn't repeated here.
    """
    primary = next((o for o in options if o.get("primary")), None)
    if primary is None:
        return None
    if not primary.get("above_cap"):
        return "Recommended: " + _REASONS.get(primary.get("action"), "price and reliability")
    if declined:
        return "Cheapest that hasn't declined"
    return "Cheapest choice"


def inbox_heading(results: list[dict]) -> str:
    """Return the banner heading for the inbox files that had problems: moving, reading, or both."""
    kinds = {result.get("problem", "read") for result in results if result.get("errors")}
    if kinds == {"move"}:
        return INBOX_UNMOVABLE
    if "move" in kinds:
        return INBOX_MIXED
    return INBOX_UNREADABLE


def customer_names(ref) -> dict[str, str]:
    """Return customer code → school name from the reference data."""
    return {code: customer.school_name for code, customer in ref.customers.items()}
