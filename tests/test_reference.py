from __future__ import annotations

import unittest
from datetime import date
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
