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


def _abbreviate(text: str) -> str:
    """Normalize text and shorten standard street words (STREET→ST, EAST→E, SUITE→STE, ...)."""
    return " ".join(STREET_ABBREVIATIONS.get(word, word) for word in normalize_text(text).split())


def normalize_street(s: str | None) -> str:
    """Normalize a street, shorten standard words (STREET→ST, EAST→E, SUITE→STE, ...) and keep a "#4" unit marker."""
    if not isinstance(s, str):
        return ""
    first, *after_hash = s.split("#")
    words = [_abbreviate(first)]
    for part in after_hash:
        part = _abbreviate(part)
        if part:
            words.append("#" + part)
    return " ".join(word for word in words if word)


# Words that start a unit at the end of a street, as in "STE 4", "UNIT 2B" or "APT 3".
UNIT_WORDS = {"STE", "SUITE", "UNIT", "RM", "APT"}


def _split_unit(s: str | None) -> tuple[str, str]:
    """Split a normalized street into the building's street and one trailing unit ("STE 4", "#4"), which may be ''."""
    words = normalize_street(s).split()
    cut = len(words)
    if len(words) > 2 and words[-2] in UNIT_WORDS:
        cut = len(words) - 2
    elif len(words) > 1 and words[-1].startswith("#"):
        cut = len(words) - 1
    return " ".join(words[:cut]), " ".join(words[cut:])


def street_base(s: str | None) -> str:
    """Normalize a street and drop one trailing unit ("STE 4", "UNIT 2B", "RM 101", "APT 3", "#4") so it compares with the building's street."""
    return _split_unit(s)[0]


def street_unit(s: str | None) -> str:
    """Return the trailing unit that street_base drops (e.g. "STE 4"), or '' when there is none."""
    return _split_unit(s)[1]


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
