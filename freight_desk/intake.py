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


def _order_from_row(row: dict[str, str]) -> Order:
    """Build one Order from a row of raw text, keeping that text in order.entered."""
    entered = {name: row[name] for name in REQUIRED_COLUMNS}
    return Order(
        po_number=row["po_number"].strip().upper(),
        customer_id=row["customer_id"].strip(),
        school_name=row["school_name"].strip(),
        street=row["street"].strip(),
        city=row["city"].strip(),
        state=row["state"].strip(),
        zip=row["zip"].strip(),
        sku=row["sku"].strip().upper(),
        pallets=_pallets(row["pallets"]),
        weight_lb=_weight(row["weight_lb"]),
        order_value_usd=_money(row["order_value_usd"]),
        ship_date=parse_date(row["ship_date"]),
        due_date=parse_date(row["due_date"]),
        arrival_time=row["arrival_time"].strip(),
        entered=entered,
    )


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
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return IntakeResult(errors=[f"{name}: could not read file ({exc})"])

    frame = frame.fillna("")  # short rows come back as NaN even with keep_default_na=False
    frame.columns = [str(column).strip() for column in frame.columns]
    missing = [column for column in REQUIRED_COLUMNS if column not in frame.columns]
    if missing:
        return IntakeResult(errors=[f"{name}: missing column(s): {', '.join(missing)}"])
    if frame.empty:
        return IntakeResult(errors=[f"{name}: empty file (headers only, no orders)"])

    orders = [_order_from_row(row) for row in frame.to_dict("records")]
    return IntakeResult(orders=orders)
