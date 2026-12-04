from __future__ import annotations

import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path

from freight_desk.cleanup import (
    clean_order,
    normalize_street,
    street_base,
    street_unit,
    normalize_text,
    normalize_zip,
    similarity,
)
from freight_desk.intake import REQUIRED_COLUMNS, IntakeResult, parse_field, read_order_file
from tests.helpers import make_order

FIX = Path("tests/fixtures/orders")


class CleanupTests(unittest.TestCase):
    def test_street_vs_st_identical(self):
        self.assertEqual(normalize_street("123 Main Street."), "123 MAIN ST")
        self.assertEqual(normalize_street("123 MAIN ST"), "123 MAIN ST")

    def test_directional_and_suite(self):
        self.assertEqual(
            normalize_street("2222 East Washington Avenue, Suite 4"),
            "2222 E WASHINGTON AVE STE 4",
        )

    def test_street_keeps_hash_unit_marker(self):
        self.assertEqual(normalize_street("100 Main St #4"), "100 MAIN ST #4")
        self.assertEqual(normalize_street("100 Main St # 4"), "100 MAIN ST #4")

    def test_street_base_drops_one_trailing_unit(self):
        base = "2222 E WASHINGTON AVE"
        self.assertEqual(street_base("2222 E WASHINGTON AVE STE 4"), base)
        self.assertEqual(street_base("2222 East Washington Avenue, Suite 4"), base)
        self.assertEqual(street_base("2222 E Washington Ave Unit 2B"), base)
        self.assertEqual(street_base("2222 E Washington Ave Rm 101"), base)
        self.assertEqual(street_base("2222 E Washington Ave Apt 3"), base)
        self.assertEqual(street_base("2222 E Washington Ave #4"), base)
        self.assertEqual(street_base("2222 E Washington Ave Apt #4"), base)
        self.assertEqual(street_base(base), base)
        self.assertEqual(street_base("1200 Oak Street."), "1200 OAK ST")
        self.assertEqual(street_base(None), "")

    def test_street_unit_is_what_street_base_drops(self):
        self.assertEqual(street_unit("2222 East Washington Avenue, Suite 4"), "STE 4")
        self.assertEqual(street_unit("2222 E Washington Ave Unit 2B"), "UNIT 2B")
        self.assertEqual(street_unit("2222 E Washington Ave #4"), "#4")
        self.assertEqual(street_unit("2222 E Washington Ave Apt #4"), "APT #4")
        self.assertEqual(street_unit("1200 OAK ST"), "")
        self.assertEqual(street_unit(None), "")
        for raw in ("2222 E Washington Ave Rm 101", "2222 E WASHINGTON AVE", "100 Main St #4"):
            joined = " ".join(p for p in (street_base(raw), street_unit(raw)) if p)
            self.assertEqual(joined, normalize_street(raw))

    def test_zip_normalizes_plus4_and_leading_zero(self):
        self.assertEqual(normalize_zip("54901-1234"), "54901")
        self.assertEqual(normalize_zip("4901"), "04901")
        self.assertEqual(normalize_zip(" 54901 "), "54901")
        self.assertEqual(normalize_zip("ABCDE"), "ABCDE")
        self.assertEqual(normalize_zip(None), "")

    def test_similarity(self):
        self.assertGreaterEqual(similarity("Oshksoh", "Oshkosh"), 0.85)
        self.assertLess(similarity("Appleton", "Oshkosh"), 0.6)

    def test_normalize_text_keeps_inner_dash(self):
        self.assertEqual(normalize_text("  pap-100 "), "PAP-100")
        self.assertEqual(normalize_text("Oak  Ridge, - Elem."), "OAK RIDGE ELEM")
        self.assertEqual(normalize_text(None), "")

    def test_clean_order_notes_changes_once(self):
        order = read_order_file(FIX / "good.csv").orders[0]
        notes = clean_order(order)
        self.assertIn("street: '1200 Oak Street.' → '1200 OAK ST'", notes)
        self.assertEqual(order.street, "1200 OAK ST")
        self.assertEqual(order.city, "OSHKOSH")
        self.assertEqual(order.zip, "54901")
        self.assertEqual(clean_order(order), [])

    def test_clean_order_strips_and_uppercases_customer_id(self):
        order = make_order(customer_id=" c001 ")
        notes = clean_order(order)
        self.assertEqual(order.customer_id, "C001")
        self.assertIn("customer_id: ' c001 ' → 'C001'", notes)


class IntakeTests(unittest.TestCase):
    def test_required_columns(self):
        self.assertEqual(len(REQUIRED_COLUMNS), 14)
        self.assertIn("arrival_time", REQUIRED_COLUMNS)

    def test_reads_good_file(self):
        result = read_order_file(FIX / "good.csv")
        self.assertIsInstance(result, IntakeResult)
        self.assertEqual(result.errors, [])
        self.assertEqual(len(result.orders), 2)
        first = result.orders[0]
        self.assertEqual(first.entered["weight_lb"], "1,200")
        self.assertEqual(first.weight_lb, 1200.0)
        self.assertEqual(first.pallets, 2)
        self.assertEqual(first.order_value_usd, 4800.0)
        self.assertEqual(first.arrival_time, "09:15")
        self.assertEqual(result.orders[1].weight_lb, 1350.0)

    def test_missing_column_rejected(self):
        result = read_order_file(FIX / "missing_column.csv")
        self.assertEqual(result.orders, [])
        self.assertEqual(result.errors, ["missing_column.csv: missing column(s): weight_lb"])

    def test_empty_file_rejected(self):
        for name in ("empty.csv", "headers_only.csv"):
            with self.subTest(name=name):
                result = read_order_file(FIX / name)
                self.assertEqual(result.orders, [])
                self.assertEqual(len(result.errors), 1)
                self.assertIn(name, result.errors[0])
                self.assertIn("empty", result.errors[0])

    def test_non_csv_rejected(self):
        result = read_order_file(FIX / "orders.txt")
        self.assertEqual(result.orders, [])
        self.assertEqual(len(result.errors), 1)
        self.assertIn("orders.txt", result.errors[0])
        self.assertIn("not a CSV", result.errors[0])

    def test_unreadable_file_rejected(self):
        result = read_order_file(FIX / "does_not_exist.csv")
        self.assertEqual(result.orders, [])
        self.assertEqual(len(result.errors), 1)
        self.assertIn("does_not_exist.csv", result.errors[0])
        self.assertIn("could not read", result.errors[0])

    def test_a_binary_file_gets_a_plain_sentence_not_the_decoder_error(self):
        folder = Path(tempfile.mkdtemp())
        path = folder / "scan.csv"
        path.write_bytes(b"\xff\xfe\x00P\x00O\x81\x8d")
        result = read_order_file(path)
        self.assertEqual(result.errors, ["scan.csv: this file isn't plain CSV text, so it couldn't be read"])
        shutil.rmtree(folder)

    def test_non_numeric_weight_becomes_none(self):
        order = read_order_file(FIX / "cells.csv").orders[0]
        self.assertIsNone(order.weight_lb)
        self.assertEqual(order.entered["weight_lb"], "12OO")

    def test_weight_parses_commas_and_units(self):
        orders = read_order_file(FIX / "cells.csv").orders
        self.assertEqual(orders[1].weight_lb, 1800.0)  # "1,800"
        self.assertEqual(orders[2].weight_lb, 1800.0)  # "1800 lb"
        self.assertEqual(orders[3].weight_lb, 1800.0)  # "1800 LBS"

    def test_dates_parse_both_formats_and_bad_becomes_none(self):
        result = read_order_file(FIX / "cells.csv")
        self.assertEqual(result.errors, [])
        iso, slashed, bad, blank = result.orders
        self.assertEqual(iso.ship_date, date(2026, 7, 28))
        self.assertEqual(slashed.ship_date, date(2026, 7, 28))
        self.assertEqual(slashed.due_date, date(2026, 8, 14))
        self.assertIsNone(bad.ship_date)
        self.assertEqual(bad.entered["ship_date"], "soon")
        self.assertIsNone(bad.due_date)  # 2026-02-30 is not a real day
        self.assertIsNone(blank.ship_date)
        self.assertEqual(blank.entered["ship_date"], "")

    def test_bad_pallets_becomes_none(self):
        order = read_order_file(FIX / "cells.csv").orders[3]
        self.assertIsNone(order.pallets)
        self.assertEqual(order.entered["pallets"], "two")

    def test_po_and_sku_trimmed_and_uppercased(self):
        order = read_order_file(FIX / "good.csv").orders[0]
        self.assertEqual(order.po_number, "10482")
        self.assertEqual(order.sku, "PAP-100")
        self.assertEqual(order.entered["po_number"], " 10482 ")


class ParseFieldTests(unittest.TestCase):
    def test_parses_each_kind_of_cell_like_intake(self):
        self.assertEqual(parse_field("weight_lb", "1,800 lbs"), 1800.0)
        self.assertEqual(parse_field("pallets", "2.0"), 2)
        self.assertEqual(parse_field("order_value_usd", "$2,400"), 2400.0)
        self.assertEqual(parse_field("ship_date", "8/3/2026"), date(2026, 8, 3))
        self.assertEqual(parse_field("sku", " pap-100 "), "PAP-100")
        self.assertEqual(parse_field("city", " Oshkosh "), "Oshkosh")

    def test_unreadable_cells_become_none(self):
        self.assertIsNone(parse_field("weight_lb", "12OO"))
        self.assertIsNone(parse_field("pallets", "two"))
        self.assertIsNone(parse_field("due_date", "soon"))

    def test_unknown_field_is_refused(self):
        with self.assertRaises(ValueError):
            parse_field("colour", "red")

    def test_intake_and_parse_field_agree_on_every_column(self):
        order = read_order_file(FIX / "good.csv").orders[0]
        for name in REQUIRED_COLUMNS:
            self.assertEqual(getattr(order, name), parse_field(name, order.entered[name]), name)


if __name__ == "__main__":
    unittest.main()
