"""Text clean-up so that "123 Main Street." and "123 MAIN ST" compare as the same thing."""
from __future__ import annotations

import difflib
import re

from freight_desk.models import Order

# Whole-word postal abbreviations applied to streets after the text is normalized.
STREET_ABBREVIATIONS = {
    "STREET": "ST",
    "AVENUE": "AVE",
    "ROAD": "RD",
    "DRIVE": "DR",
    "BOULEVARD": "BLVD",
    "LANE": "LN",
    "COURT": "CT",
    "PLACE": "PL",
    "PARKWAY": "PKWY",
    "HIGHWAY": "HWY",
    "NORTH": "N",
    "SOUTH": "S",
    "EAST": "E",
    "WEST": "W",
    "SUITE": "STE",
}

# Any character that is not a letter, digit, whitespace or dash (underscore counts as punctuation).
_PUNCTUATION = re.compile(r"[^\w\s-]|_")
# A dash that is not between two letters/digits, e.g. a lone " - " or a trailing "-".
_LOOSE_DASH = re.compile(r"(?<!\w)-|-(?!\w)")
# A ZIP body of four or five ASCII digits.
_ZIP_DIGITS = re.compile(r"\d{4,5}", re.ASCII)


def normalize_text(s: str | None) -> str:
    """Uppercase the text, turn punctuation into spaces (keeping dashes inside words like PAP-100), and collapse whitespace."""
    if not isinstance(s, str):
        return ""
    text = _PUNCTUATION.sub(" ", s.upper())
    text = _LOOSE_DASH.sub(" ", text)
    return " ".join(text.split())


def normalize_street(s: str | None) -> str:
    """Normalize a street and shorten standard words (STREET→ST, EAST→E, SUITE→STE, ...)."""
    words = normalize_text(s).split()
    return " ".join(STREET_ABBREVIATIONS.get(word, word) for word in words)


def normalize_zip(s: str | None) -> str:
    """Keep the five digits before any ZIP+4 dash, restore a dropped leading zero, else return the text stripped."""
    if not isinstance(s, str):
        return ""
    text = s.strip()
    head = text.split("-")[0].strip()
    if _ZIP_DIGITS.fullmatch(head):
        return head.zfill(5)
    return text


def normalize_id(s: str | None) -> str:
    """Strip spaces and uppercase an ID such as a customer number, so " c001 " reads as "C001"."""
    if not isinstance(s, str):
        return ""
    return s.strip().upper()


def similarity(a: str | None, b: str | None) -> float:
    """Return how alike two texts are after normalizing, from 0.0 (nothing shared) to 1.0 (identical)."""
    return difflib.SequenceMatcher(None, normalize_text(a), normalize_text(b)).ratio()


# Which clean-up each order field gets, in the order notes are written.
_CLEANERS = (
    ("po_number", normalize_text),
    ("customer_id", normalize_id),
    ("street", normalize_street),
    ("city", normalize_text),
    ("state", normalize_text),
    ("zip", normalize_zip),
    ("sku", normalize_text),
)


def clean_order(order: Order) -> list[str]:
    """Normalize the order's PO, customer ID, street, city, state, ZIP and SKU in place and return a note for each value that changed."""
    notes = []
    for name, cleaner in _CLEANERS:
        before = getattr(order, name)
        after = cleaner(before)
        if after != before:
            setattr(order, name, after)
            if before:
                notes.append(f"{name}: '{before}' → '{after}'")
    return notes
