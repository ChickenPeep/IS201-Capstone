from __future__ import annotations

import ast
import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from unittest import mock
from datetime import date
from pathlib import Path

from freight_desk.dates import (
    add_business_days,
    next_business_day,
    parse_date,
    subtract_business_days,
)
from freight_desk.models import BOOKED, NEEDS_YOU, Fix, Order
from freight_desk import startup
from freight_desk.settings import SettingsError, load_settings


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

    def test_settings_are_read_as_utf8(self):
        path = self._write({})
        path.write_bytes('{"coordinator_name": "Zoë Müller"}'.encode("utf-8"))
        self.assertEqual(load_settings(path).coordinator_name, "Zoë Müller")

    def test_a_broken_settings_file_gives_one_plain_message(self):
        path = self._write({})
        cases = {'{"price_cap_pct": 15\n "theme": "dispatch"}': "isn't valid JSON: line 2",
                 "[1, 2]": "should hold one {...} block",
                 b"\xff\xfe\x00": "can't be read"}
        for content, words in cases.items():
            with self.subTest(content=content):
                if isinstance(content, bytes):
                    path.write_bytes(content)
                else:
                    path.write_text(content, encoding="utf-8")
                with self.assertRaises(SettingsError) as caught:
                    load_settings(path)
                self.assertIn(words, str(caught.exception))
                self.assertIn(str(path), str(caught.exception))
        with self.assertRaises(SettingsError) as caught:
            load_settings(path.parent / "nowhere.json")
        self.assertIn("is missing", str(caught.exception))


class StartupTests(unittest.TestCase):
    REPO = Path(__file__).resolve().parent.parent

    def test_an_old_python_is_named_in_plain_words(self):
        self.assertIsNone(startup.python_problem((3, 10, 0)))
        self.assertIsNone(startup.python_problem((3, 14, 2)))
        message = startup.python_problem((3, 9, 6))
        self.assertIn("needs Python 3.10 or newer", message)
        self.assertIn("this is Python 3.9.6", message)

    def test_a_python_without_tkinter_is_told_how_to_get_it(self):
        self.assertIsNone(startup.tkinter_problem() if self._has_tkinter() else None)
        with mock.patch.dict("sys.modules", {"tkinter": None}):  # None makes the import fail
            message = startup.tkinter_problem()
        self.assertIn("needs tkinter", message)
        self.assertIn("run_day.py works without it", message)

    @staticmethod
    def _has_tkinter() -> bool:
        try:
            import tkinter  # noqa: F401
        except ImportError:
            return False
        return True

    def test_missing_packages_are_named_with_the_install_command(self):
        self.assertIsNone(startup.packages_problem())  # this Python has requirements.txt installed
        real = importlib.util.find_spec
        with mock.patch("importlib.util.find_spec", lambda name: None if name == "seaborn" else real(name)):
            message = startup.packages_problem()
        self.assertIn("needs seaborn", message)
        self.assertNotIn("pandas", message)
        self.assertIn("python -m pip install -r requirements.txt", message)

    def test_stop_if_prints_and_exits_only_when_there_is_a_problem(self):
        startup.stop_if(None)  # no problem: carries on
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as caught:
            startup.stop_if("Something is wrong.", 3)
        self.assertEqual(caught.exception.code, 3)
        self.assertEqual(err.getvalue(), "Something is wrong.\n")

    def test_the_checks_run_first_and_can_run_on_python_3_9(self):
        for name in ("app.py", "run_day.py", "freight_desk/startup.py", "freight_desk/__init__.py"):
            with self.subTest(file=name):
                ast.parse((self.REPO / name).read_text(encoding="utf-8"), feature_version=(3, 9))
        for name in ("app.py", "run_day.py"):
            with self.subTest(file=name):
                lines = (self.REPO / name).read_text(encoding="utf-8").splitlines()
                check = next(i for i, line in enumerate(lines) if line.startswith("startup.stop_if(startup.python_problem("))
                first_other = next(i for i, line in enumerate(lines)
                                   if line.startswith(("from freight_desk.", "import tkinter")))
                self.assertLess(check, first_other)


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
