"""Carrier matching: hard filters, scoring, capacity, and booking a round of orders hardest-first with declines."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Protocol

from freight_desk.models import BOOKED, NEEDS_YOU, Order, Quote
from freight_desk.pricing import DEADLINE_UNREACHABLE, SCHOOL_CLOSED, needs_liftgate, quote
from freight_desk.rules import Context

# Reasons an order goes to "Needs you" from booking.
NO_CARRIER = "NO_CARRIER"
NO_CARRIER_UNDER_CAP = "NO_CARRIER_UNDER_CAP"

# Reasons a carrier is filtered out (besides a quote's own problem, such as SCHOOL_CLOSED).
BLOCKED = "blocked"
INSURANCE_EXPIRED = "insurance expired"
STATE_NOT_SERVED = "state not served"
OVER_MAX_WEIGHT = "over max weight"
NO_LIFTGATE = "no liftgate"
NO_CAPACITY = "no capacity"

# Scores are rounded so float noise never decides a tie; real ties go to the carrier ID.
SCORE_DIGITS = 9


class Capacity(Protocol):
    def used(self, carrier_id: str, ship_date: date) -> int:
        """Return how many of the carrier's slots are used on this ship date."""

    def take(self, carrier_id: str, ship_date: date) -> None:
        """Use one of the carrier's slots on this ship date."""


class MemoryCapacity:
    """Capacity kept in a dict of (carrier_id, ship_date) -> slots used."""

    def __init__(self, used: dict[tuple[str, date], int] | None = None) -> None:
        self._used = dict(used or {})

    def used(self, carrier_id: str, ship_date: date) -> int:
        """Return how many of the carrier's slots are used on this ship date."""
        return self._used.get((carrier_id, ship_date), 0)

    def take(self, carrier_id: str, ship_date: date) -> None:
        """Use one of the carrier's slots on this ship date."""
        key = (carrier_id, ship_date)
        self._used[key] = self._used.get(key, 0) + 1


class Responses(Protocol):
    def responds(self, po_number: str, carrier_id: str) -> str:
        """Return "accept" or "decline" for this carrier's answer to this order."""


class AlwaysAccept:
    """Responses where every carrier accepts every offer."""

    def responds(self, po_number: str, carrier_id: str) -> str:
        """Always return "accept"."""
        return "accept"


@dataclass
class RoundResult:
    po_number: str
    outcome: str  # BOOKED or NEEDS_YOU
    quote: Quote | None
    benchmark: float | None
    declined: list[str] = field(default_factory=list)
    reason_code: str | None = None
    options: list[Quote] = field(default_factory=list)
    order_id: str = ""  # the store's key, so copies of one PO number never get mixed up
    declined_prices: dict[str, float] = field(default_factory=dict)  # each declined carrier's offered price


def _screen(order: Order, ctx: Context, capacity: Capacity) -> tuple[list[Quote], dict[str, str], list[Quote]]:
    """Run every filter; return the eligible quotes, the excluded carriers with reasons, and the
    quotes of carriers that failed only because the schedule cannot work."""
    eligible: list[Quote] = []
    excluded: dict[str, str] = {}
    schedule_only: list[Quote] = []
    liftgate_needed = needs_liftgate(order, ctx.ref)
    for carrier in ctx.ref.carriers:
        if carrier.blocked:
            excluded[carrier.carrier_id] = BLOCKED
            continue
        q = quote(order, carrier, ctx)
        if carrier.insurance_expires < q.ship_date:
            excluded[carrier.carrier_id] = INSURANCE_EXPIRED
        elif order.state not in carrier.states_served:
            excluded[carrier.carrier_id] = STATE_NOT_SERVED
        elif order.weight_lb > carrier.max_weight_lb:
            excluded[carrier.carrier_id] = OVER_MAX_WEIGHT
        elif liftgate_needed and not carrier.liftgate_available:
            excluded[carrier.carrier_id] = NO_LIFTGATE
        elif capacity.used(carrier.carrier_id, q.ship_date) >= carrier.daily_capacity:
            excluded[carrier.carrier_id] = NO_CAPACITY
        elif not q.workable:
            excluded[carrier.carrier_id] = q.problem or "unworkable"
            schedule_only.append(q)
        else:
            eligible.append(q)
    return eligible, excluded, schedule_only


def eligible_quotes(order: Order, ctx: Context, capacity: Capacity) -> tuple[list[Quote], dict[str, str]]:
    """Return the workable quotes from carriers that pass every hard filter, and a map of excluded carrier to reason."""
    eligible, excluded, _ = _screen(order, ctx, capacity)
    return eligible, excluded


def _scale(values: list[float], higher_is_better: bool) -> list[float]:
    """Min-max scale values to 0-1 (1 is best); if they are all equal, every value scales to 1.0."""
    low, high = min(values), max(values)
    if high == low:
        return [1.0] * len(values)
    if higher_is_better:
        return [(v - low) / (high - low) for v in values]
    return [(high - v) / (high - low) for v in values]


def score_quotes(quotes: list[Quote], order: Order, ctx: Context) -> list[tuple[float, Quote]]:
    """Score quotes on price, on-time record and lane experience (weights from settings), best first."""
    if not quotes:
        return []
    carriers = {c.carrier_id: c for c in ctx.ref.carriers}
    price = _scale([q.price for q in quotes], higher_is_better=False)
    on_time = _scale([carriers[q.carrier_id].on_time_pct for q in quotes], higher_is_better=True)
    lane = _scale(
        [float(ctx.ref.lane_counts.get((q.carrier_id, order.state), 0)) for q in quotes],
        higher_is_better=True,
    )
    s = ctx.settings
    scored = []
    for i, q in enumerate(quotes):
        total = s.score_weight_price * price[i] + s.score_weight_on_time * on_time[i] + s.score_weight_lane * lane[i]
        scored.append((round(total, SCORE_DIGITS), q))
    scored.sort(key=lambda pair: (-pair[0], pair[1].carrier_id))
    return scored


def _cheapest_first(quotes: list[Quote]) -> list[Quote]:
    """Return the quotes sorted by price, ties by carrier ID."""
    return sorted(quotes, key=lambda q: (q.price, q.carrier_id))


def _no_quote_reason(excluded: dict[str, str]) -> str:
    """Pick the "Needs you" reason for an order no carrier can take."""
    reasons = set(excluded.values())
    if SCHOOL_CLOSED in reasons and DEADLINE_UNREACHABLE not in reasons:
        return SCHOOL_CLOSED
    if DEADLINE_UNREACHABLE in reasons:
        return DEADLINE_UNREACHABLE
    return NO_CARRIER


def first_offer(quotes: list[Quote], order: Order, ctx: Context, skip: set[str] | frozenset = frozenset()) -> Quote | None:
    """Return the quote a booking round offers first (best score under the cap), leaving out carriers in skip.

    This is what booking will most likely book, so it is the price to show before the coordinator decides.
    """
    if not quotes:
        return None
    cap = min(q.price for q in quotes) * (1 + ctx.settings.price_cap_pct / 100)
    return next((q for _, q in score_quotes(quotes, order, ctx) if q.price <= cap and q.carrier_id not in skip), None)


def _book_one(order: Order, ctx: Context, capacity: Capacity, responses: Responses) -> RoundResult:
    """Offer the order to its carriers best score first, under the price cap, until one accepts."""
    quotes, excluded, schedule_only = _screen(order, ctx, capacity)
    if not quotes:
        return RoundResult(
            po_number=order.po_number,
            outcome=NEEDS_YOU,
            quote=None,
            benchmark=None,
            reason_code=_no_quote_reason(excluded),
            options=_cheapest_first(schedule_only),
            order_id=order.order_id,
        )

    benchmark = min(q.price for q in quotes)
    cap = benchmark * (1 + ctx.settings.price_cap_pct / 100)
    declined: list[str] = []
    declined_prices: dict[str, float] = {}
    for _, q in score_quotes(quotes, order, ctx):
        if q.price > cap:
            continue
        if responses.responds(order.po_number, q.carrier_id) == "accept":
            capacity.take(q.carrier_id, q.ship_date)
            return RoundResult(order.po_number, BOOKED, q, benchmark, declined, order_id=order.order_id,
                               declined_prices=declined_prices)
        declined.append(q.carrier_id)
        declined_prices[q.carrier_id] = q.price

    return RoundResult(
        po_number=order.po_number,
        outcome=NEEDS_YOU,
        quote=None,
        benchmark=benchmark,
        declined=declined,
        reason_code=NO_CARRIER_UNDER_CAP,
        options=_cheapest_first(quotes),
        order_id=order.order_id,
        declined_prices=declined_prices,
    )


def book_round(orders: list[Order], ctx: Context, capacity: Capacity, responses: Responses) -> list[RoundResult]:
    """Book a round of orders hardest first (fewest eligible carriers, then due date, then PO) and return each result."""
    counts = {id(o): len(eligible_quotes(o, ctx, capacity)[0]) for o in orders}
    ordered = sorted(orders, key=lambda o: (counts[id(o)], o.due_date, o.po_number))
    return [_book_one(order, ctx, capacity, responses) for order in ordered]
