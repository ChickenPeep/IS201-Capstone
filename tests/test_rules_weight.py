from __future__ import annotations

import unittest

from freight_desk import rules
from freight_desk.rules import address, weight
from freight_desk.rules.runner import run_order_checks
from tests.helpers import make_ctx, make_order


def codes(items):
    """List the codes of a list of failures or fixes."""
    return [item.code for item in items]


class WeightRuleTests(unittest.TestCase):
    def setUp(self):
        self.ctx = make_ctx()

    def run_checks(self, **overrides):
        """Build a C001 PAP-100 order with the given changes and run every order check on it."""
        order = make_order(**overrides)
        return order, run_order_checks(order, self.ctx)

    # ------------------------------------------------------------ brief tests

    def test_missing_decimal_fixed(self):
        order, outcome = self.run_checks(weight_lb=18000.0)
        self.assertEqual(codes(outcome.fixes), ["WEIGHT_DECIMAL"])
        fix = outcome.fixes[0]
        self.assertEqual(fix.field, "weight_lb")
        self.assertEqual(fix.before, 18000.0)
        self.assertEqual(fix.after, 1800.0)
        self.assertEqual(order.weight_lb, 1800.0)
        self.assertEqual(outcome.unresolved, [])

    def test_missing_decimal_low_side(self):
        order, outcome = self.run_checks(weight_lb=180.0)
        self.assertEqual(codes(outcome.fixes), ["WEIGHT_DECIMAL"])
        self.assertEqual(outcome.fixes[0].after, 1800.0)
        self.assertEqual(order.weight_lb, 1800.0)

    def test_kg_entered_as_lb(self):
        order, outcome = self.run_checks(weight_lb=816.5)
        self.assertEqual(codes(outcome.fixes), ["WEIGHT_UNITS"])
        self.assertLess(abs(outcome.fixes[0].after - 1800), 1)
        self.assertEqual(order.weight_lb, outcome.fixes[0].after)
        self.assertEqual(outcome.unresolved, [])

    def test_within_band_untouched(self):
        order, outcome = self.run_checks(weight_lb=1950.0)
        self.assertEqual(outcome.fixes, [])
        self.assertEqual(outcome.unresolved, [])
        self.assertEqual(order.weight_lb, 1950.0)

    def test_wrong_pallet_count_fixed(self):
        order, outcome = self.run_checks(weight_lb=3000.0, pallets=3)
        self.assertEqual(codes(outcome.fixes), ["WEIGHT_PALLET_MISMATCH"])
        fix = outcome.fixes[0]
        self.assertEqual(fix.field, "pallets")
        self.assertEqual((fix.before, fix.after), (3, 5))
        self.assertEqual(order.pallets, 5)
        self.assertEqual(order.weight_lb, 3000.0)
        self.assertEqual(outcome.unresolved, [])

    def test_unresolvable_mismatch(self):
        order, outcome = self.run_checks(weight_lb=2500.0, pallets=3)
        self.assertEqual(outcome.fixes, [])
        self.assertEqual(codes(outcome.unresolved), ["WEIGHT_PALLET_MISMATCH"])
        self.assertEqual((order.weight_lb, order.pallets), (2500.0, 3))

    def test_weight_missing_estimated(self):
        order, outcome = self.run_checks(weight_lb=None)
        self.assertEqual(codes(outcome.fixes), ["WEIGHT_MISSING"])
        fix = outcome.fixes[0]
        self.assertEqual(fix.after, 1800.0)
        self.assertEqual(order.weight_lb, 1800.0)
        self.assertTrue(any("estimated" in line for line in fix.evidence))

    def test_pallets_missing_derived(self):
        order, outcome = self.run_checks(pallets=None, weight_lb=1800.0)
        self.assertEqual(codes(outcome.fixes), ["PALLETS_MISSING"])
        self.assertEqual(outcome.fixes[0].after, 3)
        self.assertEqual(order.pallets, 3)
        self.assertEqual(outcome.unresolved, [])

    def test_too_big_set_aside(self):
        order, outcome = self.run_checks(pallets=25, weight_lb=15000.0)
        self.assertEqual(outcome.fixes, [])
        self.assertEqual(codes(outcome.unresolved), ["TOO_BIG_FOR_LTL"])

    def test_decimal_fix_then_not_too_big(self):
        order, outcome = self.run_checks(weight_lb=18000.0, pallets=3)
        self.assertEqual(codes(outcome.fixes), ["WEIGHT_DECIMAL"])
        self.assertEqual(outcome.unresolved, [])
        # 18000 lb is over the LTL limit, but it must never be flagged in the same pass as the decimal error.
        self.assertEqual(weight.check(make_order(weight_lb=18000.0), self.ctx)[0].code, "WEIGHT_DECIMAL")
        self.assertEqual(len(weight.check(make_order(weight_lb=18000.0), self.ctx)), 1)

    def test_sku_typo_fixed(self):
        order, outcome = self.run_checks(sku="PAP100")
        self.assertEqual(codes(outcome.fixes), ["SKU_UNKNOWN"])
        fix = outcome.fixes[0]
        self.assertEqual((fix.field, fix.before, fix.after), ("sku", "PAP100", "PAP-100"))
        self.assertEqual(order.sku, "PAP-100")
        self.assertEqual(outcome.unresolved, [])

    # ------------------------------------------------------------ edges: never guess, never crash

    def test_registered_right_after_address(self):
        self.assertEqual(rules.ORDER_RULES[:2], [address, weight])

    def test_every_fix_names_both_sources(self):
        for overrides in (
            dict(weight_lb=18000.0), dict(weight_lb=816.5), dict(weight_lb=3000.0),
            dict(weight_lb=None), dict(pallets=None), dict(sku="PAP100"),
        ):
            with self.subTest(**overrides):
                _order, outcome = self.run_checks(**overrides)
                self.assertEqual(len(outcome.fixes), 1)
                self.assertGreaterEqual(len(outcome.fixes[0].evidence), 2)
                self.assertTrue(any("product list" in line for line in outcome.fixes[0].evidence))

    def test_sku_typo_not_fixed_when_weight_disagrees(self):
        # PAP100 looks like PAP-100, but 2500 lb on 3 pallets does not fit PAP-100's 1800 lb: one signal only.
        order, outcome = self.run_checks(sku="PAP100", weight_lb=2500.0)
        self.assertEqual(outcome.fixes, [])
        self.assertEqual(codes(outcome.unresolved), ["SKU_UNKNOWN"])
        self.assertEqual(order.sku, "PAP100")

    def test_sku_typo_not_fixed_without_weight(self):
        order, outcome = self.run_checks(sku="PAP100", weight_lb=None)
        self.assertEqual(outcome.fixes, [])
        self.assertEqual(codes(outcome.unresolved), ["SKU_UNKNOWN"])

    def test_unknown_sku_alone_raises_only_sku_unknown(self):
        order, outcome = self.run_checks(sku="ZZZ-999", weight_lb=None, pallets=None)
        self.assertEqual(outcome.fixes, [])
        self.assertEqual(codes(outcome.unresolved), ["SKU_UNKNOWN"])

    def test_confirmed_unknown_sku_does_not_crash_other_checks(self):
        order = make_order(sku="ZZZ-999", weight_lb=None, confirmed={"SKU_UNKNOWN"})
        outcome = run_order_checks(order, self.ctx)
        self.assertEqual(outcome.fixes, [])
        # With no product there is nothing to estimate from: the missing weight is set aside, not guessed.
        self.assertEqual(codes(outcome.unresolved), ["WEIGHT_MISSING"])

    def test_confirmed_unknown_sku_still_too_big(self):
        order = make_order(sku="ZZZ-999", pallets=25, weight_lb=15000.0, confirmed={"SKU_UNKNOWN"})
        outcome = run_order_checks(order, self.ctx)
        self.assertEqual(codes(outcome.unresolved), ["TOO_BIG_FOR_LTL"])

    def test_weight_and_pallets_both_missing(self):
        order, outcome = self.run_checks(weight_lb=None, pallets=None)
        self.assertEqual(outcome.fixes, [])
        self.assertEqual(codes(outcome.unresolved), ["WEIGHT_MISSING"])
        self.assertIn("No weight or pallets", outcome.unresolved[0].message)

    def test_zero_or_negative_weight_is_missing(self):
        for bad in (0.0, -5.0):
            with self.subTest(weight_lb=bad):
                order, outcome = self.run_checks(weight_lb=bad)
                self.assertEqual(codes(outcome.fixes), ["WEIGHT_MISSING"])
                self.assertEqual(order.weight_lb, 1800.0)

    def test_pallets_missing_not_derived_from_uneven_weight(self):
        # 2500 lb ÷ 600 lb = 4.17 pallets: not close enough to a whole number to prove a count.
        order, outcome = self.run_checks(pallets=0, weight_lb=2500.0)
        self.assertEqual(outcome.fixes, [])
        self.assertEqual(codes(outcome.unresolved), ["PALLETS_MISSING"])

    def test_too_big_by_pallet_count(self):
        # 11 pallets of FUR-310 at 350 lb is only 3850 lb, but more pallets than a shared truck takes.
        order, outcome = self.run_checks(sku="FUR-310", pallets=11, weight_lb=3850.0)
        self.assertEqual(codes(outcome.unresolved), ["TOO_BIG_FOR_LTL"])

    def test_mismatch_message_says_what_each_implies(self):
        _order, outcome = self.run_checks(weight_lb=2500.0, pallets=3)
        message = outcome.unresolved[0].message
        self.assertIn("1800", message)
        self.assertIn("4.2", message)


    # ------------------------------------------------------------ fix round 1: rulings 12 and 13

    def test_slip_and_whole_pallets_both_fit_is_set_aside_decimal_high(self):
        # 6000 lb on 1 pallet: a missing decimal (600 lb) or 10 pallets. Two provable readings: never guess.
        order, outcome = self.run_checks(pallets=1, weight_lb=6000.0)
        self.assertEqual(outcome.fixes, [])
        self.assertEqual(codes(outcome.unresolved), ["WEIGHT_PALLET_MISMATCH"])
        self.assertEqual((order.weight_lb, order.pallets), (6000.0, 1))
        message = outcome.unresolved[0].message
        self.assertIn("10 pallets", message)
        self.assertIn("600 lb", message)

    def test_slip_and_whole_pallets_both_fit_is_set_aside_decimal_low(self):
        order, outcome = self.run_checks(pallets=10, weight_lb=600.0)
        self.assertEqual(outcome.fixes, [])
        self.assertEqual(codes(outcome.unresolved), ["WEIGHT_PALLET_MISMATCH"])
        self.assertEqual((order.weight_lb, order.pallets), (600.0, 10))

    def test_slip_and_whole_pallets_both_fit_is_set_aside_kg(self):
        order, outcome = self.run_checks(pallets=2, weight_lb=550.0)
        self.assertEqual(outcome.fixes, [])
        self.assertEqual(codes(outcome.unresolved), ["WEIGHT_PALLET_MISMATCH"])
        self.assertEqual((order.weight_lb, order.pallets), (550.0, 2))

    def test_decimal_still_fixed_when_pallet_reading_is_over_ltl_limit(self):
        # 18000 lb ÷ 600 = 30 pallets, more than a shared truck takes, so the decimal is the only reading.
        order, outcome = self.run_checks(pallets=3, weight_lb=18000.0)
        self.assertEqual(codes(outcome.fixes), ["WEIGHT_DECIMAL"])
        self.assertEqual(order.weight_lb, 1800.0)

    def test_pallets_missing_not_derived_above_ltl_limit(self):
        order, outcome = self.run_checks(pallets=None, weight_lb=18000.0)
        self.assertEqual(outcome.fixes, [])
        self.assertEqual(codes(outcome.unresolved), ["PALLETS_MISSING"])
        self.assertIsNone(order.pallets)

    def test_mismatch_not_fixed_to_count_above_ltl_limit(self):
        # 6600 lb on 3 pallets: 11 whole pallets, over the 10-pallet limit, so not proof.
        order, outcome = self.run_checks(pallets=3, weight_lb=6600.0)
        self.assertEqual(outcome.fixes, [])
        self.assertEqual(codes(outcome.unresolved), ["WEIGHT_PALLET_MISMATCH"])
        self.assertEqual(order.pallets, 3)

    def test_whole_pallet_boundary(self):
        # 3060 lb ÷ 600 = 5.10 pallets (exactly 0.10 from 5): fixed. 3066 lb = 5.11: not proof.
        order, outcome = self.run_checks(pallets=3, weight_lb=3060.0)
        self.assertEqual(codes(outcome.fixes), ["WEIGHT_PALLET_MISMATCH"])
        self.assertEqual(order.pallets, 5)
        order, outcome = self.run_checks(pallets=3, weight_lb=3066.0)
        self.assertEqual(outcome.fixes, [])
        self.assertEqual(codes(outcome.unresolved), ["WEIGHT_PALLET_MISMATCH"])
        self.assertEqual(order.pallets, 3)

if __name__ == "__main__":
    unittest.main()
