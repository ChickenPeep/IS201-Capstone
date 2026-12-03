from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest import mock

from freight_desk import rules
from freight_desk.cleanup import clean_order, similarity
from freight_desk.models import Failure, Fix
from freight_desk.rules import address
from freight_desk.rules.runner import run_order_checks
from tests.helpers import make_ctx, make_order


def codes(failures):
    """List the codes of a list of failures or fixes."""
    return [f.code for f in failures]


class AddressRuleTests(unittest.TestCase):
    def setUp(self):
        self.ctx = make_ctx()

    def test_clean_order_has_no_failures(self):
        outcome = run_order_checks(make_order(), self.ctx)
        self.assertEqual(outcome.fixes, [])
        self.assertEqual(outcome.unresolved, [])
        self.assertIsNone(outcome.suggestion)

    def test_street_word_vs_abbreviation_is_not_a_failure(self):
        order = make_order(street="1200 Oak Street.")
        clean_order(order)
        outcome = run_order_checks(order, self.ctx)
        self.assertEqual(outcome.fixes, [])
        self.assertEqual(outcome.unresolved, [])

    def test_city_misspelled_fixed(self):
        order = make_order(city="OSHKSOH")
        outcome = run_order_checks(order, self.ctx)
        self.assertEqual(codes(outcome.fixes), ["ADDR_CITY_MISSPELLED"])
        fix = outcome.fixes[0]
        self.assertEqual(fix.field, "city")
        self.assertEqual(fix.before, "OSHKSOH")
        self.assertEqual(fix.after, "OSHKOSH")
        self.assertEqual(len(fix.evidence), 2)
        self.assertEqual(order.city, "OSHKOSH")
        self.assertEqual(outcome.unresolved, [])

    def test_zip_swap_fixed(self):
        order = make_order(zip="54910")
        outcome = run_order_checks(order, self.ctx)
        self.assertEqual(codes(outcome.fixes), ["ADDR_ZIP_WRONG"])
        self.assertEqual(outcome.fixes[0].after, "54901")
        self.assertEqual(
            outcome.fixes[0].evidence,
            [
                "ZIP table: 54901 is OSHKOSH, WI",
                "customer C001's known address uses 54901 (14 past orders)",
            ],
        )
        self.assertEqual(order.zip, "54901")
        self.assertEqual(outcome.unresolved, [])

    def test_zip_without_customer_history_not_fixed(self):
        order = make_order(
            customer_id="C002",
            school_name="Lincoln Middle School",
            street="880 COMMERCE DR",
            city="APPLETON",
            zip="54931",
        )
        outcome = run_order_checks(order, self.ctx)
        self.assertEqual(outcome.fixes, [])
        self.assertEqual(codes(outcome.unresolved), ["ADDR_ZIP_WRONG"])
        self.assertEqual(outcome.suggestion.code, "ADDR_ZIP_WRONG")
        self.assertEqual(outcome.suggestion.after, "54911")
        self.assertEqual(order.zip, "54931")

    def test_street_misspelled_fixed(self):
        order = make_order(street="1200 OKA ST")
        outcome = run_order_checks(order, self.ctx)
        self.assertEqual(codes(outcome.fixes), ["ADDR_STREET_MISSPELLED"])
        self.assertEqual(outcome.fixes[0].after, "1200 OAK ST")
        self.assertEqual(order.street, "1200 OAK ST")
        self.assertEqual(outcome.unresolved, [])

    def test_missing_zip_filled(self):
        order = make_order(zip="")
        outcome = run_order_checks(order, self.ctx)
        self.assertEqual(codes(outcome.fixes), ["ADDR_MISSING_FIELD"])
        self.assertEqual(outcome.fixes[0].field, "zip")
        self.assertEqual(outcome.fixes[0].after, "54901")
        self.assertEqual(order.zip, "54901")
        self.assertEqual(outcome.unresolved, [])

    def test_new_destination_never_fixed(self):
        order = make_order(street="500 MAIN ST", city="APPLETON", zip="54911")
        outcome = run_order_checks(order, self.ctx)
        self.assertEqual(outcome.fixes, [])
        self.assertEqual(codes(outcome.unresolved), ["ADDR_NEW_DESTINATION"])
        suggestion = outcome.suggestion
        self.assertEqual(suggestion.field, "address")
        self.assertEqual(suggestion.after["zip"], "54901")
        self.assertEqual(suggestion.after["street"], "1200 OAK ST")
        self.assertEqual(order.street, "500 MAIN ST")
        self.assertEqual(order.zip, "54911")

    def test_confirmed_new_destination_passes(self):
        order = make_order(
            street="500 MAIN ST", city="APPLETON", zip="54911",
            confirmed={"ADDR_NEW_DESTINATION"},
        )
        outcome = run_order_checks(order, self.ctx)
        self.assertEqual(outcome.unresolved, [])
        self.assertEqual(outcome.fixes, [])

    def test_customer_unknown_fixed_by_name_and_zip(self):
        self.assertGreaterEqual(similarity("Oak Ridge Elementry", "Oak Ridge Elementary"), 0.90)
        order = make_order(customer_id="C0O1", school_name="Oak Ridge Elementry", zip="54901")
        outcome = run_order_checks(order, self.ctx)
        self.assertEqual(codes(outcome.fixes), ["CUSTOMER_UNKNOWN"])
        self.assertEqual(outcome.fixes[0].after, "C001")
        self.assertEqual(order.customer_id, "C001")
        self.assertEqual(outcome.unresolved, [])

    def test_blocked_fix_not_reapplied(self):
        order = make_order(city="OSHKSOH", blocked_fixes={"ADDR_CITY_MISSPELLED"})
        outcome = run_order_checks(order, self.ctx)
        self.assertEqual(outcome.fixes, [])
        self.assertEqual(codes(outcome.unresolved), ["ADDR_CITY_MISSPELLED"])
        self.assertEqual(order.city, "OSHKSOH")

    # Extra coverage for the design choices behind the brief's tests.

    def test_unknown_customer_without_zip_match_is_set_aside(self):
        order = make_order(customer_id="C999", school_name="Oak Ridge Elementry", zip="54911",
                           street="500 MAIN ST", city="APPLETON")
        outcome = run_order_checks(order, self.ctx)
        self.assertEqual(outcome.fixes, [])
        self.assertEqual(codes(outcome.unresolved), ["CUSTOMER_UNKNOWN"])
        self.assertEqual(outcome.suggestion.after, "C001")
        self.assertEqual(order.customer_id, "C999")

    def test_only_one_address_failure_per_pass(self):
        order = make_order(city="OSHKSOH", street="1200 OKA ST")
        self.assertEqual(codes(address.check(order, self.ctx)), ["ADDR_CITY_MISSPELLED"])
        outcome = run_order_checks(order, self.ctx)
        self.assertEqual(codes(outcome.fixes), ["ADDR_CITY_MISSPELLED", "ADDR_STREET_MISSPELLED"])
        self.assertEqual(outcome.unresolved, [])

    def test_confirmed_code_lets_later_address_checks_run(self):
        order = make_order(customer_id="C777", street="500 MAIN ST", city="APPLETON", zip="54911",
                           confirmed={"CUSTOMER_UNKNOWN"})
        self.assertEqual(codes(address.check(order, self.ctx)), ["ADDR_NEW_DESTINATION"])

    def test_every_fix_has_two_pieces_of_evidence(self):
        for order in (make_order(city="OSHKSOH"), make_order(zip="54910"),
                      make_order(street="1200 OKA ST"), make_order(zip=""),
                      make_order(customer_id="C0O1", school_name="Oak Ridge Elementry")):
            for fix in run_order_checks(order, self.ctx).fixes:
                self.assertGreaterEqual(len(fix.evidence), 2, fix.code)


class RunnerTests(unittest.TestCase):
    def test_apply_fix_sets_one_field_or_a_whole_address(self):
        order = make_order()
        rules.apply_fix(order, Fix("X", "city", "OSHKOSH", "NEENAH", ["a", "b"]))
        self.assertEqual(order.city, "NEENAH")
        new = {"street": "1 A ST", "city": "APPLETON", "state": "WI", "zip": "54911"}
        rules.apply_fix(order, Fix("Y", "address", None, new, ["a", "b"]))
        self.assertEqual((order.street, order.city, order.state, order.zip),
                         ("1 A ST", "APPLETON", "WI", "54911"))

    def test_address_is_registered_first(self):
        self.assertIs(rules.ORDER_RULES[0], address)

    def test_could_not_settle_after_max_passes(self):
        def always_fails(order, ctx):
            return [Failure("FLIP", "city", "keeps changing")]

        def always_fixes(order, failure, ctx):
            return Fix("FLIP", "city", order.city, order.city + "X", ["one", "two"])

        flipper = SimpleNamespace(check=always_fails, fix=always_fixes)
        with mock.patch.object(rules, "ORDER_RULES", [flipper]):
            outcome = run_order_checks(make_order(), make_ctx())
        self.assertEqual(len(outcome.fixes), 3)
        self.assertEqual(codes(outcome.unresolved), ["COULD_NOT_SETTLE"])
        self.assertIsNone(outcome.unresolved[0].field)


if __name__ == "__main__":
    unittest.main()
