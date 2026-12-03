"""The words the engine records, rewritten for the coordinator at display time (the stored data stays as it is).

School names instead of customer codes, addresses in normal capitals, dates like "Jul 31", field names in plain
words, no line that repeats its headline, and honest labels and banner headings. No tkinter here.
"""
from __future__ import annotations

import re
from datetime import datetime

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


def readable(text: str, names: dict[str, str]) -> str:
    """Rewrite one engine line for reading: customer codes → school names, title-case addresses, plain dates and fields."""
    def customer(match: re.Match) -> str:
        name = names.get(match.group(1))
        if name is None:
            return match.group(0)
        return name + (match.group(2) or "")

    text = fmt.plain_message(text)
    text = re.sub(r"\bcustomer (C\d{3})('s)?(?!\w)", customer, text)
    text = re.sub(r" \((C\d{3})\)", lambda m: "" if m.group(1) in names else m.group(0), text)
    text = re.sub(r"\b(C\d{3}) ", lambda m: "" if text[m.end():].startswith(names.get(m.group(1), "\0")) else m.group(0),
                  text)
    text = _SNAKE.sub(lambda m: _FIELD_WORDS.get(m.group(1), m.group(1).replace("_", " ")), text)
    text = re.sub(r"(?<![\d.,])(\d{4,})(?= lb\b)", lambda m: f"{int(m.group(1)):,}", text)
    return _CAPS_WORD.sub(_title_word, text)


def _sentence(text: str) -> str:
    """Start a line with a capital letter."""
    return text[:1].upper() + text[1:]


def evidence_lines(order: Order, names: dict[str, str]) -> list[str]:
    """Return an order's evidence for the decision panel, without repeating the headline above it."""
    headline = order.reason_text or ""
    lines = []
    for line in order.evidence:
        if headline and line.startswith(headline + ": "):
            line = _LEADS.get(order.reason_code or "", "") + line[len(headline) + 2:]
        lines.append(_sentence(readable(line, names)))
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
        return "Recommended"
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
