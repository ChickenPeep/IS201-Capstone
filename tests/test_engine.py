from __future__ import annotations

import unittest
from datetime import date, datetime
from unittest import mock

from freight_desk import carriers, models, pricing
from freight_desk import engine as engine_module
from freight_desk.carriers import AlwaysAccept, MemoryCapacity, book_round
from freight_desk.engine import REASON_TEXT, Engine, reason_text
from freight_desk.models import BOOKED, DROPPED, NEEDS_YOU, Failure, Fix
from freight_desk.rules.runner import CheckOutcome
from freight_desk.rules import address, dates_rules, duplicates, weight
from freight_desk.settings import Settings
from freight_desk.store import Store
from tests.helpers import fixture_reference, make_ctx, make_order


class StubClock:
    """A clock fixed at 2026-07-28 08:00."""

    def __init__(self) -> None:
        self.today = date(2026, 7, 28)

    def now(self) -> datetime:
        """Return the fixed time."""
        return datetime(2026, 7, 28, 8, 0)


class DeclineFirst:
    """Responses where the first carrier offered anything declines, and every later offer is accepted."""

    def __init__(self) -> None:
        self.calls = 0

    def responds(self, po_number, carrier_id):
        """Decline the very first offer, accept the rest."""
        self.calls += 1
        return "decline" if self.calls == 1 else "accept"


def kinds(store, order_id):
    """Return the kinds of an order's timeline events, oldest first."""
    return [e["kind"] for e in store.events(order_id)]


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)

    def engine(self, responses=None):
        """Build an engine over the fixture reference, default settings and the stub clock."""
        return Engine(fixture_reference(), Settings(), self.store, responses or AlwaysAccept(), StubClock())

    def test_clean_order_books_without_touch(self):
        engine = self.engine()
        engine.ingest([make_order()])
        counts = engine.tick()
        order = self.store.get_order("10001")
        self.assertEqual(order.status, BOOKED)
        self.assertIsNotNone(order.carrier_id)
        for kind in ("ARRIVED", "PRICED", "OFFERED", "BOOKED"):
            self.assertIn(kind, kinds(self.store, "10001"))
        self.assertEqual(self.store.decisions(), [])
        self.assertEqual(self.store.fixes(), [])
        self.assertIsNone(order.entered_price)
        self.assertEqual(counts, {"processed": 1, "booked": 1, "needs_you": 0})
        [booking] = self.store.bookings()
        self.assertEqual(booking["carrier_id"], order.carrier_id)
        self.assertEqual(booking["price"], order.price)

    def test_booking_takes_the_shifted_ship_date(self):
        # C001 is closed on the first delivery day, so the ship date moves to 7/30.
        engine = self.engine()
        engine.ingest([make_order()])
        engine.tick()
        order = self.store.get_order("10001")
        self.assertEqual(order.ship_date, date(2026, 7, 30))
        self.assertEqual(order.requested_ship_date, date(2026, 7, 29))  # remembered for an unbooking
        self.assertEqual(self.store.used(order.carrier_id, date(2026, 7, 30)), 1)
        booked = [e for e in self.store.events("10001") if e["kind"] == "BOOKED"][0]
        self.assertIn("2026-07-30", booked["message"])

    def test_ingest_sets_entered_cleans_and_assigns_order_id(self):
        engine = self.engine()
        engine.ingest([make_order(street="1200 Oak Street.")])
        order = self.store.get_order("10001")
        self.assertEqual(order.status, "NEW")
        self.assertEqual(order.street, "1200 OAK ST")
        self.assertEqual(order.entered["street"], "1200 Oak Street.")
        self.assertEqual(order.entered["weight_lb"], "1800.0")
        self.assertEqual(kinds(self.store, "10001"), ["ARRIVED", "CLEANED"])

    def test_missing_decimal_fixed_priced_and_booked(self):
        engine = self.engine()
        engine.ingest([make_order(weight_lb=18000.0)])
        engine.tick()
        order = self.store.get_order("10001")
        self.assertEqual(order.status, BOOKED)
        self.assertEqual(order.weight_lb, 1800.0)
        [fix] = self.store.fixes("10001")
        self.assertEqual(fix["code"], "WEIGHT_DECIMAL")
        self.assertEqual((fix["before"], fix["after"]), (18000.0, 1800.0))
        self.assertGreater(order.entered_price, order.price)
        self.assertEqual(self.store.bookings()[0]["entered_price"], order.entered_price)
        fix_event = [e for e in self.store.events("10001") if e["kind"] == "FIX"][0]
        self.assertIn("18000", fix_event["message"])
        self.assertIn("1800", fix_event["message"])
        self.assertEqual(len(fix_event["data"]["evidence"]), 2)

    def test_new_destination_queued_with_both_prices(self):
        engine = self.engine()
        engine.ingest([make_order(street="500 MAIN ST", city="APPLETON", zip="54911")])
        counts = engine.tick()
        order = self.store.get_order("10001")
        self.assertEqual(order.status, NEEDS_YOU)
        self.assertEqual(order.reason_code, "ADDR_NEW_DESTINATION")
        self.assertEqual({o["label"] for o in order.options}, {"As ordered", "Suggested address"})
        self.assertTrue(all(o["price"] > 0 for o in order.options))
        self.assertNotIn("ADDR_NEW_DESTINATION", order.reason_text)
        self.assertEqual(order.suggestion["field"], "address")
        self.assertTrue(order.evidence)
        self.assertIn("NEEDS_YOU", kinds(self.store, "10001"))
        self.assertEqual(counts["needs_you"], 1)
        self.assertEqual(self.store.bookings(), [])

    def test_identical_duplicate_dropped(self):
        engine = self.engine()
        engine.ingest([make_order(), make_order()])
        engine.tick()
        statuses = {o.order_id: o.status for o in self.store.orders()}
        # The later arrival is the copy; the first one keeps its booking.
        self.assertEqual(statuses, {"10001": BOOKED, "10001#2": DROPPED})
        self.assertIn("DROPPED", kinds(self.store, "10001#2"))
        self.assertEqual(len(self.store.bookings()), 1)

    def test_duplicate_of_a_dropped_copy_is_compared_with_the_live_order(self):
        engine = self.engine()
        engine.ingest([make_order(), make_order()])
        engine.tick()
        engine.ingest([make_order()])
        engine.tick()
        self.assertEqual(self.store.get_order("10001#3").status, DROPPED)

    def test_declined_then_rebooked_logged(self):
        engine = self.engine(DeclineFirst())
        engine.ingest([make_order()])
        engine.tick()
        order = self.store.get_order("10001")
        self.assertEqual(order.status, BOOKED)
        events = kinds(self.store, "10001")
        self.assertEqual(events.count("DECLINED"), 1)
        self.assertEqual(events.count("OFFERED"), 2)
        self.assertGreaterEqual(order.price, order.benchmark)
        first_offer = next(e for e in self.store.events("10001") if e["kind"] == "OFFERED")
        self.assertIsInstance(first_offer["data"]["price"], float)  # the report's cost of declines reads it

    def test_no_alerts_for_handled_orders(self):
        engine = self.engine()
        engine.ingest([
            make_order(po_number="10001", weight_lb=18000.0),
            make_order(po_number="10002", street="1200 OKA ST"),
            make_order(po_number="10003", weight_lb=816.5),  # entered in kg
        ])
        counts = engine.tick()
        self.assertEqual(self.store.orders(NEEDS_YOU), [])
        self.assertEqual(counts, {"processed": 3, "booked": 3, "needs_you": 0})
        self.assertEqual(len(self.store.fixes()), 3)

    def test_blocked_by_rules_goes_to_needs_you_in_plain_english(self):
        engine = self.engine()
        engine.ingest([make_order(due_date=date(2026, 7, 20))])  # due before it ships
        engine.tick()
        order = self.store.get_order("10001")
        self.assertEqual(order.status, NEEDS_YOU)
        self.assertEqual(order.reason_code, "DATES_BACKWARDS")
        self.assertEqual(order.reason_text, REASON_TEXT["DATES_BACKWARDS"])

    def test_unpriceable_order_never_blocks_the_others(self):
        engine = self.engine()
        engine.ingest([
            make_order(),
            make_order(po_number="20001", zip="99999",
                       confirmed={"ADDR_ZIP_WRONG", "ADDR_NEW_DESTINATION"}),
            make_order(po_number="20002", sku="NOPE", confirmed={"SKU_UNKNOWN"}),
        ])
        counts = engine.tick()
        self.assertEqual(counts, {"processed": 3, "booked": 1, "needs_you": 2})
        self.assertEqual(self.store.get_order("10001").status, BOOKED)
        bad_zip = self.store.get_order("20001")
        self.assertEqual(bad_zip.status, NEEDS_YOU)
        self.assertEqual(bad_zip.reason_code, "UNPRICEABLE")
        self.assertIn("ZIP isn't in the ZIP table", bad_zip.evidence[0])
        bad_sku = self.store.get_order("20002")
        self.assertEqual(bad_sku.status, NEEDS_YOU)
        self.assertIn("product list", bad_sku.evidence[0])
        for order in (bad_zip, bad_sku):
            self.assertNotIn("Error", order.reason_text + " ".join(order.evidence))
        event = [e for e in self.store.events("20001") if e["kind"] == "NEEDS_YOU"][0]
        self.assertIn("99999", event["data"]["detail"])  # the exception text, for debugging only
        self.assertIn("Traceback", event["data"]["detail"])
        engine.tick()  # a later tick must not raise either

    def test_unpriceable_for_another_reason_gets_a_neutral_line(self):
        engine = self.engine()
        engine.ingest([make_order()])
        with mock.patch("freight_desk.engine.eligible_quotes", side_effect=ValueError("no rate band")):
            engine.tick()
        order = self.store.get_order("10001")
        self.assertEqual(order.reason_code, "UNPRICEABLE")
        self.assertEqual(order.evidence[0], "This order couldn't be priced")

    def test_pricing_guard_only_catches_value_errors(self):
        engine = self.engine()
        engine.ingest([make_order()])
        with mock.patch("freight_desk.engine.eligible_quotes", side_effect=RuntimeError("a real bug")):
            with self.assertRaises(RuntimeError):
                engine.tick()

    def test_pricing_both_ways_failure_still_queues_the_order(self):
        engine = self.engine()
        engine.ingest([make_order(street="500 MAIN ST", city="APPLETON", zip="54911")])
        with mock.patch.object(Engine, "_priced_both_ways", side_effect=ValueError("bad suggestion")):
            engine.tick()
        order = self.store.get_order("10001")
        self.assertEqual(order.status, NEEDS_YOU)
        self.assertEqual(order.reason_code, "ADDR_NEW_DESTINATION")
        self.assertEqual(order.options, [])
        event = [e for e in self.store.events("10001") if e["kind"] == "NEEDS_YOU"][0]
        self.assertIn("bad suggestion", event["data"]["detail"])

    def test_a_rule_crash_queues_that_order_only(self):
        engine = self.engine()
        engine.ingest([make_order(po_number="30001"), make_order(po_number="30002")])
        real = engine_module.run_order_checks

        def crash_on_one(order, ctx):
            if order.po_number == "30001":
                order.weight_lb = 1.0  # a half-done change must not be kept
                raise RuntimeError("rule blew up")
            return real(order, ctx)

        with mock.patch("freight_desk.engine.run_order_checks", side_effect=crash_on_one):
            counts = engine.tick()
        self.assertEqual(counts["booked"], 1)
        crashed = self.store.get_order("30001")
        self.assertEqual(crashed.status, NEEDS_YOU)
        self.assertEqual(crashed.weight_lb, 1800.0)
        self.assertNotIn("rule blew up", crashed.reason_text + " ".join(crashed.evidence))
        self.assertEqual(self.store.get_order("30002").status, BOOKED)
        self.assertEqual(crashed.reason_text, "Couldn't finish checking this order")
        event = [e for e in self.store.events("30001") if e["kind"] == "NEEDS_YOU"][0]
        self.assertIn("Traceback", event["data"]["detail"])
        self.assertIn("rule blew up", event["data"]["detail"])

    def test_suggestion_for_another_reason_is_left_off(self):
        outcome = CheckOutcome(
            unresolved=[
                Failure("ADDR_NEW_DESTINATION", None, "New destination for customer C001"),
                Failure("WEIGHT_PALLET_MISMATCH", "pallets", "Weight and pallets disagree"),
            ],
            suggestion=Fix("WEIGHT_PALLET_MISMATCH", "pallets", 3, 4, ["one", "two"]),
        )
        engine = self.engine()
        engine.ingest([make_order(street="500 MAIN ST", city="APPLETON", zip="54911")])
        with mock.patch("freight_desk.engine.run_order_checks", return_value=outcome):
            engine.tick()
        order = self.store.get_order("10001")
        self.assertEqual(order.reason_code, "ADDR_NEW_DESTINATION")
        self.assertIsNone(order.suggestion)
        self.assertEqual([o["label"] for o in order.options], ["As ordered"])

    def test_unbooked_order_carries_no_entered_price(self):
        class DeclineAll:
            def responds(self, po_number, carrier_id):
                return "decline"

        engine = self.engine(DeclineAll())
        engine.ingest([make_order(entered_price=999.0)])
        engine.tick()
        self.assertIsNone(self.store.get_order("10001").entered_price)

    def test_no_carrier_under_cap_lists_priced_options(self):
        class DeclineAll:
            def responds(self, po_number, carrier_id):
                return "decline"

        engine = self.engine(DeclineAll())
        engine.ingest([make_order()])
        engine.tick()
        order = self.store.get_order("10001")
        self.assertEqual(order.reason_code, "NO_CARRIER_UNDER_CAP")
        self.assertEqual(len(order.options), 3)
        self.assertEqual(kinds(self.store, "10001").count("DECLINED"), 3)
        prices = [o["price"] for o in order.options]
        self.assertEqual(prices, sorted(prices))
        self.assertTrue(all(isinstance(o["ship_date"], str) for o in order.options))


class ReasonTextTests(unittest.TestCase):
    def test_every_failure_code_has_plain_english(self):
        statuses = {name for name, value in vars(models).items() if isinstance(value, str) and value == name}
        codes = {"COULD_NOT_SETTLE", engine_module.FIX_UNDONE, engine_module.CHECK_FAILED, engine_module.UNPRICEABLE}
        for module in (address, weight, dates_rules, duplicates, carriers, pricing):
            codes |= {name for name, value in vars(module).items() if isinstance(value, str) and value == name}
        codes -= statuses  # order statuses imported into these modules are not failure codes
        self.assertIn("NO_CARRIER_UNDER_CAP", codes)
        for code in codes:
            self.assertIn(code, REASON_TEXT, code)
            self.assertNotIn(code, REASON_TEXT[code])
            self.assertNotIn("_", REASON_TEXT[code])

    def test_unknown_code_never_shows_the_code(self):
        self.assertNotIn("SOMETHING_NEW", reason_text("SOMETHING_NEW"))


class RoundResultIdTests(unittest.TestCase):
    def test_round_results_carry_the_order_id(self):
        first = make_order(order_id="10001")
        second = make_order(order_id="10001#2")
        results = book_round([first, second], make_ctx(), MemoryCapacity(), AlwaysAccept())
        self.assertEqual(sorted(r.order_id for r in results), ["10001", "10001#2"])


if __name__ == "__main__":
    unittest.main()
