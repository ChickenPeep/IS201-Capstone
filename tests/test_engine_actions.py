from __future__ import annotations

import unittest
from datetime import date, datetime

from freight_desk.carriers import AlwaysAccept
from freight_desk.engine import Engine
from freight_desk.models import BOOKED, CANCELLED, HELD, NEEDS_YOU
from freight_desk.settings import Settings
from freight_desk.store import Store
from tests.helpers import c003_order, fixture_reference, make_order


class StubClock:
    """A clock fixed at 2026-07-28 08:00."""

    def __init__(self) -> None:
        self.today = date(2026, 7, 28)

    def now(self) -> datetime:
        """Return the fixed time."""
        return datetime(2026, 7, 28, 8, 0)


class DeclineAll:
    """Responses where every carrier declines every offer."""

    def responds(self, po_number, carrier_id):
        """Always return "decline"."""
        return "decline"


NEW_PLACE = dict(street="500 MAIN ST", city="APPLETON", zip="54911")


class ActionTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)

    def engine(self, responses=None, settings=None):
        """Build an engine over the fixture reference, the stub clock and the given responses and settings."""
        return Engine(fixture_reference(), settings or Settings(coordinator_name="Dana"), self.store,
                      responses or AlwaysAccept(), StubClock())

    def queued_new_destination(self, engine):
        """Ingest and tick one order to an address the customer has never used, and return it."""
        engine.ingest([make_order(**NEW_PLACE)])
        engine.tick()
        order = self.store.get_order("10001")
        self.assertEqual(order.reason_code, "ADDR_NEW_DESTINATION")
        return order

    def assert_decision(self, action):
        """Check the last decision is this action, by the configured coordinator, with a DECISION event."""
        decision = self.store.decisions("10001")[-1]
        self.assertEqual(decision["action"], action)
        self.assertEqual(decision["who"], "Dana")
        self.assertTrue(decision["detail"])
        self.assertIn("DECISION", [e["kind"] for e in self.store.events("10001")])

    # ------------------------------------------------------------ suggestions and confirmations

    def test_accept_suggestion_books_at_usual_address(self):
        engine = self.engine()
        self.queued_new_destination(engine)
        engine.accept_suggestion("10001")
        order = self.store.get_order("10001")
        self.assertEqual(order.status, BOOKED)
        self.assertEqual((order.street, order.zip), ("1200 OAK ST", "54901"))
        self.assertIsNone(order.suggestion)
        self.assert_decision("accept_suggestion")

    def test_accept_without_a_suggestion_is_refused(self):
        engine = self.engine()
        engine.ingest([make_order(due_date=date(2026, 7, 20))])  # dates backwards: nothing to suggest
        engine.tick()
        with self.assertRaises(ValueError):
            engine.accept_suggestion("10001")
        self.assertEqual(self.store.decisions(), [])

    def test_confirm_books_as_ordered(self):
        engine = self.engine()
        self.queued_new_destination(engine)
        engine.confirm("10001", "ADDR_NEW_DESTINATION")
        order = self.store.get_order("10001")
        self.assertEqual(order.status, BOOKED)
        self.assertEqual(order.street, "500 MAIN ST")
        self.assertIn("ADDR_NEW_DESTINATION", order.confirmed)
        self.assert_decision("confirm")

    # ------------------------------------------------------------ editing a field

    def test_edit_to_bad_value_returns_to_queue_with_new_reason(self):
        engine = self.engine()
        self.queued_new_destination(engine)
        engine.edit_field("10001", "zip", "54931")
        order = self.store.get_order("10001")
        self.assertEqual(order.status, NEEDS_YOU)
        self.assertEqual(order.reason_code, "ADDR_ZIP_WRONG")
        self.assertEqual(order.zip, "54931")
        self.assert_decision("edit_field")

    def test_edit_parses_like_intake_and_books(self):
        engine = self.engine()
        engine.ingest([make_order(weight_lb=None, pallets=None)])
        engine.tick()
        self.assertEqual(self.store.get_order("10001").reason_code, "WEIGHT_MISSING")
        engine.edit_field("10001", "weight_lb", "1,800 lbs")
        order = self.store.get_order("10001")
        self.assertEqual(order.weight_lb, 1800.0)
        self.assertEqual(order.status, BOOKED)

    def test_edit_cleans_text_like_intake(self):
        engine = self.engine()
        self.queued_new_destination(engine)
        engine.edit_field("10001", "street", "1200 Oak Street.")
        engine.edit_field("10001", "zip", "54901")
        engine.edit_field("10001", "city", "Oshkosh")
        order = self.store.get_order("10001")
        self.assertEqual((order.street, order.city, order.zip), ("1200 OAK ST", "OSHKOSH", "54901"))
        self.assertEqual(order.status, BOOKED)

    def test_editing_the_address_drops_address_confirmations(self):
        engine = self.engine()
        self.queued_new_destination(engine)
        engine.confirm("10001", "ADDR_NEW_DESTINATION")
        self.assertEqual(self.store.get_order("10001").status, BOOKED)
        engine.edit_field("10001", "street", "700 Elm St")  # another address this customer never used
        order = self.store.get_order("10001")
        self.assertEqual(order.status, NEEDS_YOU)
        self.assertEqual(order.reason_code, "ADDR_NEW_DESTINATION")
        self.assertNotIn("ADDR_NEW_DESTINATION", order.confirmed)
        self.assertEqual(self.store.bookings(), [])

    def test_editing_the_weight_keeps_address_confirmations(self):
        engine = self.engine()
        self.queued_new_destination(engine)
        engine.confirm("10001", "ADDR_NEW_DESTINATION")
        engine.edit_field("10001", "weight_lb", "1750")
        order = self.store.get_order("10001")
        self.assertEqual(order.status, BOOKED)
        self.assertEqual(order.weight_lb, 1750.0)
        self.assertIn("ADDR_NEW_DESTINATION", order.confirmed)

    def test_each_edit_clears_only_its_own_family(self):
        engine = self.engine()
        engine.ingest([make_order(due_date=date(2026, 7, 20))])
        engine.tick()
        families = {"ADDR_NEW_DESTINATION", "CUSTOMER_UNKNOWN", "WEIGHT_UNITS", "SKU_UNKNOWN",
                    "SHIP_DATE_PAST", "DUPLICATE_PO"}
        order = self.store.get_order("10001")
        order.confirmed = set(families)
        self.store.save_order(order)
        engine.edit_field("10001", "due_date", "2026-08-20")
        self.assertEqual(self.store.get_order("10001").confirmed, families - {"SHIP_DATE_PAST"})
        engine.edit_field("10001", "sku", "PAP-100")
        self.assertEqual(self.store.get_order("10001").confirmed,
                         {"ADDR_NEW_DESTINATION", "CUSTOMER_UNKNOWN", "DUPLICATE_PO"})
        engine.edit_field("10001", "customer_id", "C001")
        self.assertEqual(self.store.get_order("10001").confirmed, {"DUPLICATE_PO"})

    def test_every_rule_code_belongs_to_one_edit_family(self):
        from freight_desk import engine as engine_module
        from freight_desk.rules import address, dates_rules, weight
        for module in (address, weight, dates_rules):
            codes = {v for k, v in vars(module).items() if isinstance(v, str) and v == k}
            for code in codes:
                owners = [fields for fields, family in engine_module.CONFIRMATION_FAMILIES if code in family]
                self.assertEqual(len(owners), 1, code)

    def test_edit_to_unreadable_value_changes_nothing(self):
        engine = self.engine()
        engine.ingest([make_order(weight_lb=None)])
        engine.tick()
        before = self.store.get_order("10001")
        for field, raw in (("weight_lb", "heavy"), ("pallets", "2.5"), ("ship_date", "next week"), ("city", "  ")):
            with self.assertRaises(ValueError) as caught:
                engine.edit_field("10001", field, raw)
            self.assertNotIn("_", str(caught.exception))  # a plain message, never a field code
        with self.assertRaises(ValueError):
            engine.edit_field("10001", "colour", "red")
        self.assertEqual(self.store.get_order("10001"), before)
        self.assertEqual(self.store.decisions(), [])

    # ------------------------------------------------------------ choosing a carrier

    def test_choose_carrier_over_cap_books_and_logs_decision(self):
        # A 0% cap puts every carrier but the cheapest above it.
        engine = self.engine(DeclineAll(), Settings(coordinator_name="Dana", price_cap_pct=0.0))
        engine.ingest([make_order()])
        engine.tick()
        order = self.store.get_order("10001")
        self.assertEqual(order.reason_code, "NO_CARRIER_UNDER_CAP")
        over = [o for o in order.options if o["above_cap"]]
        self.assertTrue(over, "the fixture should price at least one carrier above the cap")
        pick = over[-1]
        engine.choose_carrier("10001", pick["carrier_id"])
        order = self.store.get_order("10001")
        self.assertEqual(order.status, BOOKED)
        self.assertEqual(order.carrier_id, pick["carrier_id"])
        self.assertEqual(order.price, pick["price"])
        [booking] = self.store.bookings()
        self.assertEqual(booking["carrier_id"], pick["carrier_id"])
        self.assertEqual(self.store.used(pick["carrier_id"], order.ship_date), 1)
        self.assert_decision("choose_carrier")
        decision = self.store.decisions("10001")[-1]
        self.assertIn(pick["carrier_name"], decision["detail"])
        self.assertIn("over the price cap by $", decision["detail"])

    def test_choose_a_full_carrier_is_refused(self):
        engine = self.engine(DeclineAll())
        engine.ingest([make_order()])
        engine.tick()
        order = self.store.get_order("10001")
        pick = order.options[0]
        ship = date.fromisoformat(pick["ship_date"])
        for _ in range(5):
            self.store.take(pick["carrier_id"], ship)
        with self.assertRaisesRegex(ValueError, "^Carrier full: "):
            engine.choose_carrier("10001", pick["carrier_id"])
        self.assertEqual(self.store.get_order("10001").status, NEEDS_YOU)
        self.assertEqual(self.store.bookings(), [])
        self.assertEqual(self.store.decisions(), [])

    def test_choose_a_blocked_carrier_is_refused(self):
        engine = self.engine(DeclineAll())
        engine.ingest([make_order()])
        engine.tick()
        with self.assertRaisesRegex(ValueError, "Driftless Logistics can't take this order"):
            engine.choose_carrier("10001", "DRFT")
        self.assertEqual(self.store.decisions(), [])

    def test_choose_a_late_carrier_books_and_says_so(self):
        engine = self.engine()
        engine.ingest([c003_order()])  # due the day after it ships, two days' drive away
        engine.tick()
        order = self.store.get_order("10001")
        self.assertEqual(order.reason_code, "DEADLINE_UNREACHABLE")
        pick = order.options[0]
        engine.choose_carrier("10001", pick["carrier_id"])
        order = self.store.get_order("10001")
        self.assertEqual(order.status, BOOKED)
        self.assertIn("after the due date", self.store.decisions("10001")[-1]["detail"])

    def test_choose_carrier_refused_while_the_details_fail_the_checks(self):
        engine = self.engine()
        engine.ingest([make_order(due_date=date(2026, 7, 20))])  # due before it ships
        engine.tick()
        self.assertEqual(self.store.get_order("10001").reason_code, "DATES_BACKWARDS")
        with self.assertRaisesRegex(ValueError, "^Fix the order's details first: Due date before ship date"):
            engine.choose_carrier("10001", "BADG")
        self.assertEqual(self.store.get_order("10001").status, NEEDS_YOU)
        self.assertEqual(self.store.bookings(), [])
        self.assertEqual(self.store.decisions(), [])

    def test_choose_carrier_refused_for_an_unconfirmed_new_destination(self):
        engine = self.engine()
        self.queued_new_destination(engine)
        with self.assertRaisesRegex(ValueError, "^Fix the order's details first: "):
            engine.choose_carrier("10001", "BADG")
        engine.hold("10001")
        with self.assertRaisesRegex(ValueError, "^Fix the order's details first: "):
            engine.choose_carrier("10001", "BADG")
        self.assertEqual(self.store.bookings(), [])

    # ------------------------------------------------------------ hold, release, cancel

    def test_hold_release_cancel(self):
        engine = self.engine()
        self.queued_new_destination(engine)
        engine.hold("10001")
        self.assertEqual(self.store.get_order("10001").status, HELD)
        self.assert_decision("hold")
        engine.tick()
        self.assertEqual(self.store.get_order("10001").status, HELD)  # the loop leaves a held order alone
        engine.release("10001")
        order = self.store.get_order("10001")
        self.assertEqual(order.status, NEEDS_YOU)
        self.assertEqual(order.reason_code, "ADDR_NEW_DESTINATION")
        self.assert_decision("release")
        engine.cancel("10001")
        self.assertEqual(self.store.get_order("10001").status, CANCELLED)
        self.assert_decision("cancel")
        with self.assertRaises(ValueError):
            engine.release("10001")

    def test_a_held_order_released_goes_back_into_the_flow_and_books(self):
        engine = self.engine()
        engine.ingest([make_order()])
        engine.tick()
        self.assertEqual(self.store.get_order("10001").status, BOOKED)
        engine.hold("10001")
        self.assertEqual(self.store.get_order("10001").status, HELD)
        self.assertEqual(self.store.bookings(), [])
        release = next(o for o in engine.options_for("10001") if o["action"] == "release")
        self.assertTrue(release.get("primary"))
        getattr(engine, release["action"])("10001", **release["args"])
        order = self.store.get_order("10001")
        self.assertEqual(order.status, BOOKED)
        self.assertEqual(len(self.store.bookings()), 1)
        self.assertEqual(self.store.decisions("10001")[-1]["action"], "release")

    def test_cancel_a_booked_order_gives_the_slot_back(self):
        engine = self.engine()
        engine.ingest([make_order()])
        engine.tick()
        order = self.store.get_order("10001")
        carrier, ship = order.carrier_id, order.ship_date
        self.assertEqual(self.store.used(carrier, ship), 1)
        engine.cancel("10001")
        self.assertEqual(self.store.get_order("10001").status, CANCELLED)
        self.assertEqual(self.store.bookings(), [])
        self.assertEqual(self.store.used(carrier, ship), 0)

    # ------------------------------------------------------------ duplicates and confirmations

    def test_a_different_copy_can_be_booked_as_a_separate_order(self):
        engine = self.engine()
        engine.ingest([make_order(), make_order(pallets=4, weight_lb=2400.0)])
        engine.tick()
        copy = self.store.get_order("10001#2")
        self.assertEqual(copy.reason_code, "DUPLICATE_PO")
        options = engine.options_for("10001#2")
        self.assertEqual(options[0]["label"], "Book as a separate order")
        self.assertEqual((options[0]["action"], options[0]["args"]), ("confirm", {"code": "DUPLICATE_PO"}))
        self.assertTrue(options[0].get("primary"))
        engine.confirm("10001#2", "DUPLICATE_PO")
        self.assertEqual(self.store.get_order("10001#2").status, BOOKED)
        self.assertEqual(len(self.store.bookings()), 2)

    def test_a_cancelled_original_no_longer_makes_a_duplicate(self):
        engine = self.engine()
        engine.ingest([make_order(), make_order(pallets=4, weight_lb=2400.0)])
        engine.tick()
        self.assertEqual(self.store.get_order("10001#2").reason_code, "DUPLICATE_PO")
        engine.cancel("10001")
        engine.hold("10001#2")
        engine.release("10001#2")
        copy = self.store.get_order("10001#2")
        self.assertEqual(copy.status, BOOKED)
        self.assertNotIn("DUPLICATE_PO", copy.confirmed)

    def test_edits_never_rewrite_what_was_entered(self):
        engine = self.engine()
        self.queued_new_destination(engine)
        entered = dict(self.store.get_order("10001").entered)
        engine.edit_field("10001", "street", "1200 Oak St")
        self.assertEqual(self.store.get_order("10001").entered, entered)

    def test_confirm_refuses_codes_that_are_not_rule_problems(self):
        engine = self.engine()
        self.queued_new_destination(engine)
        for code in ("UNPRICEABLE", "CHECK_FAILED", "FIX_UNDONE", "NO_CARRIER_UNDER_CAP", "SCHOOL_CLOSED",
                     "COULD_NOT_SETTLE", "SOMETHING_ELSE", ""):
            with self.assertRaises(ValueError, msg=code):
                engine.confirm("10001", code)
        self.assertEqual(self.store.get_order("10001").confirmed, set())
        self.assertEqual(self.store.decisions(), [])

    # ------------------------------------------------------------ undoing an automatic fix

    def test_undo_fix_unbooks_and_blocks(self):
        engine = self.engine()
        engine.ingest([make_order(weight_lb=18000.0)])
        engine.tick()
        order = self.store.get_order("10001")
        self.assertEqual(order.status, BOOKED)
        carrier, ship = order.carrier_id, order.ship_date
        [fix] = self.store.fixes("10001")

        engine.undo_fix("10001", fix["id"])
        order = self.store.get_order("10001")
        self.assertEqual(order.status, NEEDS_YOU)
        self.assertEqual(order.reason_code, "FIX_UNDONE")
        self.assertEqual(order.weight_lb, 18000)
        self.assertIn("WEIGHT_DECIMAL", order.blocked_fixes)
        self.assertTrue(any("18000" in line for line in order.evidence))
        self.assertTrue(any("1800" in line and "18000" not in line for line in order.evidence))
        self.assertIsNone(order.carrier_id)
        self.assertEqual(self.store.bookings(), [])
        self.assertEqual(self.store.used(carrier, ship), 0)
        self.assertTrue(self.store.fixes("10001")[0]["undone"])
        self.assert_decision("undo_fix")

        engine.tick()
        self.assertEqual(self.store.get_order("10001").weight_lb, 18000)
        # Even sent back through the checks, the undone fix is never applied again.
        engine.hold("10001")
        engine.release("10001")
        order = self.store.get_order("10001")
        self.assertEqual(order.weight_lb, 18000)
        self.assertEqual(order.status, NEEDS_YOU)
        self.assertEqual(len(self.store.fixes("10001")), 1)

    def test_undo_twice_is_refused(self):
        engine = self.engine()
        engine.ingest([make_order(weight_lb=18000.0)])
        engine.tick()
        [fix] = self.store.fixes("10001")
        engine.undo_fix("10001", fix["id"])
        with self.assertRaises(ValueError):
            engine.undo_fix("10001", fix["id"])

    def test_after_undo_the_coordinator_can_take_the_fixed_value_back(self):
        engine = self.engine()
        engine.ingest([make_order(weight_lb=18000.0)])
        engine.tick()
        [fix] = self.store.fixes("10001")
        engine.undo_fix("10001", fix["id"])
        labels = {o["label"]: o for o in engine.options_for("10001")}
        use_fixed = next(o for label, o in labels.items() if label.startswith("Use"))
        self.assertIn("1800", use_fixed["label"])
        keep = next(o for label, o in labels.items() if label.startswith("Keep"))
        self.assertIn("18000", keep["label"])
        getattr(engine, use_fixed["action"])("10001", **use_fixed["args"])
        order = self.store.get_order("10001")
        self.assertEqual(order.weight_lb, 1800.0)
        self.assertEqual(order.status, BOOKED)

    def test_after_undoing_a_fix_that_filled_a_blank_the_fixed_value_is_recommended(self):
        for field, blank in (("due_date", None), ("weight_lb", None), ("city", "")):
            with self.subTest(field=field):
                self.store = Store(":memory:")
                engine = self.engine()
                engine.ingest([make_order(**{field: blank})])
                engine.tick()
                [fix] = self.store.fixes("10001")
                engine.undo_fix("10001", fix["id"])
                options = engine.options_for("10001")
                [primary] = [o for o in options if o.get("primary")]
                self.assertTrue(primary["label"].startswith("Use the fixed"), primary["label"])
                self.assertEqual(options[0], primary)
                self.assertFalse(any(o["label"].startswith("Keep") for o in options), "a blank can't be kept")
                self.assertEqual([o["action"] for o in options[1:]], ["edit_field", "hold", "cancel"])
                getattr(engine, primary["action"])("10001", **primary["args"])
                self.assertEqual(self.store.get_order("10001").status, BOOKED)
                self.store.close()

    def test_after_undoing_a_fix_that_replaced_a_zero_weight_the_fixed_weight_is_recommended(self):
        engine = self.engine()
        engine.ingest([make_order(weight_lb=0.0)])
        engine.tick()
        [fix] = self.store.fixes("10001")
        self.assertEqual(fix["code"], "WEIGHT_MISSING")
        engine.undo_fix("10001", fix["id"])
        options = engine.options_for("10001")
        [primary] = [o for o in options if o.get("primary")]
        self.assertEqual(primary["label"], "Use the fixed weight, 1800")
        self.assertFalse(any(o["label"].startswith("Keep") for o in options), "0 lb can't be kept")
        self.assertEqual([o["action"] for o in options], ["accept_suggestion", "edit_field", "hold", "cancel"])
        with self.assertRaises(ValueError) as refused:  # an old screen still holding the Keep choice
            engine.confirm("10001", fix["code"])
        self.assertIn("can't be kept", str(refused.exception))
        order = self.store.get_order("10001")
        self.assertEqual((order.status, order.weight_lb, self.store.bookings()), (NEEDS_YOU, 0.0, []))

    def test_after_undoing_a_fix_that_replaced_zero_pallets_the_fixed_count_is_recommended(self):
        engine = self.engine()
        engine.ingest([make_order(pallets=0)])
        engine.tick()
        [fix] = self.store.fixes("10001")
        self.assertEqual(fix["code"], "PALLETS_MISSING")
        engine.undo_fix("10001", fix["id"])
        options = engine.options_for("10001")
        [primary] = [o for o in options if o.get("primary")]
        self.assertEqual(primary["label"], "Use the fixed pallets, 3")
        self.assertFalse(any(o["label"].startswith("Keep") for o in options), "0 pallets can't be kept")
        with self.assertRaises(ValueError):
            engine.confirm("10001", fix["code"])
        self.assertEqual(self.store.bookings(), [])

    def test_after_undoing_a_fix_that_changed_a_value_keeping_it_is_still_recommended(self):
        engine = self.engine()
        engine.ingest([make_order(weight_lb=18000.0)])
        engine.tick()
        [fix] = self.store.fixes("10001")
        engine.undo_fix("10001", fix["id"])
        [primary] = [o for o in engine.options_for("10001") if o.get("primary")]
        self.assertEqual(primary["label"], "Keep the weight as 18000")

    def test_an_undone_fix_with_no_value_either_side_recommends_edit(self):
        from freight_desk import engine as engine_module
        order = make_order(due_date=None)
        order.order_id, order.status, order.reason_code = "10001", NEEDS_YOU, engine_module.FIX_UNDONE
        order.suggestion = {"code": "DUE_DATE_MISSING", "field": "due_date", "before": None, "after": None,
                            "evidence": []}
        self.store.save_order(order)
        options = self.engine().options_for(order.order_id)
        [primary] = [o for o in options if o.get("primary")]
        self.assertEqual(primary["action"], "edit_field")

    def test_undo_refused_when_the_field_changed_after_the_fix(self):
        engine = self.engine()
        engine.ingest([make_order(weight_lb=18000.0)])
        engine.tick()
        [fix] = self.store.fixes("10001")
        engine.edit_field("10001", "weight_lb", "1750")
        with self.assertRaisesRegex(ValueError, "^This field was changed after the fix"):
            engine.undo_fix("10001", fix["id"])
        self.assertFalse(self.store.fixes("10001")[0]["undone"])
        self.assertEqual(self.store.get_order("10001").weight_lb, 1750.0)

    def past_ship_date_booked(self, engine):
        """Book an order whose past ship date (7/20) was fixed to 7/29 and then moved to 7/30 for the closure."""
        engine.ingest([make_order(ship_date=date(2026, 7, 20))])
        engine.tick()
        order = self.store.get_order("10001")
        [fix] = self.store.fixes("10001")
        self.assertEqual((fix["field"], fix["before"], fix["after"]), ("ship_date", date(2026, 7, 20), date(2026, 7, 29)))
        self.assertEqual((order.status, order.ship_date), (BOOKED, date(2026, 7, 30)))
        self.assertEqual(order.requested_ship_date, date(2026, 7, 29))
        return order, fix

    def test_undo_refused_after_the_ship_date_was_edited(self):
        engine = self.engine()
        _, fix = self.past_ship_date_booked(engine)
        engine.edit_field("10001", "ship_date", "2026-08-05")
        edited = self.store.get_order("10001")
        self.assertEqual(edited.status, BOOKED)
        self.assertEqual(edited.requested_ship_date or edited.ship_date, date(2026, 8, 5))  # the edit stuck
        with self.assertRaisesRegex(ValueError, "^This field was changed after the fix"):
            engine.undo_fix("10001", fix["id"])
        self.assertEqual(self.store.get_order("10001"), edited)
        self.assertFalse(self.store.fixes("10001")[0]["undone"])
        self.assertEqual(len(self.store.bookings()), 1)

    def test_undo_a_ship_date_fix_on_a_closure_shifted_booking(self):
        engine = self.engine()
        order, fix = self.past_ship_date_booked(engine)
        carrier = order.carrier_id
        engine.undo_fix("10001", fix["id"])
        order = self.store.get_order("10001")
        self.assertEqual(order.status, NEEDS_YOU)
        self.assertEqual(order.reason_code, "FIX_UNDONE")
        self.assertEqual(order.ship_date, date(2026, 7, 20))
        self.assertIsNone(order.requested_ship_date)
        self.assertEqual(self.store.used(carrier, date(2026, 7, 30)), 0)
        self.assertEqual(self.store.bookings(), [])
        decision = self.store.decisions("10001")[-1]["detail"]
        self.assertIn("2026-07-20", decision)
        self.assertIn("2026-07-29", decision)

    def test_hold_puts_back_the_requested_ship_date_and_undo_still_works(self):
        engine = self.engine()
        _, fix = self.past_ship_date_booked(engine)
        engine.hold("10001")
        order = self.store.get_order("10001")
        self.assertEqual(order.ship_date, date(2026, 7, 29))
        self.assertIsNone(order.requested_ship_date)
        engine.undo_fix("10001", fix["id"])
        self.assertEqual(self.store.get_order("10001").ship_date, date(2026, 7, 20))

    # ------------------------------------------------------------ the options a queue item offers

    def test_options_for_new_destination(self):
        engine = self.engine()
        self.queued_new_destination(engine)
        options = engine.options_for("10001")
        labels = [o["label"] for o in options]
        order = self.store.get_order("10001")
        prices = {o["label"]: o["price"] for o in order.options}
        self.assertEqual(labels[0], f"Book as ordered · ${prices['As ordered']:,.2f}")
        self.assertEqual(labels[1], f"Use suggested address · ${prices['Suggested address']:,.2f}")
        for label in ("Hold", "Cancel"):
            self.assertIn(label, labels)
        self.assertTrue(any(label.startswith("Edit") for label in labels))
        self.assertTrue(options[0].get("primary"))
        self.assertEqual(sum(1 for o in options if o.get("primary")), 1)
        self.assertEqual(labels[-2:], ["Hold", "Cancel"])
        for option in options:
            self.assertEqual(set(option) - {"primary"}, {"label", "action", "args"})
            self.assertTrue(callable(getattr(engine, option["action"])))
        book = options[0]
        self.assertEqual((book["action"], book["args"]), ("confirm", {"code": "ADDR_NEW_DESTINATION"}))

    def test_options_for_carriers_use_names_and_money(self):
        # A 0% cap means only the cheapest carrier was offered the order (and declined it).
        engine = self.engine(DeclineAll(), Settings(coordinator_name="Dana", price_cap_pct=0.0))
        engine.ingest([make_order()])
        engine.tick()
        order = self.store.get_order("10001")
        cheapest, second, _third = order.options
        options = engine.options_for("10001")
        carrier_options = [o for o in options if o["action"] == "choose_carrier"]
        self.assertEqual(len(carrier_options), 3)
        self.assertIs(options[0], carrier_options[0])
        self.assertEqual(options[0]["label"], f"Book {second['carrier_name']} ${second['price']:,.2f}")
        self.assertEqual(options[0]["args"], {"carrier_id": second["carrier_id"]})
        self.assertTrue(options[0].get("primary"))
        for option in carrier_options:
            self.assertNotIn(option["args"]["carrier_id"], option["label"])
        # With a 0% cap every carrier but the cheapest is above it; the GUI asks "are you sure?" for those.
        by_carrier = {o["args"]["carrier_id"]: o for o in carrier_options}
        self.assertNotIn("above_cap", by_carrier[cheapest["carrier_id"]])
        for option in (second, _third):
            self.assertIs(by_carrier[option["carrier_id"]]["above_cap"], True)

    def test_a_carrier_that_declined_is_labelled_and_never_primary(self):
        engine = self.engine(DeclineAll(), Settings(coordinator_name="Dana", price_cap_pct=0.0))
        engine.ingest([make_order()])
        engine.tick()
        cheapest = self.store.get_order("10001").options[0]
        carrier_options = [o for o in engine.options_for("10001") if o["action"] == "choose_carrier"]
        declined = carrier_options[-1]  # listed after every carrier that hasn't said no
        self.assertEqual(declined["args"], {"carrier_id": cheapest["carrier_id"]})
        self.assertEqual(declined["label"],
                         f"Book {cheapest['carrier_name']} ${cheapest['price']:,.2f} (declined earlier)")
        self.assertFalse(declined.get("primary"))
        self.assertEqual(sum(1 for o in carrier_options if "declined earlier" in o["label"]), 1)

    def test_when_every_carrier_declined_none_is_primary(self):
        engine = self.engine(DeclineAll())
        engine.ingest([make_order()])
        engine.tick()
        options = engine.options_for("10001")
        carrier_options = [o for o in options if o["action"] == "choose_carrier"]
        self.assertEqual(len(carrier_options), 3)
        self.assertTrue(all(o["label"].endswith(" (declined earlier)") for o in carrier_options))
        self.assertFalse(any(o.get("primary") for o in carrier_options))
        [primary] = [o for o in options if o.get("primary")]
        self.assertEqual(primary["action"], "edit_field")

    def test_options_for_a_held_order_offer_release(self):
        engine = self.engine()
        self.queued_new_destination(engine)
        engine.hold("10001")
        labels = [o["label"] for o in engine.options_for("10001")]
        self.assertEqual(labels[0], "Release")
        self.assertNotIn("Hold", labels)
        self.assertEqual(labels[-1], "Cancel")


if __name__ == "__main__":
    unittest.main()
