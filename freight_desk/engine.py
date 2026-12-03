"""The recovery loop (design §7): bring orders in, check and fix them, book them, and queue only what needs a person.

Orders the tool handles are silent: they only get timeline events. The one thing that asks for
attention is an order set to NEEDS_YOU (design §1.1).
"""
from __future__ import annotations

import copy
from dataclasses import asdict
from datetime import date, datetime
from typing import Protocol

from freight_desk import rules
from freight_desk.carriers import NO_CARRIER, Responses, RoundResult, book_round, eligible_quotes
from freight_desk.cleanup import clean_order
from freight_desk.intake import REQUIRED_COLUMNS, parse_weight
from freight_desk.models import BOOKED, DROPPED, NEEDS_YOU, NEW, READY, Fix, Order, Quote
from freight_desk.pricing import needs_liftgate, quote
from freight_desk.reference import Reference
from freight_desk.rules.address import ADDR_NEW_DESTINATION, ADDR_ZIP_WRONG, ADDRESS_FIELDS
from freight_desk.rules.runner import run_order_checks
from freight_desk.settings import Settings
from freight_desk.store import Store

# A coordinator undid an automatic fix (written by the undo action, Task 11).
FIX_UNDONE = "FIX_UNDONE"
# A rule raised an error while checking the order; the order is set aside so the others keep moving.
CHECK_FAILED = "CHECK_FAILED"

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
    CHECK_FAILED: "Couldn't check this order: something in it doesn't fit the reference data",
}
GENERIC_REASON = "This order needs a look before it can ship"

# Timeline event kinds the engine writes.
ARRIVED = "ARRIVED"
CLEANED = "CLEANED"
FIX = "FIX"
PRICED = "PRICED"
OFFERED = "OFFERED"
DECLINED = "DECLINED"
# DROPPED, BOOKED and NEEDS_YOU events reuse the status names from models.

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
}


class Clock(Protocol):
    today: date

    def now(self) -> datetime:
        """Return the current (simulated) time."""


def reason_text(code: str | None) -> str:
    """Return the plain-English line for a "Needs you" reason, never the code itself."""
    return REASON_TEXT.get(code or "", GENERIC_REASON)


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
        weight_fixed: set[str] = set()  # order_ids whose weight was corrected in this tick

        for order in self.store.orders(NEW):
            counts["processed"] += 1
            try:
                outcome = run_order_checks(order, self._context(order))
            except Exception as exc:  # one broken order must never stop the rest of the tick
                order = self.store.get_order(order.order_id)  # drop any half-applied change
                self._to_needs_you(order, CHECK_FAILED, "The order checks stopped partway through this order",
                                   detail=repr(exc))
                counts["needs_you"] += 1
                continue
            if order.status != DROPPED and not outcome.unresolved:
                order.status = READY
                self._clear_queue_fields(order)
            self.store.save_order(order)
            self._log_fixes(order, outcome.fixes, now)
            if any(fix.field == "weight_lb" for fix in outcome.fixes):
                weight_fixed.add(order.order_id)
            if order.status == DROPPED:
                self.store.add_event(order.order_id, now, DROPPED,
                                     "Dropped: an identical copy of an earlier order with this PO number")
            elif outcome.unresolved:
                first, *rest = outcome.unresolved
                suggestion = outcome.suggestion
                if suggestion is not None and suggestion.code != first.code:
                    suggestion = None  # a suggestion for a different problem would answer the wrong question
                self._to_needs_you(order, first.code, first.message, [f.message for f in rest], suggestion)
                counts["needs_you"] += 1

        ready = []
        for order in self.store.orders(READY):
            problem = self._pricing_problem(order)
            if problem is None:
                ready.append(order)
            else:
                line, detail = problem
                self._to_needs_you(order, NO_CARRIER, line, options=[], detail=detail)
                counts["needs_you"] += 1
        if ready:
            by_id = {order.order_id: order for order in ready}
            for result in book_round(ready, self._context(), self.store, self.responses):
                order = by_id[result.order_id]
                if result.outcome == BOOKED:
                    self._book(order, result, result.order_id in weight_fixed, now)
                    counts["booked"] += 1
                else:
                    self._queue_unbooked(order, result, now)
                    counts["needs_you"] += 1
        return counts

    def _pricing_problem(self, order: Order) -> tuple[str, str] | None:
        """Try pricing the order; return a plain line and the error text when it can't be priced, else None."""
        try:
            eligible_quotes(order, self._context(), self.store)
        except Exception as exc:  # booking prices every READY order, so one unpriceable order would stop them all
            return self._unpriceable_line(order), repr(exc)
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
        return "This order can't be priced: no rate fits its distance and freight class"

    # ---------------------------------------------------------------- the order checks

    def _context(self, order: Order | None = None) -> rules.Context:
        """Build the rules' context; for an order, "existing" is the earlier live order with its PO number."""

        def existing(po_number: str) -> Order | None:
            """Return the oldest order with this PO that arrived before the one being checked and isn't dropped."""
            if order is None:
                return None
            for other in self.store.orders_with_po(po_number):
                if other.order_id == order.order_id:
                    return None  # only orders that arrived earlier count, never the order itself
                if other.status != DROPPED:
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
            options = self._priced_both_ways(order, suggestion) if code in PRICED_BOTH_WAYS else []
        order.options = options
        self.store.save_order(order)
        data = {"reason_code": code, "evidence": order.evidence}
        if detail is not None:
            data["detail"] = detail
        self.store.add_event(order.order_id, self.clock.now(), NEEDS_YOU, f"Needs you: {order.reason_text}", data)

    def _priced_both_ways(self, order: Order, suggestion: Fix | None) -> list[dict]:
        """Return the cheapest option as ordered and, when there is a suggestion, with it applied."""
        options = [self._cheapest_option(order, AS_ORDERED)]
        if suggestion is not None:
            changed = copy.deepcopy(order)
            rules.apply_fix(changed, suggestion)
            options.append(self._cheapest_option(changed, SUGGESTED_ADDRESS))
        return options

    def _cheapest_option(self, order: Order, label: str) -> dict:
        """Price the order with every eligible carrier and return the cheapest as an option, or an unpriced one."""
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
        return self._option(cheapest, label)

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
            self.store.add_event(order.order_id, now, OFFERED, f"Offered to {name}", {"carrier_id": carrier_id})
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
