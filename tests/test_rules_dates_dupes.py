from __future__ import annotations

import unittest
from datetime import date

from freight_desk import rules
from freight_desk.models import DROPPED, NEW
from freight_desk.rules import dates_rules, duplicates
from freight_desk.rules.runner import run_order_checks
from tests.helpers import make_ctx, make_order


def codes(items):
    """List the codes of a list of failures or fixes."""
    return [item.code for item in items]


def entered_row(**overrides):
    """Return the raw text of a clean C001 order as intake would keep it in order.entered."""
    row = {
        "po_number": "10482",
        "customer_id": "C001",
        "school_name": "Oak Ridge Elementary",
        "street": "1200 Oak St",
        "city": "Oshkosh",
        "state": "WI",
        "zip": "54901",
        "sku": "PAP-100",
        "pallets": "3",
        "weight_lb": "1800",
        "order_value_usd": "2400",
        "ship_date": "2026-07-29",
        "due_date": "2026-08-20",
        "arrival_time": "08:00",
    }
    row.update(overrides)
    return row


class DateRuleTests(unittest.TestCase):
    def setUp(self):
        self.ctx = make_ctx(today=date(2026, 7, 28))

    def run_checks(self, **overrides):
        """Build a C001 order with the given changes and run every order check on it."""
        order = make_order(**overrides)
        return order, run_order_checks(order, self.ctx)

    # ------------------------------------------------------------ brief tests

    def test_ship_missing_next_business_day(self):
        order, outcome = self.run_checks(ship_date=None)
        self.assertEqual(codes(outcome.fixes), ["SHIP_DATE_MISSING"])
        fix = outcome.fixes[0]
        self.assertEqual(fix.field, "ship_date")
        self.assertIsNone(fix.before)
        self.assertEqual(fix.after, date(2026, 7, 29))
        self.assertEqual(order.ship_date, date(2026, 7, 29))
        self.assertGreaterEqual(len(fix.evidence), 2)
        self.assertEqual(outcome.unresolved, [])

    def test_ship_in_past_moved(self):
        order, outcome = self.run_checks(ship_date=date(2026, 7, 20))
        self.assertEqual(codes(outcome.fixes), ["SHIP_DATE_PAST"])
        self.assertEqual(outcome.fixes[0].before, date(2026, 7, 20))
        self.assertEqual(order.ship_date, date(2026, 7, 29))
        self.assertEqual(outcome.unresolved, [])

    def test_due_missing_from_school_start(self):
        order, outcome = self.run_checks(due_date=None)
        self.assertEqual(codes(outcome.fixes), ["DUE_DATE_MISSING"])
        fix = outcome.fixes[0]
        self.assertEqual(fix.field, "due_date")
        self.assertEqual(fix.after, date(2026, 8, 27))
        self.assertEqual(order.due_date, date(2026, 8, 27))
        self.assertEqual(outcome.unresolved, [])

    def test_dates_backwards_set_aside(self):
        order, outcome = self.run_checks(ship_date=date(2026, 7, 29), due_date=date(2026, 7, 27))
        self.assertEqual(outcome.fixes, [])
        self.assertEqual(codes(outcome.unresolved), ["DATES_BACKWARDS"])
        self.assertEqual(order.ship_date, date(2026, 7, 29))
        self.assertEqual(order.due_date, date(2026, 7, 27))

    # ------------------------------------------------------------ edges

    def test_clean_dates_pass(self):
        order, outcome = self.run_checks()
        self.assertEqual(outcome.fixes, [])
        self.assertEqual(outcome.unresolved, [])

    def test_ship_today_is_not_past(self):
        order, outcome = self.run_checks(ship_date=date(2026, 7, 28))
        self.assertEqual(outcome.fixes, [])
        self.assertEqual(outcome.unresolved, [])

    def test_uses_ctx_today_not_the_computer_clock(self):
        # On a Friday "today", a missing ship date lands on the following Monday.
        ctx = make_ctx(today=date(2026, 7, 31))
        order = make_order(ship_date=None)
        outcome = run_order_checks(order, ctx)
        self.assertEqual(codes(outcome.fixes), ["SHIP_DATE_MISSING"])
        self.assertEqual(order.ship_date, date(2026, 8, 3))

    def test_ship_fix_evidence_names_rule_and_today(self):
        _order, outcome = self.run_checks(ship_date=date(2026, 7, 20))
        evidence = " ".join(outcome.fixes[0].evidence)
        self.assertIn("company rule", evidence)
        self.assertIn("2026-07-28", evidence)

    def test_due_fix_evidence_names_rule_and_school_start(self):
        _order, outcome = self.run_checks(due_date=None)
        evidence = " ".join(outcome.fixes[0].evidence)
        self.assertIn("company rule", evidence)
        self.assertIn("2026-09-01", evidence)

    def test_due_from_school_start_before_ship_is_set_aside(self):
        # Ship 2026-08-31 is after 2026-08-27, so the company rule can't be used.
        order, outcome = self.run_checks(ship_date=date(2026, 8, 31), due_date=None)
        self.assertEqual(outcome.fixes, [])
        self.assertEqual(codes(outcome.unresolved), ["DUE_DATE_MISSING"])
        self.assertIsNone(order.due_date)

    def test_ship_and_due_both_missing_fixed_together(self):
        order, outcome = self.run_checks(ship_date=None, due_date=None)
        self.assertEqual(codes(outcome.fixes), ["SHIP_DATE_MISSING", "DUE_DATE_MISSING"])
        self.assertEqual(order.ship_date, date(2026, 7, 29))
        self.assertEqual(order.due_date, date(2026, 8, 27))
        self.assertEqual(outcome.unresolved, [])

    def test_past_ship_that_lands_after_due_is_then_backwards(self):
        order, outcome = self.run_checks(ship_date=date(2026, 7, 20), due_date=date(2026, 7, 27))
        self.assertEqual(codes(outcome.fixes), ["SHIP_DATE_PAST"])
        self.assertEqual(codes(outcome.unresolved), ["DATES_BACKWARDS"])

    def test_dates_backwards_is_never_fixed(self):
        order = make_order(due_date=date(2026, 7, 27))
        [failure] = dates_rules.check(order, self.ctx)
        self.assertEqual(failure.code, "DATES_BACKWARDS")
        self.assertIsNone(dates_rules.fix(order, failure, self.ctx))

    def test_due_missing_for_unknown_customer_not_fixed(self):
        order = make_order(customer_id="C999", due_date=None)
        [failure] = dates_rules.check(order, self.ctx)
        self.assertEqual(failure.code, "DUE_DATE_MISSING")
        self.assertIsNone(dates_rules.fix(order, failure, self.ctx))

    def test_registered_after_weight_in_order(self):
        names = [module.__name__.rsplit(".", 1)[1] for module in rules.ORDER_RULES]
        self.assertEqual(names[-3:], ["weight", "dates_rules", "duplicates"])


class DuplicateRuleTests(unittest.TestCase):
    def ctx_with(self, earlier):
        """Return a context whose database already holds this earlier order."""
        ctx = make_ctx()
        ctx.existing = lambda po: earlier if po == earlier.po_number else None
        return ctx

    def orders(self, earlier_row, new_row):
        """Return (earlier, new) orders with PO 10482 and these entered rows."""
        earlier = make_order(po_number="10482", entered=earlier_row)
        new = make_order(po_number="10482", entered=new_row)
        return earlier, new

    # ------------------------------------------------------------ brief tests

    def test_identical_duplicate_dropped(self):
        earlier, order = self.orders(entered_row(), entered_row())
        outcome = run_order_checks(order, self.ctx_with(earlier))
        self.assertEqual(codes(outcome.fixes), ["DUPLICATE_PO"])
        fix = outcome.fixes[0]
        self.assertEqual(fix.field, "status")
        self.assertEqual(fix.before, NEW)
        self.assertEqual(fix.after, DROPPED)
        self.assertEqual(order.status, DROPPED)
        self.assertGreaterEqual(len(fix.evidence), 2)
        self.assertEqual(outcome.unresolved, [])

    def test_duplicate_detected_despite_whitespace(self):
        earlier, order = self.orders(entered_row(), entered_row(po_number=" 10482"))
        outcome = run_order_checks(order, self.ctx_with(earlier))
        self.assertEqual(codes(outcome.fixes), ["DUPLICATE_PO"])
        self.assertEqual(order.status, DROPPED)

    def test_different_duplicate_set_aside(self):
        earlier, order = self.orders(entered_row(), entered_row(weight_lb="1900"))
        order.weight_lb = 1900.0
        outcome = run_order_checks(order, self.ctx_with(earlier))
        self.assertEqual(outcome.fixes, [])
        self.assertEqual(codes(outcome.unresolved), ["DUPLICATE_PO"])
        self.assertEqual(order.status, NEW)

    # ------------------------------------------------------------ edges

    def test_duplicate_ignores_case_and_inner_spaces(self):
        earlier, order = self.orders(
            entered_row(), entered_row(city="OSHKOSH", street="1200  oak st", school_name="oak ridge elementary ")
        )
        outcome = run_order_checks(order, self.ctx_with(earlier))
        self.assertEqual(order.status, DROPPED)
        self.assertEqual(codes(outcome.fixes), ["DUPLICATE_PO"])

    def test_a_resent_copy_that_only_arrived_later_is_dropped(self):
        earlier, order = self.orders(entered_row(), entered_row(arrival_time="10:45"))
        outcome = run_order_checks(order, self.ctx_with(earlier))
        self.assertEqual(codes(outcome.fixes), ["DUPLICATE_PO"])
        self.assertEqual(order.status, DROPPED)
        self.assertIn("13 fields compared", " ".join(outcome.fixes[0].evidence))  # 14 columns less arrival time

    def test_a_later_copy_with_other_changes_is_still_set_aside_without_naming_its_arrival(self):
        earlier, order = self.orders(entered_row(), entered_row(arrival_time="10:45", weight_lb="1900"))
        order.weight_lb = 1900.0
        [failure] = duplicates.check(order, self.ctx_with(earlier))
        self.assertIn("weight_lb", failure.message)
        self.assertNotIn("arrival_time", failure.message)

    def test_no_earlier_order_is_not_a_duplicate(self):
        order = make_order(po_number="10482", entered=entered_row())
        outcome = run_order_checks(order, make_ctx())
        self.assertEqual(outcome.fixes, [])
        self.assertEqual(outcome.unresolved, [])
        self.assertEqual(order.status, NEW)

    def test_duplicate_evidence_names_both_orders(self):
        earlier, order = self.orders(entered_row(), entered_row())
        outcome = run_order_checks(order, self.ctx_with(earlier))
        evidence = " ".join(outcome.fixes[0].evidence)
        self.assertIn("10482", evidence)
        self.assertIn("database", evidence)
        self.assertIn("every entered field", evidence)

    def test_differing_fields_are_named(self):
        earlier, order = self.orders(entered_row(), entered_row(weight_lb="1900"))
        [failure] = duplicates.check(order, self.ctx_with(earlier))
        self.assertIn("contents differ", failure.message)
        self.assertIn("weight_lb", failure.message)

    # ------------------------------------------------------------ the runner and DROPPED

    def test_runner_stops_once_dropped(self):
        # Without stopping, the duplicate check would fire again every pass and never settle.
        earlier, order = self.orders(entered_row(), entered_row())
        outcome = run_order_checks(order, self.ctx_with(earlier))
        self.assertEqual(len(outcome.fixes), 1)
        self.assertNotIn("COULD_NOT_SETTLE", codes(outcome.unresolved))

    def test_runner_skips_an_already_dropped_order(self):
        order = make_order(status=DROPPED, ship_date=None)
        outcome = run_order_checks(order, make_ctx())
        self.assertEqual(outcome.fixes, [])
        self.assertEqual(outcome.unresolved, [])
        self.assertIsNone(order.ship_date)

    def test_dropped_copy_carries_no_open_problems(self):
        # A dropped copy needs nothing from the coordinator, even if its dates were backwards.
        row = entered_row(due_date="2026-07-27")
        earlier, order = self.orders(row, dict(row))
        order.due_date = date(2026, 7, 27)
        outcome = run_order_checks(order, self.ctx_with(earlier))
        self.assertEqual(order.status, DROPPED)
        self.assertEqual(outcome.unresolved, [])
        self.assertIsNone(outcome.suggestion)

    def test_apply_fix_sets_status(self):
        earlier, order = self.orders(entered_row(), entered_row())
        [failure] = duplicates.check(order, self.ctx_with(earlier))
        fix = duplicates.fix(order, failure, self.ctx_with(earlier))
        rules.apply_fix(order, fix)
        self.assertEqual(order.status, DROPPED)


if __name__ == "__main__":
    unittest.main()
