"""The recovery loop (design §7): bring orders in, check and fix them, book them, and queue only what needs a person.

Orders the tool handles are silent: they only get timeline events. The one thing that asks for
attention is an order set to NEEDS_YOU (design §1.1).
"""
from __future__ import annotations

import copy
import traceback
from dataclasses import asdict
from datetime import date, datetime
from typing import Protocol

from freight_desk import rules
from freight_desk.carriers import NO_CAPACITY, NO_CARRIER, NO_CARRIER_UNDER_CAP, Responses, RoundResult, book_round, eligible_quotes, first_offer
from freight_desk.cleanup import clean_order
from freight_desk.intake import REQUIRED_COLUMNS, parse_field, parse_weight
from freight_desk.models import BOOKED, CANCELLED, DROPPED, HELD, NEEDS_YOU, NEW, READY, Fix, Order, Quote
from freight_desk.pricing import DEADLINE_UNREACHABLE, SCHOOL_CLOSED, needs_liftgate, quote
from freight_desk.reference import Reference
from freight_desk.rules import address, dates_rules, duplicates, weight
from freight_desk.rules.address import ADDR_NEW_DESTINATION, ADDR_ZIP_WRONG, ADDRESS_FIELDS
from freight_desk.rules.runner import run_order_checks
from freight_desk.settings import Settings
from freight_desk.store import Store

# A coordinator undid an automatic fix (written by the undo action, Task 11).
FIX_UNDONE = "FIX_UNDONE"
# A rule raised an error while checking the order; the order is set aside so the others keep moving.
CHECK_FAILED = "CHECK_FAILED"
# Pricing raised an error (e.g. a ZIP or product the price tables don't have); the order is set aside.
UNPRICEABLE = "UNPRICEABLE"

# The one line a person reads for each "Needs you" reason. A raw code is never shown to anyone.
REASON_TEXT = {
    "CUSTOMER_UNKNOWN": "Unknown customer: this customer number isn't in the customer list",
    "ADDR_MISSING_FIELD": "Address incomplete: part of the delivery address is blank",
    "ADDR_CITY_MISSPELLED": "City doesn't match the ZIP code",
    "ADDR_ZIP_WRONG": "ZIP doesn't match: the ZIP code doesn't fit the city and state",
    "ADDR_STREET_MISSPELLED": "Street not recognized: it isn't one of this customer's known addresses",
    "ADDR_NEW_DESTINATION": "New destination: this customer has never shipped here",
    "SKU_UNKNOWN": "Unknown product, can't check weight or class",
    "WEIGHT_MISSING": "No weight: it is blank and can't be worked out",
    "PALLETS_MISSING": "No pallet count, and the weight doesn't show how many pallets",
    "WEIGHT_DECIMAL": "Weight looks mistyped (a misplaced decimal point)",
    "WEIGHT_UNITS": "Weight looks like it was entered in kilograms",
    "WEIGHT_PALLET_MISMATCH": "Weight and pallets disagree",
    "TOO_BIG_FOR_LTL": "Too big for a shared truck, book a full truck by hand",
    "SHIP_DATE_MISSING": "No ship date",
    "SHIP_DATE_PAST": "Ship date is in the past",
    "DUE_DATE_MISSING": "No due date",
    "DATES_BACKWARDS": "Due date before ship date",
    "DUPLICATE_PO": "Duplicate PO number, contents differ",
    "NO_CARRIER": "No carrier can take this order",
    "NO_CARRIER_UNDER_CAP": "No carrier under the price cap: every carrier within it declined",
    "SCHOOL_CLOSED": "School closed: it can't arrive before the due date",
    "DEADLINE_UNREACHABLE": "Can't make the date: no carrier delivers by the due date",
    "COULD_NOT_SETTLE": "Couldn't settle: the fixes kept changing the order",
    FIX_UNDONE: "Automatic fix undone: choose which value is right",
    CHECK_FAILED: "Couldn't finish checking this order",
    UNPRICEABLE: "Can't be priced: part of this order isn't in the price tables",
}
GENERIC_REASON = "This order needs a look before it can ship"

# Timeline event kinds the engine writes.
ARRIVED = "ARRIVED"
CLEANED = "CLEANED"
FIX = "FIX"
PRICED = "PRICED"
OFFERED = "OFFERED"
DECLINED = "DECLINED"
DECISION = "DECISION"
UNBOOKED = "UNBOOKED"
# DROPPED, BOOKED, NEEDS_YOU, HELD and CANCELLED events reuse the status names from models.

# Option labels for reasons that are priced both ways.
AS_ORDERED = "As ordered"
SUGGESTED_ADDRESS = "Suggested address"
PRICED_BOTH_WAYS = (ADDR_NEW_DESTINATION, ADDR_ZIP_WRONG)

# How order fields are named in timeline messages.
FIELD_LABELS = {
    "weight_lb": "weight",
    "pallets": "pallets",
    "sku": "product",
    "customer_id": "customer",
    "street": "street",
    "city": "city",
    "zip": "ZIP",
    "address": "address",
    "ship_date": "ship date",
    "due_date": "due date",
    "status": "status",
    "state": "state",
    "school_name": "school name",
    "order_value_usd": "order value",
    "arrival_time": "arrival time",
}

# What a coordinator is told when an edited value can't be read.
EDIT_HINTS = {
    "pallets": "Pallets must be a whole number, like 3",
    "weight_lb": "Weight must be a number of pounds, like 1,800",
    "order_value_usd": "Order value must be a dollar amount, like 2400 or $2,400",
    "ship_date": "The ship date must be a date, like 2026-08-03 or 8/3/2026",
    "due_date": "The due date must be a date, like 2026-08-20 or 8/20/2026",
}

# Which confirmations an edit takes back: changing a field re-opens the problems about that part of the order.
CONFIRMATION_FAMILIES = (
    (
        {"street", "city", "state", "zip", "customer_id"},
        {address.CUSTOMER_UNKNOWN, address.ADDR_MISSING_FIELD, address.ADDR_CITY_MISSPELLED,
         address.ADDR_ZIP_WRONG, address.ADDR_STREET_MISSPELLED, address.ADDR_NEW_DESTINATION},
    ),
    (
        {"weight_lb", "pallets", "sku"},
        {weight.SKU_UNKNOWN, weight.WEIGHT_MISSING, weight.PALLETS_MISSING, weight.WEIGHT_DECIMAL,
         weight.WEIGHT_UNITS, weight.WEIGHT_PALLET_MISMATCH, weight.TOO_BIG_FOR_LTL},
    ),
    (
        {"ship_date", "due_date"},
        {dates_rules.SHIP_DATE_MISSING, dates_rules.SHIP_DATE_PAST, dates_rules.DUE_DATE_MISSING,
         dates_rules.DATES_BACKWARDS},
    ),
)

# Problems a coordinator may OK as entered: every code the order checks can raise (COULD_NOT_SETTLE aside).
CONFIRMABLE = set().union(*(family for _, family in CONFIRMATION_FAMILIES)) | {duplicates.DUPLICATE_PO}

# Booking reasons where picking a carrier by hand is the answer; anything else means the details need fixing first.
CARRIER_CHOICE_REASONS = {NO_CARRIER_UNDER_CAP, NO_CARRIER, SCHOOL_CLOSED, DEADLINE_UNREACHABLE}

# Statuses no coordinator action can change.
CLOSED = {CANCELLED: "This order is cancelled", DROPPED: "This order was dropped as an identical copy"}


class Clock(Protocol):
    today: date

    def now(self) -> datetime:
        """Return the current (simulated) time."""


def reason_text(code: str | None) -> str:
    """Return the plain-English line for a "Needs you" reason, never the code itself."""
    return REASON_TEXT.get(code or "", GENERIC_REASON)


def _is_blank(value: object) -> bool:
    """True for a missing value: blank, zero or less (a weight or pallet count), or an address with a blank part."""
    if isinstance(value, dict):
        return any(value.get(name) in (None, "") for name in ADDRESS_FIELDS)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value <= 0
    return value is None or value == ""


def _show(value: object) -> str:
    """Write a field value for a person: blank, a date, a whole-number weight or a one-line address."""
    if value is None or value == "":
        return "(blank)"
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else f"{value:.2f}".rstrip("0")
    if isinstance(value, dict) and all(name in value for name in ADDRESS_FIELDS):
        return f"{value['street']}, {value['city']}, {value['state']} {value['zip']}"
    return str(value)


def _money(amount: float) -> str:
    """Write a dollar amount, e.g. 330.3 → '$330.30'."""
    return f"${amount:,.2f}"


def _entered_text(order: Order) -> dict[str, str]:
    """Return the order's fields as the text a person would have typed, for orders built without intake."""
    text = {}
    for name in REQUIRED_COLUMNS:
        value = getattr(order, name)
        if value is None:
            text[name] = ""
        elif isinstance(value, date):
            text[name] = value.isoformat()
        else:
            text[name] = str(value)
    return text


class Engine:
    """Runs orders through clean-up, the order checks, pricing and booking, writing everything to the store."""

    def __init__(self, ref: Reference, settings: Settings, store: Store, responses: Responses, clock: Clock) -> None:
        """Keep the reference data, settings, store, carrier responses and clock the loop works with."""
        self.ref = ref
        self.settings = settings
        self.store = store
        self.responses = responses
        self.clock = clock

    # ---------------------------------------------------------------- bringing orders in

    def ingest(self, orders: list[Order]) -> None:
        """Clean each order's text, give it an order_id, save it as NEW and log its arrival."""
        now = self.clock.now()
        for incoming in orders:
            order = copy.deepcopy(incoming)  # the caller's object is never changed
            if not order.entered:
                order.entered = _entered_text(order)
            notes = clean_order(order)
            order.status = NEW
            order.order_id = self.store.next_order_id(order.po_number)
            self.store.save_order(order)
            self.store.add_event(
                order.order_id, now, ARRIVED, f"Order arrived: PO {order.po_number} for {order.school_name}"
            )
            if notes:
                self.store.add_event(order.order_id, now, CLEANED, "Text cleaned: " + "; ".join(notes),
                                     {"notes": notes})

    # ---------------------------------------------------------------- one tick of the loop

    def tick(self) -> dict:
        """Check every NEW order, book every READY one in a single hardest-first round, and count the results."""
        now = self.clock.now()
        counts = {"processed": 0, "booked": 0, "needs_you": 0}
        for order in self.store.orders(NEW):
            counts["processed"] += 1
            if self._check_one(order, now) == NEEDS_YOU:
                counts["needs_you"] += 1
        booked, queued = self._book_ready(self.store.orders(READY), now)
        counts["booked"] += booked
        counts["needs_you"] += queued
        return counts

    def _check_one(self, order: Order, now: datetime) -> str:
        """Run the order checks on one NEW order, save and log the outcome, and return its new status."""
        try:
            outcome = run_order_checks(order, self._context(order))
        except Exception:  # one broken order must never stop the rest of the tick
            order = self.store.get_order(order.order_id)  # drop any half-applied change
            self._to_needs_you(order, CHECK_FAILED, "The order checks stopped partway through this order",
                               detail=traceback.format_exc())
            return NEEDS_YOU
        if order.status != DROPPED and not outcome.unresolved:
            order.status = READY
            self._clear_queue_fields(order)
        self.store.save_order(order)
        self._log_fixes(order, outcome.fixes, now)
        if order.status == DROPPED:
            self.store.add_event(order.order_id, now, DROPPED,
                                 "Dropped: an identical copy of an earlier order with this PO number")
        elif outcome.unresolved:
            first, *rest = outcome.unresolved
            suggestion = outcome.suggestion
            if suggestion is not None and suggestion.code != first.code:
                suggestion = None  # a suggestion for a different problem would answer the wrong question
            self._to_needs_you(order, first.code, first.message, [f.message for f in rest], suggestion)
        return order.status

    def _book_ready(self, orders: list[Order], now: datetime) -> tuple[int, int]:
        """Book READY orders in one hardest-first round (unpriceable ones go to "Needs you"); return (booked, queued)."""
        booked = queued = 0
        ready = []
        for order in orders:
            problem = self._pricing_problem(order)
            if problem is None:
                ready.append(order)
            else:
                line, detail = problem
                self._to_needs_you(order, UNPRICEABLE, line, options=[], detail=detail)
                queued += 1
        if not ready:
            return booked, queued
        by_id = {order.order_id: order for order in ready}
        for result in book_round(ready, self._context(), self.store, self.responses):
            order = by_id[result.order_id]
            if result.outcome == BOOKED:
                self._book(order, result, self._weight_was_fixed(order.order_id), now)
                booked += 1
            else:
                self._queue_unbooked(order, result, now)
                queued += 1
        return booked, queued

    def _weight_was_fixed(self, order_id: str) -> bool:
        """Tell whether the order's weight carries an automatic fix that hasn't been undone."""
        return any(fix["field"] == "weight_lb" for fix in self.store.fixes(order_id, include_undone=False))

    def _pricing_problem(self, order: Order) -> tuple[str, str] | None:
        """Try pricing the order; return a plain line and the error's traceback when it can't be priced, else None."""
        try:
            eligible_quotes(order, self._context(), self.store)
        except ValueError:  # booking prices every READY order, so one unpriceable order would stop them all
            return self._unpriceable_line(order), traceback.format_exc()
        return None

    def _unpriceable_line(self, order: Order) -> str:
        """Say in plain English which part of the order the reference data can't price."""
        if order.zip not in self.ref.zips:
            return "This address can't be priced: the ZIP isn't in the ZIP table"
        if order.sku not in self.ref.products:
            return "This product can't be priced: it isn't in the product list"
        if order.weight_lb is None:
            return "This order can't be priced without a weight"
        if order.ship_date is None or order.due_date is None:
            return "This order can't be priced without a ship date and a due date"
        return "This order couldn't be priced"

    # ---------------------------------------------------------------- the order checks

    def _context(self, order: Order | None = None) -> rules.Context:
        """Build the rules' context; for an order, "existing" is the earlier live (not dropped or cancelled) order with its PO."""

        def existing(po_number: str) -> Order | None:
            """Return the oldest order with this PO that arrived before the one being checked and isn't dropped or cancelled."""
            if order is None:
                return None
            for other in self.store.orders_with_po(po_number):
                if other.order_id == order.order_id:
                    return None  # only orders that arrived earlier count, never the order itself
                if other.status not in (DROPPED, CANCELLED):
                    return other
            return None

        return rules.Context(ref=self.ref, settings=self.settings, today=self.clock.today, existing=existing)

    def _log_fixes(self, order: Order, fixes: list[Fix], now: datetime) -> None:
        """Record each automatic fix and put it on the order's timeline with before → after and its evidence."""
        for fix in fixes:
            self.store.add_fix(order.order_id, now, fix)
            label = FIELD_LABELS.get(fix.field, fix.field)
            self.store.add_event(
                order.order_id, now, FIX,
                f"Fixed the {label}: {_show(fix.before)} → {_show(fix.after)}",
                {"code": fix.code, "field": fix.field, "before": fix.before, "after": fix.after,
                 "evidence": list(fix.evidence)},
            )

    @staticmethod
    def _clear_queue_fields(order: Order) -> None:
        """Wipe an earlier "Needs you" reason so a READY or BOOKED order carries nothing stale."""
        order.reason_code = None
        order.reason_text = ""
        order.evidence = []
        order.suggestion = None
        order.options = []

    # ---------------------------------------------------------------- the "Needs you" queue

    def _to_needs_you(
        self,
        order: Order,
        code: str,
        text: str,
        evidence: list[str] | None = None,
        suggestion: Fix | None = None,
        options: list[dict] | None = None,
        detail: str | None = None,
    ) -> None:
        """Set the order aside for the coordinator with a plain reason, evidence lines, a suggestion and priced options.

        detail is technical text (e.g. an error) kept in the event data for debugging, never shown as the reason.
        """
        order.status = NEEDS_YOU
        order.reason_code = code
        order.reason_text = reason_text(code)
        order.evidence = [text, *(evidence or [])]
        order.suggestion = asdict(suggestion) if suggestion is not None else None
        if options is None:
            options = []
            if code in PRICED_BOTH_WAYS:
                try:
                    options = self._priced_both_ways(order, suggestion)
                except ValueError:  # the order still reaches the queue, just without prices
                    detail = "\n".join(filter(None, [detail, traceback.format_exc()]))
        order.options = options
        self.store.save_order(order)
        data = {"reason_code": code, "evidence": order.evidence}
        if detail is not None:
            data["detail"] = detail
        self.store.add_event(order.order_id, self.clock.now(), NEEDS_YOU, f"Needs you: {order.reason_text}", data)

    def _priced_both_ways(self, order: Order, suggestion: Fix | None) -> list[dict]:
        """Return the cheapest option as ordered and, when there is a suggestion, with it applied."""
        options = [self._likely_option(order, AS_ORDERED)]
        if suggestion is not None:
            changed = copy.deepcopy(order)
            rules.apply_fix(changed, suggestion)
            options.append(self._likely_option(changed, SUGGESTED_ADDRESS))
        return options

    def _likely_option(self, order: Order, label: str) -> dict:
        """Price the order the way booking will book it and return that as an option, or an unpriced one.

        Booking offers the best-scored carrier under the cap first (price, on-time record, lane experience),
        not always the cheapest, so the price shown is that carrier's: the price the coordinator will see booked.
        A carrier that already declined this order is left out, as booking would skip past it.
        """
        try:
            quotes, _ = eligible_quotes(order, self._context(), self.store)
        except ValueError:
            quotes = []  # e.g. a ZIP that isn't in the table can't be measured, so it can't be priced
        if not quotes:
            return {
                "label": label, "carrier_id": None, "carrier_name": None, "price": None, "breakdown": {},
                "transit_days": None, "ship_date": None, "delivery_date": None, "workable": False,
                "above_cap": False, "note": "No carrier can take it this way",
            }
        cheapest = min(quotes, key=lambda q: (q.price, q.carrier_id))
        likely = first_offer(quotes, order, self._context(), self._declined_carriers(order.order_id)) or cheapest
        option = self._option(likely, label)
        if likely is not cheapest and likely.price != cheapest.price:
            option["note"] = (f"{self._carrier_name(likely.carrier_id)} is offered first for its on-time record and route experience; "
                              f"the cheapest is {self._carrier_name(cheapest.carrier_id)} at {_money(cheapest.price)}")
        return option

    def _option(self, q: Quote, label: str | None = None, cap: float | None = None) -> dict:
        """Turn a quote into a JSON-safe option the coordinator can pick (dates as ISO text)."""
        return {
            "label": label or self._carrier_name(q.carrier_id),
            "carrier_id": q.carrier_id,
            "carrier_name": self._carrier_name(q.carrier_id),
            "price": q.price,
            "breakdown": dict(q.breakdown),
            "transit_days": q.transit_days,
            "ship_date": q.ship_date.isoformat(),
            "delivery_date": q.delivery_date.isoformat(),
            "workable": q.workable,
            "above_cap": cap is not None and q.price > cap,
            "note": reason_text(q.problem) if q.problem else "",
        }

    def _carrier_name(self, carrier_id: str) -> str:
        """Return a carrier's name from the reference data (its ID if it is not there)."""
        return next((c.name for c in self.ref.carriers if c.carrier_id == carrier_id), carrier_id)

    # ---------------------------------------------------------------- booking

    def _cap(self, benchmark: float | None) -> float | None:
        """Return the most the tool may pay: the benchmark plus the price cap percentage."""
        return None if benchmark is None else benchmark * (1 + self.settings.price_cap_pct / 100)

    def _book(self, order: Order, result: RoundResult, weight_was_fixed: bool, now: datetime) -> None:
        """Write a booking onto the order and the store, with its pricing, offers and booking on the timeline."""
        q = result.quote
        planned_ship = order.ship_date
        order.carrier_id = q.carrier_id
        order.price = q.price
        order.benchmark = result.benchmark
        order.delivery_date = q.delivery_date
        order.ship_date = q.ship_date  # may be later than planned, so it arrives after a closure
        moved = planned_ship is not None and q.ship_date != planned_ship
        order.requested_ship_date = planned_ship if moved else None  # put back if the booking is cancelled
        order.entered_price = self._entered_price(order) if weight_was_fixed else None
        order.status = BOOKED
        self._clear_queue_fields(order)
        self.store.save_order(order)
        self.store.add_booking(order.order_id, q, result.benchmark, order.entered_price, now)

        self._log_offers(order, result, now)
        self.store.add_event(order.order_id, now, OFFERED, f"Offered to {self._carrier_name(q.carrier_id)}",
                             {"carrier_id": q.carrier_id, "price": q.price})
        message = (
            f"Booked with {self._carrier_name(q.carrier_id)} for {_money(q.price)}: "
            f"ships {q.ship_date.isoformat()}, arrives {q.delivery_date.isoformat()}"
        )
        if planned_ship is not None and q.ship_date != planned_ship:
            message += f" (ship date moved from {planned_ship.isoformat()} so it arrives after the school reopens)"
        self.store.add_event(order.order_id, now, BOOKED, message,
                             {"carrier_id": q.carrier_id, "price": q.price, "benchmark": result.benchmark,
                              "entered_price": order.entered_price})

    def _log_offers(self, order: Order, result: RoundResult, now: datetime) -> None:
        """Log the benchmark and cap, then an offer and a decline for each carrier that said no."""
        if result.benchmark is not None:
            message = (
                f"Priced on the corrected data: cheapest eligible carrier {_money(result.benchmark)}, "
                f"price cap {_money(self._cap(result.benchmark))}"
            )
            if order.entered_price is not None:
                message += f"; with the weight as entered it would have been {_money(order.entered_price)}"
            self.store.add_event(order.order_id, now, PRICED, message,
                                 {"benchmark": result.benchmark, "cap": self._cap(result.benchmark),
                                  "entered_price": order.entered_price})
        for carrier_id in result.declined:
            name = self._carrier_name(carrier_id)
            offer = {"carrier_id": carrier_id}
            if carrier_id in result.declined_prices:
                offer["price"] = result.declined_prices[carrier_id]
            self.store.add_event(order.order_id, now, OFFERED, f"Offered to {name}", offer)
            self.store.add_event(order.order_id, now, DECLINED, f"{name} declined", {"carrier_id": carrier_id})

    def _entered_price(self, order: Order) -> float | None:
        """Price the corrected order at the weight as entered (cheapest carrier), when that weight is above zero.

        A what-if, not a booking: carriers are screened as for booking except for their maximum weight
        (a mistyped weight can be heavier than any carrier takes) and capacity (nothing is reserved).
        """
        entered = parse_weight(order.entered.get("weight_lb", ""))
        if entered is None or entered <= 0:
            return None
        ctx = self._context()
        liftgate = needs_liftgate(order, self.ref)
        prices = []
        for carrier in self.ref.carriers:
            if carrier.blocked or order.state not in carrier.states_served:
                continue
            if liftgate and not carrier.liftgate_available:
                continue
            try:
                q = quote(order, carrier, ctx, weight_lb=entered)
            except ValueError:
                continue  # a what-if price is never worth failing a booking over
            if carrier.insurance_expires >= q.ship_date and q.workable:
                prices.append(q.price)
        return min(prices) if prices else None

    def _queue_unbooked(self, order: Order, result: RoundResult, now: datetime) -> None:
        """Send an order booking couldn't place to "Needs you", with its declines logged and every option priced."""
        order.entered_price = None  # only a booked order has a "price error caught"
        self._log_offers(order, result, now)
        cap = self._cap(result.benchmark)
        options = [self._option(q, cap=cap) for q in result.options]
        first, *rest = self._booking_evidence(order, result)
        self._to_needs_you(order, result.reason_code, first, rest, None, options)

    def _booking_evidence(self, order: Order, result: RoundResult) -> list[str]:
        """Explain in plain lines why booking could not place the order."""
        names = [self._carrier_name(c) for c in result.declined]
        fastest = min(result.options, key=lambda q: (q.delivery_date, q.price), default=None)
        due = order.due_date.isoformat() if order.due_date else "(blank)"
        if result.reason_code == "NO_CARRIER_UNDER_CAP":
            return [
                f"Cheapest eligible price {_money(result.benchmark)}; the cap is {_money(self._cap(result.benchmark))} "
                f"(+{self.settings.price_cap_pct:g}%)",
                "Declined: " + (", ".join(names) if names else "none"),
            ]
        if result.reason_code == "SCHOOL_CLOSED":
            lines = []
            ship_to = self.ref.find_ship_to(order.customer_id, order.street, order.zip)
            if ship_to is not None and ship_to.closed_from and ship_to.closed_to:
                lines.append(f"School closed {ship_to.closed_from.isoformat()} to {ship_to.closed_to.isoformat()}, "
                             f"order due {due}")
            if fastest is not None:
                lines.append(f"Earliest arrival {fastest.delivery_date.isoformat()} with "
                             f"{self._carrier_name(fastest.carrier_id)}")
            return lines or [f"School closed, order due {due}"]
        if result.reason_code == "DEADLINE_UNREACHABLE" and fastest is not None:
            return [f"Order due {due}; the fastest carrier, {self._carrier_name(fastest.carrier_id)}, "
                    f"arrives {fastest.delivery_date.isoformat()}"]
        try:
            _, excluded = eligible_quotes(order, self._context(), self.store)
        except ValueError:
            excluded = {}
        lines = [f"{self._carrier_name(c)}: {reason_text(r) if r in REASON_TEXT else r}" for c, r in excluded.items()]
        return lines or ["No carrier passes the limits for this order"]

    # ---------------------------------------------------------------- the coordinator's actions (design §8)

    def accept_suggestion(self, order_id: str) -> None:
        """Apply the order's suggested fix as the coordinator approved it and send the order back through the loop."""
        order = self._open(order_id)
        if not order.suggestion:
            raise ValueError("This order has no suggested fix")
        fix = Fix(**order.suggestion)
        label = FIELD_LABELS.get(fix.field, fix.field)
        self._decide(order, "accept_suggestion",
                     f"Used the suggested {label}: {_show(fix.before)} → {_show(fix.after)}",
                     {"code": fix.code, "field": fix.field, "before": fix.before, "after": fix.after})
        self._unbook_for_change(order)
        rules.apply_fix(order, fix)
        order.suggestion = None
        self._reprocess(order)

    def confirm(self, order_id: str, code: str) -> None:
        """OK the order as entered for one problem code (e.g. a new destination) and send it back through the loop."""
        order = self._open(order_id)
        if code not in CONFIRMABLE:
            raise ValueError("That can't be OK'd as entered: only a problem the order checks found can be")
        undone = order.suggestion if order.reason_code == FIX_UNDONE else None
        if undone and undone["code"] == code and _is_blank(undone["before"]):
            label = FIELD_LABELS.get(undone["field"], undone["field"])
            raise ValueError(f"A blank or zero {label} can't be kept: use the fixed {label} or edit it")
        self._decide(order, "confirm", f"OK as entered: {reason_text(code)}", {"code": code})
        order.confirmed.add(code)
        self._reprocess(order)

    def edit_field(self, order_id: str, field: str, raw: str) -> None:
        """Set one field from typed text, read exactly as intake reads it, and send the order back through the loop."""
        order = self._open(order_id)
        if field == "po_number":
            raise ValueError("The PO number can't be changed: cancel this order and bring it in again")
        value = parse_field(field, raw)  # an unknown field raises ValueError
        label = FIELD_LABELS.get(field, field)
        if value is None or value == "":
            raise ValueError(EDIT_HINTS.get(field, f"The {label} can't be blank"))
        self._unbook_for_change(order)  # first, so putting back the booking's ship date can't undo the edit
        before = getattr(order, field)
        setattr(order, field, value)
        clean_order(order)  # the same clean-up an arriving order gets
        after = getattr(order, field)
        reopened = sorted(code for fields, family in CONFIRMATION_FAMILIES if field in fields
                          for code in family & order.confirmed)
        detail = f"Changed the {label}: {_show(before)} → {_show(after)}"
        if reopened:
            detail += "; earlier OKs for this part of the order no longer apply"
        self._decide(order, "edit_field", detail,
                     {"field": field, "before": before, "after": after, "reopened": reopened})
        order.confirmed -= set(reopened)
        self._reprocess(order)

    def choose_carrier(self, order_id: str, carrier_id: str) -> None:
        """Book the order with the carrier the coordinator picked, at its current price even above the cap; a full carrier raises ValueError."""
        order = self._open(order_id)
        if order.status == BOOKED:
            raise ValueError("This order is already booked")
        if order.status != NEEDS_YOU or order.reason_code not in CARRIER_CHOICE_REASONS:
            raise ValueError(f"Fix the order's details first: {reason_text(order.reason_code)}")
        carrier = next((c for c in self.ref.carriers if c.carrier_id == carrier_id), None)
        if carrier is None:
            raise ValueError(f"There is no carrier {carrier_id}")
        name = self._carrier_name(carrier_id)
        ctx = self._context()
        try:
            eligible, excluded = eligible_quotes(order, ctx, self.store)
            q = quote(order, carrier, ctx)
        except ValueError as exc:
            raise ValueError(self._unpriceable_line(order)) from exc
        reason = excluded.get(carrier_id)
        if reason == NO_CAPACITY:
            raise ValueError(f"Carrier full: {name} has no slots left on {q.ship_date.isoformat()}")
        if reason is not None and reason != q.problem:  # only a late schedule is the coordinator's call to accept
            raise ValueError(f"{name} can't take this order: {reason}")

        benchmark = min((e.price for e in eligible), default=None)
        cap = self._cap(benchmark)
        detail = f"Chose {name} at {_money(q.price)}"
        data = {"carrier_id": carrier_id, "price": q.price, "benchmark": benchmark, "cap": cap}
        if cap is not None and q.price > cap:
            over = round(q.price - cap, 2)
            detail += f", over the price cap by {_money(over)}"
            data["over_cap"] = over
        if not q.workable:
            due = order.due_date.isoformat() if order.due_date else "(blank)"
            detail += f"; it arrives {q.delivery_date.isoformat()}, after the due date {due}"
        self._decide(order, "choose_carrier", detail, data)
        self.store.take(carrier_id, q.ship_date)
        result = RoundResult(order.po_number, BOOKED, q, benchmark, order_id=order.order_id)
        self._book(order, result, self._weight_was_fixed(order.order_id), self.clock.now())

    def hold(self, order_id: str) -> None:
        """Put the order on hold so the loop leaves it alone (a booking is cancelled and its slot given back)."""
        order = self._open(order_id)
        if order.status == HELD:
            raise ValueError("This order is already on hold")
        now = self.clock.now()
        self._decide(order, "hold", "Put the order on hold")
        if order.status == BOOKED:
            self._unbook(order, now)
        order.status = HELD
        self.store.save_order(order)
        self.store.add_event(order.order_id, now, HELD, "On hold")

    def release(self, order_id: str) -> None:
        """Take the order off hold and send it back through the loop."""
        order = self._open(order_id)
        if order.status != HELD:
            raise ValueError("This order isn't on hold")
        self._decide(order, "release", "Took the order off hold")
        self._reprocess(order)

    def cancel(self, order_id: str) -> None:
        """Cancel the order for good, cancelling its booking and giving the carrier's slot back."""
        order = self._open(order_id)
        now = self.clock.now()
        self._decide(order, "cancel", "Cancelled the order")
        if order.status == BOOKED:
            self._unbook(order, now)
        order.status = CANCELLED
        self.store.save_order(order)
        self.store.add_event(order.order_id, now, CANCELLED, "Cancelled")

    def undo_fix(self, order_id: str, fix_id: int) -> None:
        """Put back the value an automatic fix replaced, block that fix for this order and queue it showing both values."""
        order = self._open(order_id)
        fix = next((f for f in self.store.fixes(order_id) if f["id"] == fix_id), None)
        if fix is None:
            raise ValueError("This order has no such automatic fix")
        if fix["undone"]:
            raise ValueError("This fix has already been undone")
        now = self.clock.now()
        field, before, after = fix["field"], fix["before"], fix["after"]
        if self._field_value(order, field) != after:
            raise ValueError("This field was changed after the fix — edit it instead")
        label = FIELD_LABELS.get(field, field)
        self._decide(order, "undo_fix",
                     f"Undid the automatic fix to the {label}: back to {_show(before)} from {_show(after)}",
                     {"fix_id": fix_id, "code": fix["code"], "field": field, "before": before, "after": after})
        if order.status == BOOKED:
            self._unbook(order, now)
        undone = Fix(fix["code"], field, after, before, list(fix["evidence"]))
        rules.apply_fix(order, undone)  # writes the old value back (all four parts for an address)
        order.blocked_fixes.add(fix["code"])
        self.store.mark_fix_undone(fix_id)
        offer_again = Fix(fix["code"], field, before, after, list(fix["evidence"]))
        self._to_needs_you(order, FIX_UNDONE, f"The automatic fix to the {label} was undone",
                           [f"Before the fix: {_show(before)}", f"The fix had changed it to: {_show(after)}"],
                           offer_again)

    @staticmethod
    def _field_value(order: Order, field: str) -> object:
        """Return the order's own value for a fix's field: all four parts for an address, the pre-booking ship date."""
        if field == "address":
            return {name: getattr(order, name) for name in ADDRESS_FIELDS}
        if field == "ship_date" and order.requested_ship_date is not None:
            return order.requested_ship_date  # a closure moved ship_date at booking; this is what the fix set
        return getattr(order, field)

    def options_for(self, order_id: str) -> list[dict]:
        """Return the choices that fit the order, recommended first, each {"label", "action", "args"} (+ "primary")."""
        order = self.store.get_order(order_id)
        if order is None:
            raise KeyError(f"No order {order_id}")
        if order.status in CLOSED:
            return []
        choices, declined = [], []
        if order.status == HELD:
            choices.append(_choice("Release", "release"))
        elif order.status == NEEDS_YOU:
            choices, declined = self._queue_choices(order)
        choices = choices + declined + [_choice("Edit a field…", "edit_field")]
        if order.status != HELD:
            choices.append(_choice("Hold", "hold"))
        choices.append(_choice("Cancel", "cancel"))
        if order.status in (NEEDS_YOU, HELD):
            # A carrier that already said no is never the recommended choice.
            next(c for c in choices if not any(c is d for d in declined))["primary"] = True
        return choices

    def _queue_choices(self, order: Order) -> tuple[list[dict], list[dict]]:
        """Return a "Needs you" reason's choices, recommended first, and separately the carriers that declined it."""
        code, suggestion = order.reason_code, order.suggestion
        if code == FIX_UNDONE and suggestion:
            label = FIELD_LABELS.get(suggestion["field"], suggestion["field"])
            use = _choice(f"Use the fixed {label}, {_show(suggestion['after'])}", "accept_suggestion")
            if not _is_blank(suggestion["before"]):
                keep = _choice(f"Keep the {label} as {_show(suggestion['before'])}", "confirm", code=suggestion["code"])
                return [keep, use], []
            # The fix filled a blank (or a zero): that value can't be kept, so only the fixed value is offered,
            # or just Edit (always offered) when there is no fixed value either.
            return ([use] if not _is_blank(suggestion["after"]) else []), []
        if code == duplicates.DUPLICATE_PO:
            return [_choice("Book as a separate order", "confirm", code=code)], []
        prices = {o.get("label"): o.get("price") for o in order.options}
        if code == ADDR_NEW_DESTINATION:
            choices = [_choice(_priced("Book as ordered", prices.get(AS_ORDERED)), "confirm", code=code)]
            if suggestion:
                label = _priced("Use suggested address", prices.get(SUGGESTED_ADDRESS))
                choices.append(_choice(label, "accept_suggestion"))
            return choices, []
        choices = [_choice("Use suggested fix", "accept_suggestion")] if suggestion else []
        if code == ADDR_ZIP_WRONG:
            if prices.get(AS_ORDERED) is not None:
                choices.append(_choice(_priced("Book as ordered", prices[AS_ORDERED]), "confirm", code=code))
            return choices, []
        said_no = self._declined_carriers(order.order_id)
        declined = []
        for option in order.options:
            if option.get("carrier_id") and option.get("price") is not None:
                label = f"Book {option['carrier_name']} {_money(option['price'])}"
                if option["carrier_id"] in said_no:
                    label += " (declined earlier)"
                choice = _choice(label, "choose_carrier", carrier_id=option["carrier_id"])
                if option.get("above_cap"):
                    choice["above_cap"] = True  # the GUI asks "are you sure?" before booking above the cap
                (declined if option["carrier_id"] in said_no else choices).append(choice)
        return choices, declined

    def _declined_carriers(self, order_id: str) -> set[str]:
        """Return the carriers that declined this order, read from its DECLINED timeline events."""
        return {e["data"]["carrier_id"] for e in self.store.events(order_id)
                if e["kind"] == DECLINED and e["data"] and e["data"].get("carrier_id")}

    def _open(self, order_id: str) -> Order:
        """Load an order a coordinator may act on; an unknown order raises KeyError, a cancelled or dropped one ValueError."""
        order = self.store.get_order(order_id)
        if order is None:
            raise KeyError(f"No order {order_id}")
        if order.status in CLOSED:
            raise ValueError(CLOSED[order.status])
        return order

    def _decide(self, order: Order, action: str, detail: str, data: dict | None = None) -> None:
        """Record who did what to the order and why, as a decision row and a DECISION event."""
        who = self.settings.coordinator_name
        now = self.clock.now()
        self.store.add_decision(order.order_id, now, who, action, detail)
        self.store.add_event(order.order_id, now, DECISION, f"{who}: {detail}",
                             {"action": action, "who": who, **(data or {})})

    def _reprocess(self, order: Order) -> None:
        """Send one order straight back through the checks and, if it passes, a booking round of its own."""
        now = self.clock.now()
        if order.status == BOOKED:
            self._unbook(order, now)  # the loop books it again on the new data
        order.status = NEW
        self.store.save_order(order)
        if self._check_one(order, now) == READY:
            self._book_ready([order], now)

    def _unbook_for_change(self, order: Order) -> None:
        """Cancel a booked order's booking before the coordinator changes its data (it is re-booked afterwards)."""
        if order.status == BOOKED:
            self._unbook(order, self.clock.now())
            order.status = NEW

    def _unbook(self, order: Order, now: datetime) -> None:
        """Cancel the order's booking, give the carrier's slot back and clear the booking from the order (caller saves)."""
        booking = next((b for b in self.store.bookings() if b["order_id"] == order.order_id), None)
        if booking is not None:
            self.store.remove_booking(order.order_id)
            self.store.give_back(booking["carrier_id"], booking["ship_date"])
            self.store.add_event(
                order.order_id, now, UNBOOKED,
                f"Booking with {self._carrier_name(booking['carrier_id'])} cancelled; "
                f"its slot on {booking['ship_date'].isoformat()} was given back",
                {"carrier_id": booking["carrier_id"], "ship_date": booking["ship_date"]},
            )
        order.carrier_id = None
        order.price = None
        order.benchmark = None
        order.delivery_date = None
        order.entered_price = None
        if order.requested_ship_date is not None:
            order.ship_date = order.requested_ship_date  # the closure move belonged to the booking
            order.requested_ship_date = None


def _choice(label: str, action: str, **args: str) -> dict:
    """Build one queue choice: the button text, the Engine method to call and its keyword arguments after order_id."""
    return {"label": label, "action": action, "args": args}


def _priced(label: str, price: float | None) -> str:
    """Add a price to a choice's label, e.g. "Book as ordered · $1,180.00" (left as is when it couldn't be priced)."""
    return label if price is None else f"{label} · {_money(price)}"
