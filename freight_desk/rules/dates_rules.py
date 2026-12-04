"""Ship and due date checks (design §7.3): company rules fill in missing or past dates; backwards dates are never fixed."""
from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from freight_desk.dates import next_business_day, subtract_business_days
from freight_desk.models import Failure, Fix, Order

if TYPE_CHECKING:
    from freight_desk.rules import Context

SHIP_DATE_MISSING = "SHIP_DATE_MISSING"
SHIP_DATE_PAST = "SHIP_DATE_PAST"
DUE_DATE_MISSING = "DUE_DATE_MISSING"
DATES_BACKWARDS = "DATES_BACKWARDS"


def _day(d: date) -> str:
    """Write a date with its weekday, e.g. 'Wednesday 2026-07-29'."""
    return f"{d:%A} {d.isoformat()}"


# ---------------------------------------------------------------- checks


def _check_ship(order: Order, ctx: Context) -> Failure | None:
    """Flag a blank ship date, or one before today (always ctx.today, never the computer's clock)."""
    if order.ship_date is None:
        return Failure(SHIP_DATE_MISSING, "ship_date", "No ship date entered")
    if order.ship_date < ctx.today:
        return Failure(
            SHIP_DATE_PAST, "ship_date",
            f"Ship date {order.ship_date.isoformat()} is before today ({ctx.today.isoformat()})",
        )
    return None


def _check_due(order: Order, ctx: Context) -> Failure | None:
    """Flag a blank due date."""
    if order.due_date is None:
        return Failure(DUE_DATE_MISSING, "due_date", "No due date entered")
    return None


def _check_backwards(order: Order, ctx: Context) -> Failure | None:
    """Flag a due date before the ship date."""
    if order.ship_date is None or order.due_date is None or order.due_date >= order.ship_date:
        return None
    return Failure(
        DATES_BACKWARDS, "due_date",
        f"Due date before ship date: due {order.due_date.isoformat()}, ships {order.ship_date.isoformat()}",
    )


# ---------------------------------------------------------------- fixes


def _fix_ship(order: Order, failure: Failure, ctx: Context) -> Fix:
    """Move a missing or past ship date to the next business day after today."""
    new_date = next_business_day(ctx.today)
    if failure.code == SHIP_DATE_MISSING:
        rule = "company rule: a missing ship date becomes the next business day after today"
        fact = f"no ship date was entered; today is {_day(ctx.today)}, so the next business day is {_day(new_date)}"
    else:
        rule = "company rule: a ship date in the past moves to the next business day after today"
        fact = (
            f"the entered {order.ship_date.isoformat()} is before today, {_day(ctx.today)}; "
            f"the next business day is {_day(new_date)}"
        )
    return Fix(failure.code, "ship_date", order.ship_date, new_date, [rule, fact])


def _fix_due(order: Order, failure: Failure, ctx: Context) -> Fix | None:
    """Set a missing due date to due_days_before_school business days before the school's first day, if that is not before the ship date."""
    customer = ctx.ref.customers.get(order.customer_id)
    if customer is None:
        return None  # no school, no first day of school to count back from
    days = ctx.settings.due_days_before_school
    new_date = subtract_business_days(customer.first_day_of_school, days)
    if order.ship_date is not None and new_date < order.ship_date:
        return None  # the company rule would put the due date before the ship date
    return Fix(
        DUE_DATE_MISSING, "due_date", order.due_date, new_date,
        [
            f"company rule: a missing due date is {days} business days before the school's first day",
            f"customer list: {customer.school_name} ({customer.customer_id}) starts school on "
            f"{_day(customer.first_day_of_school)}, and {days} business days earlier is {_day(new_date)}",
        ],
    )


# ---------------------------------------------------------------- the rule interface


def check(order: Order, ctx: Context) -> list[Failure]:
    """Return the ship and due date problems, checking for backwards dates only once both dates are sound."""
    found = []
    for detect in (_check_ship, _check_due):
        failure = detect(order, ctx)
        if failure is not None and failure.code not in order.confirmed:
            found.append(failure)
    if not found:
        backwards = _check_backwards(order, ctx)
        if backwards is not None and backwards.code not in order.confirmed:
            found.append(backwards)
    return found


def fix(order: Order, failure: Failure, ctx: Context) -> Fix | None:
    """Return the company-rule fix for a missing or past date, or None (backwards dates are never fixed)."""
    if failure.code in (SHIP_DATE_MISSING, SHIP_DATE_PAST):
        return _fix_ship(order, failure, ctx)
    if failure.code == DUE_DATE_MISSING:
        return _fix_due(order, failure, ctx)
    return None
