from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import date

from freight_desk.carriers import (
    AlwaysAccept,
    MemoryCapacity,
    book_round,
    eligible_quotes,
    score_quotes,
)
from freight_desk.models import BOOKED, NEEDS_YOU, Quote
from tests.helpers import c002_order, c003_order, make_ctx, make_order

SHIP = date(2026, 7, 29)


class DeclineThese:
    """Responses that decline the listed (po_number, carrier_id) pairs and accept everything else."""

    def __init__(self, pairs):
        self.pairs = set(pairs)

    def responds(self, po_number, carrier_id):
        """Return "decline" for a listed pair, otherwise "accept"."""
        return "decline" if (po_number, carrier_id) in self.pairs else "accept"


class DeclineEverything:
    """Responses where every carrier declines every order."""

    def responds(self, po_number, carrier_id):
        """Always return "decline"."""
        return "decline"


def hand_quote(carrier_id, price):
    """Return a workable quote for this carrier and price with fixed dates."""
    return Quote(
        carrier_id=carrier_id,
        price=price,
        breakdown={"base": price},
        transit_days=2,
        ship_date=SHIP,
        delivery_date=date(2026, 7, 31),
    )


class FilterTests(unittest.TestCase):
    def test_filters_exclude_blocked_expired_and_no_liftgate(self):
        quotes, excluded = eligible_quotes(c002_order(), make_ctx(), MemoryCapacity())
        self.assertEqual({q.carrier_id for q in quotes}, {"BADG", "FOXV"})
        self.assertEqual(excluded["LAKE"], "insurance expired")
        self.assertEqual(excluded["DRFT"], "blocked")
        self.assertEqual(excluded["NWDX"], "no liftgate")

    def test_c001_has_three_eligible(self):
        quotes, _ = eligible_quotes(make_order(), make_ctx(), MemoryCapacity())
        self.assertEqual({q.carrier_id for q in quotes}, {"BADG", "FOXV", "NWDX"})

    def test_full_carrier_is_excluded(self):
        capacity = MemoryCapacity({("FOXV", SHIP): 3})
        quotes, excluded = eligible_quotes(c002_order(), make_ctx(), capacity)
        self.assertEqual({q.carrier_id for q in quotes}, {"BADG"})
        self.assertEqual(excluded["FOXV"], "no capacity")

    def test_state_and_weight_filters(self):
        ctx = make_ctx()
        _, excluded = eligible_quotes(make_order(weight_lb=13000.0), ctx, MemoryCapacity())
        self.assertEqual(excluded["NWDX"], "over max weight")
        _, excluded = eligible_quotes(make_order(state="MN"), ctx, MemoryCapacity())
        self.assertEqual(excluded["FOXV"], "state not served")


class ScoreTests(unittest.TestCase):
    def test_score_prefers_cheaper_when_rest_equal(self):
        # Two quotes from the same carrier share its on-time and lane record, so only price differs.
        cheap = hand_quote("NWDX", 300.0)
        dear = hand_quote("NWDX", 350.0)
        ranked = score_quotes([dear, cheap], make_order(), make_ctx())
        self.assertIs(ranked[0][1], cheap)
        self.assertGreater(ranked[0][0], ranked[1][0])

    def test_all_equal_values_scale_to_one(self):
        ranked = score_quotes([hand_quote("BADG", 300.0)], make_order(), make_ctx())
        self.assertAlmostEqual(ranked[0][0], 1.0)


class RoundTests(unittest.TestCase):
    def test_hardest_first_gets_the_last_slot(self):
        capacity = MemoryCapacity({("BADG", SHIP): 4, ("FOXV", SHIP): 3})
        c003 = c003_order(po_number="20003", due_date=date(2026, 8, 20))
        c002 = c002_order(po_number="20002")
        # C003 is listed first and on its own would prefer BADG; hardest-first must still give
        # BADG's last slot to C002, whose only carrier it is.
        results = {r.po_number: r for r in book_round([c003, c002], make_ctx(), capacity, AlwaysAccept())}
        self.assertEqual(results["20002"].outcome, BOOKED)
        self.assertEqual(results["20002"].quote.carrier_id, "BADG")
        self.assertEqual(results["20003"].outcome, BOOKED)
        self.assertEqual(results["20003"].quote.carrier_id, "NWDX")
        self.assertEqual(capacity.used("BADG", SHIP), 5)
        self.assertEqual(capacity.used("NWDX", SHIP), 1)

    def test_capacity_uses_the_quote_ship_date(self):
        # C001's closure moves the ship date to 7/30, so the slot is taken on 7/30, not 7/29.
        capacity = MemoryCapacity()
        [result] = book_round([make_order()], make_ctx(), capacity, AlwaysAccept())
        self.assertEqual(result.quote.ship_date, date(2026, 7, 30))
        self.assertEqual(capacity.used(result.quote.carrier_id, date(2026, 7, 30)), 1)
        self.assertEqual(capacity.used(result.quote.carrier_id, SHIP), 0)

    def test_decline_rebooks_next_best(self):
        order = make_order()
        ctx = make_ctx()
        quotes, _ = eligible_quotes(order, ctx, MemoryCapacity())
        top = score_quotes(quotes, order, ctx)[0][1].carrier_id
        [result] = book_round([order], ctx, MemoryCapacity(), DeclineThese([(order.po_number, top)]))
        self.assertEqual(result.outcome, BOOKED)
        self.assertNotEqual(result.quote.carrier_id, top)
        self.assertEqual(result.declined, [top])
        self.assertEqual(result.benchmark, min(q.price for q in quotes))
        self.assertEqual(result.declined_prices, {top: next(q.price for q in quotes if q.carrier_id == top)})

    def test_all_under_cap_decline_goes_to_queue(self):
        capacity = MemoryCapacity()
        [result] = book_round([make_order()], make_ctx(), capacity, DeclineEverything())
        self.assertEqual(result.outcome, NEEDS_YOU)
        self.assertEqual(result.reason_code, "NO_CARRIER_UNDER_CAP")
        self.assertIsNone(result.quote)
        self.assertEqual(sorted(result.declined), ["BADG", "FOXV", "NWDX"])
        prices = [q.price for q in result.options]
        self.assertEqual(prices, sorted(prices))
        self.assertEqual(len(result.options), 3)
        self.assertEqual(capacity.used("BADG", date(2026, 7, 30)), 0)

    def test_over_cap_carrier_is_never_offered(self):
        # Make FOXV half again as dear: about $450 against a $330.34 benchmark and a $363.37 cap.
        ctx = make_ctx()
        carriers = [
            replace(c, rate_multiplier=1.5) if c.carrier_id == "FOXV" else c for c in ctx.ref.carriers
        ]
        ctx.ref = replace(ctx.ref, carriers=carriers)
        [result] = book_round([make_order()], ctx, MemoryCapacity(), DeclineEverything())
        self.assertEqual(result.reason_code, "NO_CARRIER_UNDER_CAP")
        self.assertEqual(sorted(result.declined), ["BADG", "NWDX"])
        foxv = next(q for q in result.options if q.carrier_id == "FOXV")
        self.assertGreater(foxv.price, result.benchmark * 1.10)

    def test_unreachable_deadline_reason(self):
        [result] = book_round([c003_order()], make_ctx(), MemoryCapacity(), AlwaysAccept())
        self.assertEqual(result.outcome, NEEDS_YOU)
        self.assertEqual(result.reason_code, "DEADLINE_UNREACHABLE")
        self.assertIsNone(result.benchmark)
        self.assertEqual({q.carrier_id for q in result.options}, {"BADG", "FOXV", "NWDX"})
        prices = [q.price for q in result.options]
        self.assertEqual(prices, sorted(prices))

    def test_school_closed_reason_shows_earliest_dates(self):
        [result] = book_round(
            [make_order(due_date=date(2026, 7, 31))], make_ctx(), MemoryCapacity(), AlwaysAccept()
        )
        self.assertEqual(result.reason_code, "SCHOOL_CLOSED")
        self.assertTrue(result.options)
        self.assertTrue(all(q.delivery_date == date(2026, 8, 3) for q in result.options))

    def test_no_carrier_reason(self):
        capacity = MemoryCapacity({("BADG", SHIP): 5, ("FOXV", SHIP): 3})
        [result] = book_round([c002_order()], make_ctx(), capacity, AlwaysAccept())
        self.assertEqual(result.reason_code, "NO_CARRIER")
        self.assertEqual(result.options, [])

    def test_round_is_deterministic(self):
        def run():
            orders = [c003_order(po_number="20003", due_date=date(2026, 8, 20)), c002_order(po_number="20002"),
                      make_order(po_number="20001")]
            results = book_round(orders, make_ctx(), MemoryCapacity(), AlwaysAccept())
            return [(r.po_number, r.outcome, r.quote.carrier_id if r.quote else None) for r in results]

        self.assertEqual(run(), run())


if __name__ == "__main__":
    unittest.main()
