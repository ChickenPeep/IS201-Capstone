"""The order checks: each rule module finds problems, fixes them when the data proves it, or suggests a fix."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Callable

from freight_desk.models import Fix, Order
from freight_desk.reference import Reference
from freight_desk.rules import address, dates_rules, duplicates, weight
from freight_desk.settings import Settings

# Rule modules in precedence order. Each has check(order, ctx) and fix(order, failure, ctx),
# and may have suggest(order, failure, ctx). To add a rule, import it and append it here.
ORDER_RULES = [address, weight, dates_rules, duplicates]


@dataclass
class Context:
    ref: Reference
    settings: Settings
    today: date
    existing: Callable[[str], Order | None]  # earlier order with this PO number, or None


def apply_fix(order: Order, fix: Fix) -> None:
    """Write the fix's new value onto the order (a field="address" fix sets street, city, state and ZIP)."""
    if fix.field == "address":
        for name in address.ADDRESS_FIELDS:
            setattr(order, name, fix.after[name])
    else:
        setattr(order, fix.field, fix.after)
