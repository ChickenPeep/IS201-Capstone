from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from freight_desk.dates import (
    add_business_days,
    next_business_day,
    parse_date,
    subtract_business_days,
)
from freight_desk.models import BOOKED, NEEDS_YOU, Fix, Order
from freight_desk.settings import load_settings


class SettingsTests(unittest.TestCase):
    def _write(self, data: dict) -> Path:
        folder = Path(tempfile.mkdtemp())
        path = folder / "settings.json"
        path.write_text(json.dumps(data))
        return path

    def test_settings_defaults_and_override(self):
        settings = load_settings(self._write({"price_cap_pct": 15}))
        self.assertEqual(settings.price_cap_pct, 15)
        self.assertEqual(settings.ltl_max_lb, 12000)

    def test_settings_unknown_key_rejected(self):
        with self.assertRaises(ValueError):
            load_settings(self._write({"bogus": 1}))

    def test_reference_settings_file_loads(self):
        path = Path(__file__).resolve().parent.parent / "data" / "reference" / "settings.json"
        settings = load_settings(path)
        self.assertEqual(settings.warehouse_zip, "54956")
        self.assertEqual(settings.default_day, "summer_rush_day")
        self.assertEqual(settings.theme, "dispatch")

    def test_settings_theme_defaults_to_dispatch(self):
        settings = load_settings(self._write({}))
        self.assertEqual(settings.theme, "dispatch")


class ModelTests(unittest.TestCase):
    def test_fix_requires_two_evidence(self):
        with self.assertRaises(ValueError):
            Fix("X", "weight_lb", 1, 2, ["only one"])
        fix = Fix("X", "weight_lb", 1, 2, ["first", "second"])
        self.assertEqual(fix.after, 2)

    def test_order_round_trip(self):
        order = Order(
            po_number="PO-1001",
            customer_id="C001",
            school_name="Lincoln Elementary",
            street="12 Main St",
            city="Appleton",
            state="WI",
            zip="54911",
            sku="DESK-01",
            pallets=4,
            weight_lb=3200.0,
            order_value_usd=18500.0,
            ship_date=date(2026, 7, 28),
            due_date=date(2026, 8, 3),
            arrival_time="09:15",
            entered={"weight_lb": "3,200", "ship_date": "7/28/2026"},
            status=NEEDS_YOU,
            reason_code="WEIGHT_MISMATCH",
            reason_text="Weight does not match pallets.",
            evidence=["4 pallets x 800 lb", "past orders average 800 lb"],
            suggestion=Fix("WEIGHT_MISMATCH", "weight_lb", 32000, 3200, ["a", "b"]).__dict__,
            options=[
                {
                    "label": "Cheapest",
                    "carrier_id": "K1",
                    "price": 412.5,
                    "delivery_date": "2026-07-30",
                    "address": "12 Main St, Appleton, WI 54911",
                }
            ],
            confirmed={"ZIP_CITY", "ADDRESS"},
            blocked_fixes={"PALLETS"},
            carrier_id="K1",
            price=412.5,
            benchmark=400.0,
            entered_price=410.0,
            delivery_date=date(2026, 7, 30),
            requested_ship_date=date(2026, 7, 27),
        )
        data = json.loads(json.dumps(order.to_dict()))
        self.assertEqual(data["requested_ship_date"], "2026-07-27")
        restored = Order.from_dict(data)
        self.assertEqual(restored, order)

    def test_order_defaults_round_trip(self):
        order = Order(
            po_number="PO-2", customer_id="C2", school_name="S", street="1 A St",
            city="Oshkosh", state="WI", zip="54901", sku="X", pallets=None,
            weight_lb=None, order_value_usd=None, ship_date=None, due_date=None,
            arrival_time="08:00",
        )
        self.assertEqual(order.status, "NEW")
        self.assertIsNone(order.requested_ship_date)
        self.assertEqual(BOOKED, "BOOKED")
        restored = Order.from_dict(json.loads(json.dumps(order.to_dict())))
        self.assertEqual(restored, order)

    def test_order_with_date_suggestion_round_trips(self):
        order = Order(
            po_number="PO-4", customer_id="C2", school_name="S", street="1 A St",
            city="Oshkosh", state="WI", zip="54901", sku="X", pallets=None,
            weight_lb=None, order_value_usd=None, ship_date=date(2026, 7, 2), due_date=None,
            arrival_time="08:00",
            suggestion=Fix("DUE_DATE_MISSING", "due_date", None, date(2026, 8, 20), ["a", "b"]).__dict__,
        )
        data = json.loads(json.dumps(order.to_dict()))
        self.assertEqual(data["suggestion"]["after"], "2026-08-20")
        restored = Order.from_dict(data)
        self.assertEqual(restored, order)
        self.assertEqual(restored.suggestion["after"], date(2026, 8, 20))
        self.assertIsInstance(order.suggestion["after"], date)  # to_dict leaves the order itself alone

    def test_order_id_defaults_empty_and_round_trips(self):
        order = Order(
            po_number="PO-3", customer_id="C2", school_name="S", street="1 A St",
            city="Oshkosh", state="WI", zip="54901", sku="X", pallets=None,
            weight_lb=None, order_value_usd=None, ship_date=None, due_date=None,
            arrival_time="08:00",
        )
        self.assertEqual(order.order_id, "")
        order.order_id = "PO-3#2"
        data = json.loads(json.dumps(order.to_dict()))
        self.assertEqual(data["order_id"], "PO-3#2")
        self.assertEqual(Order.from_dict(data).order_id, "PO-3#2")
        del data["order_id"]
        self.assertEqual(Order.from_dict(data).order_id, "")


class DateTests(unittest.TestCase):
    def test_business_days(self):
        self.assertEqual(add_business_days(date(2026, 7, 29), 2), date(2026, 7, 31))
        self.assertEqual(add_business_days(date(2026, 7, 31), 1), date(2026, 8, 3))
        self.assertEqual(subtract_business_days(date(2026, 9, 1), 3), date(2026, 8, 27))
        self.assertEqual(next_business_day(date(2026, 7, 28)), date(2026, 7, 29))
        self.assertEqual(next_business_day(date(2026, 8, 1)), date(2026, 8, 3))

    def test_parse_date(self):
        self.assertEqual(parse_date("2026-07-28"), date(2026, 7, 28))
        self.assertEqual(parse_date("7/28/2026"), date(2026, 7, 28))
        self.assertIsNone(parse_date("tomorrow"))
        self.assertIsNone(parse_date(""))
        self.assertIsNone(parse_date(None))

    def test_parse_date_non_text_is_none(self):
        self.assertIsNone(parse_date(float("nan")))
        self.assertIsNone(parse_date(20260728))


if __name__ == "__main__":
    unittest.main()
