"""Tests for the sqlite store: orders, timeline, fixes, decisions, bookings, capacity and meta."""
from __future__ import annotations

import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

from freight_desk.models import BOOKED, NEEDS_YOU, READY, Fix, Quote
from freight_desk.store import Store
from tests.helpers import make_order

AT = datetime(2026, 7, 28, 9, 0)


def stored_order(order_id: str | None = None, **overrides):
    """Return a fixture order with an order_id (the PO number unless given)."""
    order = make_order(**overrides)
    order.order_id = order_id if order_id is not None else order.po_number
    return order


def make_quote(**overrides) -> Quote:
    """Return a simple workable quote."""
    values = dict(
        carrier_id="K1",
        price=412.5,
        breakdown={"base": 400.0, "fuel": 12.5},
        transit_days=2,
        ship_date=date(2026, 7, 29),
        delivery_date=date(2026, 7, 31),
    )
    values.update(overrides)
    return Quote(**values)


class StoreOrderTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")

    def tearDown(self):
        self.store.close()

    def test_order_round_trip(self):
        order = stored_order(
            status=NEEDS_YOU,
            reason_code="WEIGHT_MISMATCH",
            evidence=["a", "b"],
            confirmed={"ZIP_CITY"},
            blocked_fixes={"PALLETS"},
            entered={"weight_lb": "1,800"},
            requested_ship_date=date(2026, 7, 29),
        )
        self.store.save_order(order)
        self.assertEqual(self.store.get_order("10001"), order)
        self.assertEqual(self.store.get_order("10001").requested_ship_date, date(2026, 7, 29))

    def test_get_missing_order_is_none(self):
        self.assertIsNone(self.store.get_order("nope"))

    def test_save_twice_updates_in_place(self):
        order = stored_order()
        self.store.save_order(order)
        order.status = BOOKED
        order.carrier_id = "K1"
        self.store.save_order(order)
        self.assertEqual(len(self.store.orders()), 1)
        self.assertEqual(self.store.get_order("10001").status, BOOKED)
        self.assertEqual([o.order_id for o in self.store.orders(status=BOOKED)], ["10001"])

    def test_save_without_order_id_refused(self):
        with self.assertRaises(ValueError):
            self.store.save_order(make_order())

    def test_duplicate_po_stored_as_two_rows(self):
        first = stored_order("10001", school_name="Oak Ridge Elementary")
        second = stored_order("10001#2", school_name="Oak Ridge Elementary", pallets=5)
        self.store.save_order(first)
        self.store.save_order(second)
        rows = self.store.orders_with_po("10001")
        self.assertEqual([o.order_id for o in rows], ["10001", "10001#2"])
        self.assertEqual(rows[1].pallets, 5)
        self.assertEqual(self.store.get_order("10001#2"), second)
        self.assertEqual(self.store.get_order("10001"), first)

    def test_orders_with_po_oldest_first_even_after_update(self):
        self.store.save_order(stored_order("10001"))
        self.store.save_order(stored_order("10001#2"))
        older = self.store.get_order("10001")
        older.status = BOOKED
        self.store.save_order(older)
        self.assertEqual([o.order_id for o in self.store.orders_with_po("10001")], ["10001", "10001#2"])
        self.assertEqual(self.store.orders_with_po("99999"), [])

    def test_next_order_id(self):
        self.assertEqual(self.store.next_order_id("10001"), "10001")
        self.store.save_order(stored_order("10001"))
        self.assertEqual(self.store.next_order_id("10001"), "10001#2")
        self.store.save_order(stored_order("10001#2"))
        self.assertEqual(self.store.next_order_id("10001"), "10001#3")
        self.assertEqual(self.store.next_order_id("10002"), "10002")

    def test_next_order_id_goes_past_highest_suffix(self):
        self.store.save_order(stored_order("10001"))
        self.store.save_order(stored_order("10001#5"))
        self.assertEqual(self.store.next_order_id("10001"), "10001#6")

    def test_order_with_date_suggestion_round_trips(self):
        suggestion = Fix("SHIP_DATE", "ship_date", date(2026, 7, 2), date(2026, 7, 29), ["a", "b"]).__dict__
        order = stored_order(status=NEEDS_YOU, suggestion=dict(suggestion))
        self.store.save_order(order)
        restored = self.store.get_order("10001")
        self.assertEqual(restored, order)
        self.assertEqual(restored.suggestion["after"], date(2026, 7, 29))

    def test_needs_you_sorted_by_due_date_then_order_id(self):
        self.store.save_order(stored_order("30", po_number="30", status=NEEDS_YOU, due_date=date(2026, 8, 5)))
        self.store.save_order(stored_order("20", po_number="20", status=NEEDS_YOU, due_date=date(2026, 8, 7)))
        self.store.save_order(stored_order("10", po_number="10", status=NEEDS_YOU, due_date=date(2026, 8, 7)))
        self.store.save_order(stored_order("10#2", po_number="10", status=NEEDS_YOU, due_date=date(2026, 8, 5)))
        self.store.save_order(stored_order("05", po_number="05", status=READY, due_date=date(2026, 8, 1)))
        ids = [o.order_id for o in self.store.orders(status=NEEDS_YOU)]
        self.assertEqual(ids, ["10#2", "30", "10", "20"])

    def test_other_statuses_sorted_by_order_id(self):
        for oid in ["30", "10", "20"]:
            self.store.save_order(stored_order(oid, po_number=oid, due_date=date(2026, 8, int(oid) // 10)))
        self.assertEqual([o.order_id for o in self.store.orders()], ["10", "20", "30"])

    def test_search_is_case_insensitive_substring(self):
        self.store.save_order(stored_order("10001", school_name="Oak Ridge Elementary", zip="54901"))
        self.store.save_order(
            stored_order("10002", po_number="10002", school_name="Lincoln Middle", zip="54911", carrier_id="K7")
        )
        self.assertEqual([o.order_id for o in self.store.orders(search="oak rid")], ["10001"])
        self.assertEqual([o.order_id for o in self.store.orders(search="549")], ["10001", "10002"])
        self.assertEqual([o.order_id for o in self.store.orders(search="54911")], ["10002"])
        self.assertEqual([o.order_id for o in self.store.orders(search="k7")], ["10002"])
        self.assertEqual([o.order_id for o in self.store.orders(search="10002")], ["10002"])
        self.assertEqual(self.store.orders(search="zzz"), [])

    def test_search_matches_order_id_suffix_and_treats_wildcards_literally(self):
        self.store.save_order(stored_order("10001"))
        self.store.save_order(stored_order("10001#2"))
        self.assertEqual([o.order_id for o in self.store.orders(search="#2")], ["10001#2"])
        self.assertEqual(self.store.orders(search="%"), [])
        self.assertEqual(self.store.orders(search="_"), [])

    def test_search_and_status_combine(self):
        self.store.save_order(stored_order("10001", status=NEEDS_YOU))
        self.store.save_order(stored_order("10002", po_number="10002", status=BOOKED))
        self.assertEqual([o.order_id for o in self.store.orders(status=BOOKED, search="oak")], ["10002"])


class StoreHistoryTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.store.save_order(stored_order("10001"))
        self.store.save_order(stored_order("10001#2"))

    def tearDown(self):
        self.store.close()

    def test_events_oldest_first_per_order(self):
        self.store.add_event("10001", datetime(2026, 7, 28, 9, 5), "booked", "Booked with K1", {"price": 412.5})
        self.store.add_event("10001", datetime(2026, 7, 28, 9, 0), "arrived", "Order arrived")
        self.store.add_event("10001#2", datetime(2026, 7, 28, 9, 1), "arrived", "Second copy arrived")
        events = self.store.events("10001")
        self.assertEqual([e["kind"] for e in events], ["arrived", "booked"])
        self.assertEqual(events[0]["at"], datetime(2026, 7, 28, 9, 0))
        self.assertEqual(events[1]["data"], {"price": 412.5})
        self.assertIsNone(events[0]["data"])
        self.assertEqual(events[1]["po_number"], "10001")
        second = self.store.events("10001#2")
        self.assertEqual([e["message"] for e in second], ["Second copy arrived"])
        self.assertEqual(second[0]["po_number"], "10001")

    def test_every_timeline_at_once_matches_each_order_read_alone(self):
        self.store.add_event("10001", datetime(2026, 7, 28, 9, 5), "booked", "Booked with K1", {"price": 412.5})
        self.store.add_event("10001", datetime(2026, 7, 28, 9, 0), "arrived", "Order arrived")
        self.store.add_event("10001#2", datetime(2026, 7, 28, 9, 1), "arrived", "Second copy arrived")
        timelines = self.store.events_by_order()
        self.assertEqual(set(timelines), {"10001", "10001#2"})
        for order_id, events in timelines.items():
            self.assertEqual(events, self.store.events(order_id))

    def test_fix_round_trip_and_undo_flag(self):
        fix = Fix("WEIGHT_DECIMAL", "weight_lb", 18000.0, 1800.0, ["3 pallets x 600 lb", "past orders ~1,800 lb"])
        fix_id = self.store.add_fix("10001", AT, fix)
        other = Fix("ZIP_CITY", "zip", "54910", "54901", ["city is Oshkosh", "street is in 54901"])
        other_id = self.store.add_fix("10001#2", AT, other)
        self.assertNotEqual(fix_id, other_id)

        rows = self.store.fixes("10001")
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["id"], fix_id)
        self.assertEqual(row["code"], "WEIGHT_DECIMAL")
        self.assertEqual(row["field"], "weight_lb")
        self.assertEqual(row["before"], 18000.0)
        self.assertEqual(row["after"], 1800.0)
        self.assertEqual(row["evidence"], ["3 pallets x 600 lb", "past orders ~1,800 lb"])
        self.assertEqual(row["at"], AT)
        self.assertFalse(row["undone"])
        self.assertEqual(len(self.store.fixes()), 2)

        self.store.mark_fix_undone(fix_id)
        self.assertTrue(self.store.fixes("10001")[0]["undone"])
        self.assertEqual([f["id"] for f in self.store.fixes(include_undone=False)], [other_id])
        self.assertEqual(self.store.fixes("10001", include_undone=False), [])

    def test_date_field_fix_comes_back_as_dates(self):
        fix = Fix("SHIP_DATE", "ship_date", date(2026, 7, 2), date(2026, 7, 29), ["a", "b"])
        self.store.add_fix("10001", AT, fix)
        due = Fix("DUE_DATE_MISSING", "due_date", None, date(2026, 8, 20), ["a", "b"])
        self.store.add_fix("10001", AT, due)
        first, second = self.store.fixes("10001")
        self.assertEqual(first["before"], date(2026, 7, 2))
        self.assertEqual(first["after"], date(2026, 7, 29))
        self.assertIsNone(second["before"])
        self.assertEqual(second["after"], date(2026, 8, 20))

    def test_non_date_field_fix_keeps_text(self):
        fix = Fix("X", "street", "2026-07-02", "1200 OAK ST", ["a", "b"])
        self.store.add_fix("10001", AT, fix)
        self.assertEqual(self.store.fixes("10001")[0]["before"], "2026-07-02")

    def test_unknown_value_type_is_refused(self):
        with self.assertRaises(TypeError):
            self.store.add_event("10001", AT, "odd", "not storable", {"thing": object()})
        self.assertEqual(self.store.events("10001"), [])

    def test_mark_missing_fix_undone_raises(self):
        with self.assertRaises(KeyError):
            self.store.mark_fix_undone(999)

    def test_decisions(self):
        self.store.add_decision("10001", AT, "coordinator", "hold", "Waiting on the school")
        self.store.add_decision("10001#2", datetime(2026, 7, 28, 10, 0), "coordinator", "cancel", "Duplicate")
        self.assertEqual([d["action"] for d in self.store.decisions()], ["hold", "cancel"])
        only = self.store.decisions("10001#2")
        self.assertEqual(len(only), 1)
        self.assertEqual(only[0]["who"], "coordinator")
        self.assertEqual(only[0]["detail"], "Duplicate")
        self.assertEqual(only[0]["at"], datetime(2026, 7, 28, 10, 0))

    def test_bookings_add_replace_remove(self):
        self.store.add_booking("10001", make_quote(), 400.0, 410.0, AT)
        self.store.add_booking("10001#2", make_quote(carrier_id="K2", price=450.0), 400.0, None, AT)
        rows = self.store.bookings()
        self.assertEqual([b["order_id"] for b in rows], ["10001", "10001#2"])
        first = rows[0]
        self.assertEqual(first["po_number"], "10001")
        self.assertEqual(first["carrier_id"], "K1")
        self.assertEqual(first["ship_date"], date(2026, 7, 29))
        self.assertEqual(first["price"], 412.5)
        self.assertEqual(first["benchmark"], 400.0)
        self.assertEqual(first["entered_price"], 410.0)
        self.assertEqual(first["booked_at"], AT)
        self.assertIsNone(rows[1]["entered_price"])

        self.store.add_booking("10001", make_quote(carrier_id="K3", price=420.0), 400.0, 410.0, AT)
        self.assertEqual(len(self.store.bookings()), 2)
        self.assertEqual(self.store.bookings()[0]["carrier_id"], "K3")

        self.store.remove_booking("10001")
        self.assertEqual([b["order_id"] for b in self.store.bookings()], ["10001#2"])
        self.store.remove_booking("not-there")  # no error


class StoreCapacityAndMetaTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")

    def tearDown(self):
        self.store.close()

    def test_capacity_take_and_give_back_never_below_zero(self):
        day = date(2026, 7, 29)
        self.assertEqual(self.store.used("K1", day), 0)
        self.store.take("K1", day)
        self.store.take("K1", day)
        self.assertEqual(self.store.used("K1", day), 2)
        self.assertEqual(self.store.used("K1", date(2026, 7, 30)), 0)
        self.assertEqual(self.store.used("K2", day), 0)
        self.store.give_back("K1", day)
        self.assertEqual(self.store.used("K1", day), 1)
        self.store.give_back("K1", day)
        self.store.give_back("K1", day)
        self.assertEqual(self.store.used("K1", day), 0)
        self.store.give_back("K9", day)  # never taken
        self.assertEqual(self.store.used("K9", day), 0)
        self.store.take("K1", day)
        self.assertEqual(self.store.used("K1", day), 1)

    def test_meta(self):
        self.assertIsNone(self.store.get_meta("day"))
        self.assertEqual(self.store.get_meta("day", "none"), "none")
        self.store.set_meta("day", "2026-07-28")
        self.store.set_meta("day", "2026-07-29")
        self.assertEqual(self.store.get_meta("day"), "2026-07-29")


class StorePersistenceTests(unittest.TestCase):
    def test_data_survives_close_and_reopen(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "freight_desk.db"
            store = Store(path)
            order = stored_order("10001", status=BOOKED, carrier_id="K1")
            dup = stored_order("10001#2", status=NEEDS_YOU)
            store.save_order(order)
            store.save_order(dup)
            store.add_event("10001", AT, "booked", "Booked with K1")
            fix_id = store.add_fix("10001", AT, Fix("X", "weight_lb", 1, 2, ["a", "b"]))
            store.mark_fix_undone(fix_id)
            store.add_decision("10001#2", AT, "coordinator", "hold", "Waiting")
            store.add_booking("10001", make_quote(), 400.0, None, AT)
            store.take("K1", date(2026, 7, 29))
            store.set_meta("day", "2026-07-28")
            store.close()

            reopened = Store(str(path))
            try:
                self.assertEqual(reopened.get_order("10001"), order)
                self.assertEqual(reopened.get_order("10001#2"), dup)
                self.assertEqual(reopened.next_order_id("10001"), "10001#3")
                self.assertEqual(len(reopened.events("10001")), 1)
                self.assertTrue(reopened.fixes("10001")[0]["undone"])
                self.assertEqual(len(reopened.decisions("10001#2")), 1)
                self.assertEqual(len(reopened.bookings()), 1)
                self.assertEqual(reopened.used("K1", date(2026, 7, 29)), 1)
                self.assertEqual(reopened.get_meta("day"), "2026-07-28")
            finally:
                reopened.close()

    def test_context_manager_closes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fd.db"
            with Store(path) as store:
                store.set_meta("k", "v")
            with Store(path) as store:
                self.assertEqual(store.get_meta("k"), "v")


if __name__ == "__main__":
    unittest.main()
