"""Duplicate PO check (design §7.3): an identical copy of an earlier order is dropped; a different one is set aside."""
from __future__ import annotations

from typing import TYPE_CHECKING

from freight_desk.models import DROPPED, Failure, Fix, Order

if TYPE_CHECKING:
    from freight_desk.rules import Context

DUPLICATE_PO = "DUPLICATE_PO"

# Not part of what was ordered: a PO sent again later arrives at a different time but is the same order.
NOT_COMPARED = {"arrival_time"}


def _same_text(value: object) -> str:
    """Return entered text with case and extra whitespace removed, so ' 10482' and '10482' compare equal."""
    return " ".join(str(value).split()).casefold()


def _compared_fields(earlier: Order, order: Order) -> list[str]:
    """List the entered fields two copies of a PO are compared on: everything but when each one arrived."""
    return sorted((set(earlier.entered) | set(order.entered)) - NOT_COMPARED)


def _differing_fields(earlier: Order, order: Order) -> list[str]:
    """List the entered fields whose text differs between two orders, ignoring whitespace, case and arrival time."""
    names = _compared_fields(earlier, order)
    return [
        name for name in names
        if _same_text(earlier.entered.get(name, "")) != _same_text(order.entered.get(name, ""))
    ]


def check(order: Order, ctx: Context) -> list[Failure]:
    """Flag an order whose PO number is already in the database."""
    if DUPLICATE_PO in order.confirmed:
        return []
    earlier = ctx.existing(order.po_number)
    if earlier is None:
        return []
    differing = _differing_fields(earlier, order)
    if not differing:
        return [Failure(DUPLICATE_PO, "po_number", f"PO {order.po_number} is an identical copy of an earlier order")]
    return [
        Failure(
            DUPLICATE_PO, "po_number",
            f"Duplicate PO number, contents differ: {', '.join(differing)}",
        )
    ]


def fix(order: Order, failure: Failure, ctx: Context) -> Fix | None:
    """Drop the order when every entered field matches the earlier order with its PO number, otherwise None."""
    if failure.code != DUPLICATE_PO:
        return None
    earlier = ctx.existing(order.po_number)
    if earlier is None or _differing_fields(earlier, order):
        return None
    compared = len(_compared_fields(earlier, order))
    return Fix(
        DUPLICATE_PO, "status", order.status, DROPPED,
        [
            f"database: PO {earlier.po_number} is already there (status {earlier.status})",
            f"every entered field of this copy matches that order, ignoring spaces, capital letters and the "
            f"time it arrived ({compared} fields compared), so the copy is dropped",
        ],
    )
