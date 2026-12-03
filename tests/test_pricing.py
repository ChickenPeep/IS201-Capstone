from __future__ import annotations

import unittest
from datetime import date

from freight_desk.pricing import distance_miles, needs_liftgate, quote, rate_per_cwt
from tests.helpers import make_ctx, make_order


def carrier(carrier_id):
    """Return the fixture carrier with this ID."""
    return next(c for c in make_ctx().ref.carriers if c.carrier_id == carrier_id)


def c002_order(**overrides):
    """Return a clean C002 order: a school with no dock, so it needs a liftgate."""
    values = dict(
        customer_id="C002",
        school_name="Lincoln Middle School",
        street="880 COMMERCE DR",
        city="APPLETON",
        state="WI",
        zip="54914",
        sku="ART-220",
        pallets=2,
        weight_lb=900.0,
        ship_date=date(2026, 7, 29),
        due_date=date(2026, 8, 20),
    )
    values.update(overrides)
    return make_order(**values)


def c003_order(**overrides):
    """Return a clean C003 order to Madison, about 107 road miles from the warehouse."""
    values = dict(
        customer_id="C003",
        school_name="Madison East High School",
        street="2222 E WASHINGTON AVE",
        city="MADISON",
        state="WI",
        zip="53703",
        sku="SCI-400",
        pallets=4,
        weight_lb=2000.0,
        ship_date=date(2026, 7, 29),
        due_date=date(2026, 7, 30),
    )
    values.update(overrides)
    return make_order(**values)


class DistanceAndRateTests(unittest.TestCase):
    def test_distance_one_degree(self):
        ref = make_ctx().ref
        self.assertAlmostEqual(distance_miles("00001", "00002", ref, 1.2), 69.09 * 1.2, delta=0.5)

    def test_distance_unknown_zip_raises(self):
        ref = make_ctx().ref
        with self.assertRaises(ValueError):
            distance_miles("54956", "99999", ref, 1.2)

    def test_rate_band(self):
        ref = make_ctx().ref
        self.assertEqual(rate_per_cwt(85, 7.0, ref), 17)
        self.assertEqual(rate_per_cwt(60, 200, ref), 15)

    def test_rate_band_edge_belongs_to_upper_band(self):
        ref = make_ctx().ref
        self.assertEqual(rate_per_cwt(60, 150, ref), 15)

    def test_rate_band_missing_raises(self):
        ref = make_ctx().ref
        with self.assertRaises(ValueError):
            rate_per_cwt(55, 100, ref)


class LiftgateTests(unittest.TestCase):
    def test_no_dock_needs_liftgate(self):
        self.assertTrue(needs_liftgate(c002_order(), make_ctx().ref))

    def test_dock_needs_no_liftgate(self):
        self.assertFalse(needs_liftgate(make_order(), make_ctx().ref))

    def test_unknown_address_needs_liftgate(self):
        self.assertTrue(needs_liftgate(make_order(street="9 NOWHERE RD"), make_ctx().ref))


class QuoteTests(unittest.TestCase):
    def test_quote_with_liftgate_and_limited_access(self):
        q = quote(c002_order(), carrier("BADG"), make_ctx())
        self.assertEqual(q.carrier_id, "BADG")
        self.assertEqual(q.price, 353.60)
        self.assertEqual(
            q.breakdown,
            {"base": 153.00, "fuel": 30.60, "limited_access": 75.0, "liftgate": 95.0},
        )
        self.assertEqual(q.transit_days, 2)
        self.assertEqual(q.ship_date, date(2026, 7, 29))
        self.assertEqual(q.delivery_date, date(2026, 7, 31))
        self.assertTrue(q.workable)
        self.assertIsNone(q.problem)

    def test_min_charge_applies(self):
        q = quote(c002_order(weight_lb=100.0), carrier("BADG"), make_ctx())
        self.assertEqual(q.breakdown["base"], 150)

    def test_weight_override_prices_as_entered(self):
        order = c002_order()
        q = quote(order, carrier("BADG"), make_ctx(), weight_lb=1800.0)
        self.assertEqual(q.breakdown["base"], 306.00)
        self.assertEqual(order.weight_lb, 900.0)

    def test_quote_does_not_mutate_order(self):
        order = make_order()
        before = order.to_dict()
        quote(order, carrier("BADG"), make_ctx())
        self.assertEqual(order.to_dict(), before)

    def test_dock_school_has_no_liftgate_fee(self):
        q = quote(c003_order(due_date=date(2026, 8, 20)), carrier("BADG"), make_ctx())
        self.assertEqual(q.breakdown["liftgate"], 0)
        self.assertEqual(q.breakdown["limited_access"], 75.0)


class ScheduleTests(unittest.TestCase):
    def test_school_closed_shifts_ship_date(self):
        q = quote(make_order(), carrier("BADG"), make_ctx())
        self.assertEqual(q.transit_days, 2)
        self.assertEqual(q.ship_date, date(2026, 7, 30))
        self.assertEqual(q.delivery_date, date(2026, 8, 3))
        self.assertTrue(q.workable)
        self.assertIsNone(q.problem)

    def test_school_closed_past_due_unworkable(self):
        q = quote(make_order(due_date=date(2026, 7, 31)), carrier("BADG"), make_ctx())
        self.assertFalse(q.workable)
        self.assertEqual(q.problem, "SCHOOL_CLOSED")

    def test_deadline_unreachable(self):
        q = quote(c003_order(), carrier("BADG"), make_ctx())
        self.assertFalse(q.workable)
        self.assertEqual(q.problem, "DEADLINE_UNREACHABLE")


if __name__ == "__main__":
    unittest.main()
