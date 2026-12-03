"""Read an order CSV into Order records, rejecting broken files and keeping bad cells as missing values."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from freight_desk.dates import parse_date
from freight_desk.models import Order

REQUIRED_COLUMNS = [
    "po_number",
    "customer_id",
    "school_name",
    "street",
    "city",
    "state",
    "zip",
    "sku",
    "pallets",
    "weight_lb",
    "order_value_usd",
    "ship_date",
    "due_date",
    "arrival_time",
]

# Unit words allowed after a weight, longest first so "1800 lbs" loses the whole "lbs".
_WEIGHT_UNITS = ("lbs", "lb")


@dataclass
class IntakeResult:
    orders: list[Order] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _number(raw: str) -> float | None:
    """Read text like '1,800' or '5200.50' as a finite number, or return None."""
    text = raw.replace(",", "").strip()
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def _weight(raw: str) -> float | None:
    """Read a weight, allowing commas and a trailing 'lb' or 'lbs', or return None."""
    text = raw.strip().lower()
    for unit in _WEIGHT_UNITS:
        if text.endswith(unit):
            text = text[: -len(unit)]
            break
    return _number(text)


def parse_weight(raw: str) -> float | None:
    """Read entered weight text the way intake does (commas and a trailing 'lb' allowed), or return None."""
    return _weight(raw)


def _money(raw: str) -> float | None:
    """Read a dollar amount, allowing a leading '$' and commas, or return None."""
    return _number(raw.strip().lstrip("$"))


def _pallets(raw: str) -> int | None:
    """Read a whole pallet count (e.g. '2' or '2.0'), or return None."""
    value = _number(raw)
    if value is None or not value.is_integer():
        return None
    return int(value)


def _text(raw: str) -> str:
    """Read a text cell with the surrounding spaces removed."""
    return raw.strip()


def _code(raw: str) -> str:
    """Read a code cell (PO number, SKU) trimmed and uppercased."""
    return raw.strip().upper()


# How each column's raw text becomes an order value; a cell that can't be read becomes None.
_PARSERS = {
    "po_number": _code,
    "customer_id": _text,
    "school_name": _text,
    "street": _text,
    "city": _text,
    "state": _text,
    "zip": _text,
    "sku": _code,
    "pallets": _pallets,
    "weight_lb": _weight,
    "order_value_usd": _money,
    "ship_date": parse_date,
    "due_date": parse_date,
    "arrival_time": _text,
}


def parse_field(field: str, raw: object) -> object:
    """Read one cell of raw text for this column exactly as intake does (None when unreadable); an unknown column raises ValueError."""
    parser = _PARSERS.get(field)
    if parser is None:
        raise ValueError(f"Unknown order field: {field!r}")
    return parser("" if raw is None else str(raw))


def _order_from_row(row: dict[str, str]) -> Order:
    """Build one Order from a row of raw text, keeping that text in order.entered."""
    entered = {name: row[name] for name in REQUIRED_COLUMNS}
    values = {name: parse_field(name, row[name]) for name in REQUIRED_COLUMNS}
    return Order(**values, entered=entered)


def read_order_file(path: Path) -> IntakeResult:
    """Read one order file; a broken file gives no orders and one error, a bad cell becomes None."""
    path = Path(path)
    name = path.name
    if path.suffix.lower() != ".csv":
        return IntakeResult(errors=[f"{name}: not a CSV file"])
    try:
        frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    except pd.errors.EmptyDataError:
        return IntakeResult(errors=[f"{name}: empty file"])
    except UnicodeDecodeError:
        return IntakeResult(errors=[f"{name}: this file isn't plain CSV text, so it couldn't be read"])
    except OSError as exc:
        reason = (exc.strerror or type(exc).__name__).rstrip(".").lower()
        return IntakeResult(errors=[f"{name}: could not read the file ({reason})"])
    except ValueError:  # pandas' ParserError: rows with the wrong number of cells, broken quoting
        return IntakeResult(errors=[f"{name}: the rows don't line up as CSV columns, so it couldn't be read"])

    frame = frame.fillna("")  # short rows come back as NaN even with keep_default_na=False
    frame.columns = [str(column).strip() for column in frame.columns]
    missing = [column for column in REQUIRED_COLUMNS if column not in frame.columns]
    if missing:
        return IntakeResult(errors=[f"{name}: missing column(s): {', '.join(missing)}"])
    if frame.empty:
        return IntakeResult(errors=[f"{name}: empty file (headers only, no orders)"])

    orders = [_order_from_row(row) for row in frame.to_dict("records")]
    return IntakeResult(orders=orders)
