from __future__ import annotations

import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path

import pandas as pd

from freight_desk.reference import load_reference

FIX = Path("tests/fixtures/reference")


class ReferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref = load_reference(FIX)

    def _carrier(self, carrier_id):
        return next(c for c in self.ref.carriers if c.carrier_id == carrier_id)

    def test_loads_all_tables(self):
        self.assertEqual(len(self.ref.zips), 8)
        self.assertEqual(len(self.ref.customers), 3)
        self.assertEqual(len(self.ref.carriers), 5)
        self.assertEqual(len(self.ref.products), 4)
        self.assertEqual(self.ref.zips["00001"].city, "TESTVILLE")

    def test_carrier_parsing(self):
        self.assertEqual(
            self._carrier("BADG").states_served,
            frozenset({"WI", "MN", "IL", "MI", "IA"}),
        )
        self.assertIs(self._carrier("DRFT").blocked, True)
        self.assertEqual(self._carrier("LAKE").insurance_expires, date(2026, 7, 15))

    def test_history_counts(self):
        self.assertEqual(self.ref.address_counts["C001"].most_common(1)[0][1], 14)
        self.assertEqual(self.ref.lane_counts[("BADG", "WI")], 14)

    def test_find_and_most_used(self):
        self.assertIsNotNone(self.ref.find_ship_to("C001", "1200 OAK ST", "54901"))
        self.assertEqual(self.ref.most_used_address("C001").zip, "54901")
        self.assertEqual(self.ref.known_addresses("NOPE"), [])

    def test_find_ship_to_cleans_street_and_zip(self):
        self.assertIsNotNone(self.ref.find_ship_to("C001", "1200 Oak Street.", "54901-1234"))

    def test_find_ship_to_ignores_trailing_suite(self):
        self.assertIsNotNone(self.ref.find_ship_to("C003", "2222 E WASHINGTON AVE STE 4", "53703"))
        self.assertIsNone(self.ref.find_ship_to("C003", "4100 E WASHINGTON AVE STE 4", "53703"))

    def test_find_ship_to_wrong_zip_is_none(self):
        self.assertIsNone(self.ref.find_ship_to("C001", "1200 OAK ST", "54911"))

    def test_blank_closed_dates_are_none(self):
        self.assertIsNone(self.ref.ship_to["C002"][0].closed_from)
        self.assertIsNone(self.ref.ship_to["C002"][0].closed_to)

    def _broken_copy(self, name, change):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        for csv in FIX.glob("*.csv"):
            shutil.copy(csv, folder / csv.name)
        frame = pd.read_csv(folder / name, dtype=str, keep_default_na=False)
        change(frame).to_csv(folder / name, index=False)
        return folder

    def test_missing_column_names_the_file(self):
        folder = self._broken_copy("ship_to.csv", lambda f: f.drop(columns=["has_dock"]))
        with self.assertRaises(ValueError) as caught:
            load_reference(folder)
        self.assertIn("ship_to.csv", str(caught.exception))
        self.assertIn("has_dock", str(caught.exception))

    def test_bad_required_date_names_file_column_and_value(self):
        def spoil(frame):
            frame.loc[0, "first_day_of_school"] = "soon"
            return frame

        folder = self._broken_copy("customers.csv", spoil)
        with self.assertRaises(ValueError) as caught:
            load_reference(folder)
        message = str(caught.exception)
        self.assertIn("customers.csv", message)
        self.assertIn("first_day_of_school", message)
        self.assertIn("soon", message)


if __name__ == "__main__":
    unittest.main()
