from __future__ import annotations

import csv
import shutil
import tempfile
import unittest
from collections import Counter
from datetime import date, datetime, time
from pathlib import Path

from freight_desk.clock import SimClock
from freight_desk.day import DayFeed, FileResponses, load_day, read_day_orders
from tests.helpers import make_order
from tools import make_sample_data

DATA = Path("data")
SAMPLE = DATA / "sample"
REFERENCE = DATA / "reference"

# Real carrier brands that must never appear in the fictional carrier names.
BANNED_CARRIER_BRANDS = ["FedEx", "UPS", "XPO", "Estes", "Saia", "ODFL", "Old Dominion", "R+L", "ABF", "YRC"]

# The summer rush day's plants: (planted, expected_outcome) -> how many (from the task brief).
RUSH_PLANTS = {
    ("WEIGHT_DECIMAL", "booked"): 8,
    ("WEIGHT_UNITS", "booked"): 3,
    ("WEIGHT_MISSING", "booked"): 4,
    ("WEIGHT_PALLET_MISMATCH", "booked"): 3,
    ("PALLETS_MISSING", "booked"): 3,
    ("ADDR_CITY_MISSPELLED", "booked"): 6,
    ("ADDR_ZIP_WRONG", "booked"): 4,
    ("ADDR_STREET_MISSPELLED", "booked"): 5,
    ("ADDR_MISSING_FIELD", "booked"): 3,
    ("CUSTOMER_UNKNOWN", "booked"): 2,
    ("SKU_UNKNOWN", "booked"): 2,
    ("SHIP_DATE_MISSING", "booked"): 2,
    ("DUE_DATE_MISSING", "booked"): 2,
    ("SCHOOL_CLOSED", "booked"): 2,
    ("DUPLICATE_PO", "dropped"): 2,
    ("ADDR_NEW_DESTINATION", "needs_you"): 2,
    ("ADDR_ZIP_WRONG", "needs_you"): 1,
    ("WEIGHT_PALLET_MISMATCH", "needs_you"): 1,
    ("TOO_BIG_FOR_LTL", "needs_you"): 1,
    ("DATES_BACKWARDS", "needs_you"): 1,
    ("SCHOOL_CLOSED", "needs_you"): 1,
    ("DEADLINE_UNREACHABLE", "needs_you"): 1,
    ("DUPLICATE_PO", "needs_you"): 1,
    ("NO_CARRIER_UNDER_CAP", "needs_you"): 1,
    ("CARRIER_DECLINED", "booked"): 5,
}


def read_csv(path: Path) -> list[dict[str, str]]:
    """Read a CSV file as a list of text rows."""
    with open(path, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


# Files compared byte for byte; everything else is text and compared line by line.
BINARY_SUFFIXES = {".png"}


def same_file(made: Path, committed: Path) -> bool:
    """True when two files hold the same content. Text compares line by line, so LF and CRLF match."""
    if not committed.is_file():
        return False
    if made.suffix.lower() in BINARY_SUFFIXES:
        return made.read_bytes() == committed.read_bytes()
    return made.read_bytes().decode("utf-8").splitlines() == committed.read_bytes().decode("utf-8").splitlines()


def differing_files(made_root: Path, committed_root: Path) -> list[str]:
    """Return every file under made_root whose copy under committed_root is missing or different."""
    return [
        str(committed_root / made.relative_to(made_root))
        for made in sorted(made_root.rglob("*"))
        if made.is_file() and not same_file(made, committed_root / made.relative_to(made_root))
    ]


class ClockAndFeedTests(unittest.TestCase):
    def test_clock_and_feed(self):
        clock = SimClock(date(2026, 7, 28), time(7, 0))
        feed = DayFeed([make_order(po_number="1", arrival_time="07:10")])
        self.assertEqual(feed.due(clock.now()), [])
        self.assertEqual(feed.remaining, 1)
        clock.advance(15)
        self.assertEqual([o.po_number for o in feed.due(clock.now())], ["1"])
        self.assertEqual(feed.due(clock.now()), [])  # released exactly once
        self.assertEqual(feed.remaining, 0)

    def test_clock_starts_at_day_start_and_today_is_the_operating_date(self):
        clock = SimClock(date(2026, 7, 28), time(7, 0))
        self.assertEqual(clock.now(), datetime(2026, 7, 28, 7, 0))
        self.assertEqual(clock.today, date(2026, 7, 28))
        clock.advance(90)
        self.assertEqual(clock.now(), datetime(2026, 7, 28, 8, 30))

    def test_feed_releases_in_arrival_order(self):
        feed = DayFeed([
            make_order(po_number="late", arrival_time="09:00"),
            make_order(po_number="early", arrival_time="07:30"),
        ])
        released = feed.due(datetime(2026, 7, 28, 10, 0))
        self.assertEqual([o.po_number for o in released], ["early", "late"])


class ResponsesTests(unittest.TestCase):
    def test_missing_file_means_everyone_accepts(self):
        responses = FileResponses(Path("no/such/carrier_responses.csv"))
        self.assertEqual(responses.responds("4600001", "BADG"), "accept")

    def test_listed_declines_decline_and_everything_else_accepts(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "carrier_responses.csv"
            path.write_text("po_number,carrier_id,response\n4600001,BADG,decline\n 4600001 , foxv ,Decline\n")
            responses = FileResponses(path)
            self.assertEqual(responses.responds("4600001", "BADG"), "decline")
            self.assertEqual(responses.responds("4600001", "FOXV"), "decline")
            self.assertEqual(responses.responds("4600001", "LAKE"), "accept")
            self.assertEqual(responses.responds("4600002", "BADG"), "accept")


class DayTests(unittest.TestCase):
    def test_load_day(self):
        day = load_day(Path("data/sample/clean_day"))
        self.assertEqual(day.operating_date, date(2026, 7, 28))
        self.assertEqual(day.name, "clean_day")
        self.assertEqual(day.start, time(7, 0))
        self.assertEqual(day.end, time(17, 0))
        self.assertEqual(day.orders_file, Path("data/sample/clean_day/orders.csv"))
        self.assertEqual(day.responses_file, Path("data/sample/clean_day/carrier_responses.csv"))
        self.assertEqual(day.answer_key_file, Path("data/sample/clean_day/answer_key.csv"))

    def test_hidden_files_in_a_day_folder_are_not_order_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "problem_files"
            shutil.copytree(SAMPLE / "problem_files", folder)
            (folder / ".DS_Store").write_bytes(b"\x00\x00\x00\x01Bud1")  # what Finder drops into folders
            (folder / "._orders_bad_cells.csv").write_bytes(b"\x00\x05\x16\x07")  # AppleDouble on shared drives
            orders, errors, rejected = read_day_orders(load_day(folder))
            self.assertEqual(sorted(rejected), make_sample_data.PROBLEM_FILES_REJECTED)
            self.assertEqual(len(errors), 3)
            self.assertEqual(len(orders), 7)
            self.assertEqual(make_sample_data.self_check(folder, REFERENCE), [])

    def test_every_day_is_operating_on_the_same_tuesday(self):
        for name in ("clean_day", "summer_rush_day", "problem_files"):
            self.assertEqual(load_day(SAMPLE / name).operating_date, date(2026, 7, 28), name)


class GeneratorTests(unittest.TestCase):
    def test_generator_is_deterministic(self):
        with tempfile.TemporaryDirectory() as one, tempfile.TemporaryDirectory() as two:
            make_sample_data.main(Path(one), seed=201, check=False)
            make_sample_data.main(Path(two), seed=201, check=False)
            files_one = sorted(p.relative_to(one) for p in Path(one).rglob("*") if p.is_file())
            files_two = sorted(p.relative_to(two) for p in Path(two).rglob("*") if p.is_file())
            self.assertEqual(files_one, files_two)
            self.assertGreater(len(files_one), 15)
            for relative in files_one:
                self.assertEqual((Path(one) / relative).read_bytes(), (Path(two) / relative).read_bytes(), str(relative))

    def test_committed_data_is_what_the_generator_makes(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_sample_data.main(Path(tmp), seed=201, check=False)
            self.assertEqual(differing_files(Path(tmp), DATA), [])

    def test_the_data_check_ignores_line_endings(self):
        """A Windows checkout can turn LF into CRLF; that must not count as the data having changed."""
        with tempfile.TemporaryDirectory() as made, tempfile.TemporaryDirectory() as crlf:
            make_sample_data.main(Path(made), seed=201, check=False)
            for path in sorted(Path(made).rglob("*")):
                if path.is_file():
                    copy = Path(crlf) / path.relative_to(made)
                    copy.parent.mkdir(parents=True, exist_ok=True)
                    copy.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
            day = Path("sample") / "clean_day" / "day.json"
            self.assertNotEqual((Path(crlf) / day).read_bytes(), (Path(made) / day).read_bytes())
            self.assertEqual(differing_files(Path(made), Path(crlf)), [])

    def test_the_data_check_still_sees_a_real_change(self):
        with tempfile.TemporaryDirectory() as made, tempfile.TemporaryDirectory() as edited:
            make_sample_data.main(Path(made), seed=201, check=False)
            make_sample_data.main(Path(edited), seed=201, check=False)
            day = Path(edited) / "sample" / "clean_day" / "day.json"
            day.write_text(day.read_text(encoding="utf-8").replace("clean_day", "other_day"), encoding="utf-8")
            self.assertEqual(differing_files(Path(made), Path(edited)), [str(day)])

    def test_the_generator_writes_unix_line_endings(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_sample_data.main(Path(tmp), seed=201, check=False)
            for path in sorted(Path(tmp).rglob("*")):
                if path.is_file() and path.suffix.lower() not in BINARY_SUFFIXES:
                    self.assertNotIn(b"\r\n", path.read_bytes(), str(path))


class ReferenceTests(unittest.TestCase):
    def test_reference_invariants(self):
        zips = {row["zip"] for row in read_csv(REFERENCE / "zip_codes.csv")}
        self.assertGreaterEqual(len(zips), 75)
        for row in read_csv(REFERENCE / "ship_to.csv"):
            self.assertIn(row["zip"], zips, row)

        skus = {row["sku"] for row in read_csv(REFERENCE / "products.csv")}
        self.assertEqual(len(skus), 6)
        for day in ("clean_day", "summer_rush_day"):
            planted = {row["order_id"]: row["planted"] for row in read_csv(SAMPLE / day / "answer_key.csv")}
            seen = Counter()
            for row in read_csv(SAMPLE / day / "orders.csv"):
                po = row["po_number"].strip()
                seen[po] += 1
                order_id = po if seen[po] == 1 else f"{po}#{seen[po]}"
                if planted[order_id] != "SKU_UNKNOWN":
                    self.assertIn(row["sku"].strip().upper(), skus, (day, order_id))

        carriers = read_csv(REFERENCE / "carriers.csv")
        self.assertEqual(len(carriers), 8)
        for carrier in carriers:
            for brand in BANNED_CARRIER_BRANDS:
                self.assertNotIn(brand.lower(), carrier["name"].lower(), carrier["name"])
        self.assertEqual(sum(c["blocked"] == "Y" for c in carriers), 1)
        self.assertEqual(sum(c["insurance_expires"] < "2026-07-28" for c in carriers), 1)
        for carrier in carriers:
            self.assertTrue(20 <= int(carrier["daily_capacity"]) <= 50, carrier["name"])

    def test_customers_and_addresses(self):
        customers = read_csv(REFERENCE / "customers.csv")
        self.assertTrue(55 <= len(customers) <= 65)
        addresses = read_csv(REFERENCE / "ship_to.csv")
        per_customer = Counter(row["customer_id"] for row in addresses)
        self.assertEqual(set(per_customer), {c["customer_id"] for c in customers})
        self.assertTrue(all(1 <= n <= 2 for n in per_customer.values()))
        self.assertTrue(all(row["closed_from"] == "" or row["closed_from"] >= "2026-07-20" for row in addresses))


class FictionTests(unittest.TestCase):
    def test_no_school_or_district_borrows_a_real_name(self):
        # Names a reviewer found to be real (or nearly real) Wisconsin/Minnesota schools and districts.
        real = ["Northstar", "Willow Run", "Three Lakes", "Twin Ports"]
        for row in read_csv(REFERENCE / "customers.csv"):
            for name in real:
                self.assertNotIn(name, row["school_name"])
                self.assertNotIn(name, row["district"])

    def test_districts_follow_geography(self):
        cities = {}
        for row in read_csv(REFERENCE / "ship_to.csv"):
            cities.setdefault(row["customer_id"], (row["city"], row["state"]))
        district_states, city_districts = {}, {}
        for row in read_csv(REFERENCE / "customers.csv"):
            city, state = cities[row["customer_id"]]
            district_states.setdefault(row["district"], set()).add(state)
            city_districts.setdefault((city, state), set()).add(row["district"])
        for district, states in district_states.items():
            self.assertEqual(len(states), 1, f"{district} spans {states}")
        for city, districts in city_districts.items():
            self.assertEqual(len(districts), 1, f"{city} has schools in {districts}")
        self.assertEqual(make_sample_data.district_region("WI", 44.19, -88.46),
                         make_sample_data.district_region("WI", 44.27, -88.39))  # Appleton
        self.assertNotEqual(make_sample_data.district_region("WI", 44.19, -88.46),
                            make_sample_data.district_region("MN", 46.78, -92.10))

    def test_notes_file_names_a_real_customer(self):
        note = (SAMPLE / "problem_files" / "orders_notes.txt").read_text()
        names = [row["school_name"] for row in read_csv(REFERENCE / "customers.csv")]
        self.assertTrue(any(name in note for name in names), note)


class GeneratorHelperTests(unittest.TestCase):
    def test_tries_gives_up_with_a_clear_message(self):
        with self.assertRaises(RuntimeError) as caught:
            for _ in make_sample_data.tries("an impossible plant", 3):
                pass
        self.assertIn("an impossible plant", str(caught.exception))
        self.assertIn("3", str(caught.exception))

    def test_weekday_helpers_skip_weekends(self):
        self.assertEqual(make_sample_data.weekdays_after(date(2026, 7, 31), 1), date(2026, 8, 3))
        self.assertEqual(make_sample_data.weekdays_after(date(2026, 7, 28), 2), date(2026, 7, 30))
        self.assertEqual(make_sample_data.weekdays_before(date(2026, 9, 1), 3), date(2026, 8, 27))
        self.assertEqual(make_sample_data.weekdays_before(date(2026, 8, 3), 1), date(2026, 7, 31))

    def test_transit_days_measured_independently(self):
        self.assertEqual(make_sample_data.transit_days("54956", "54956", Path("data/reference")), 1)
        self.assertEqual(make_sample_data.transit_days("54956", "53703", Path("data/reference")), 2)


class SampleDayTests(unittest.TestCase):
    def test_rush_day_plant_counts(self):
        key = read_csv(SAMPLE / "summer_rush_day" / "answer_key.csv")
        orders = read_csv(SAMPLE / "summer_rush_day" / "orders.csv")
        self.assertEqual(len(orders), 200)
        self.assertEqual(len(key), 200)
        counts = Counter((row["planted"], row["expected_outcome"]) for row in key if row["planted"] != "clean")
        self.assertEqual(dict(counts), RUSH_PLANTS)
        needs_you = sum(row["expected_outcome"] == "needs_you" for row in key)
        self.assertLessEqual(needs_you, 0.15 * 200)

    def test_clean_day_is_all_clean(self):
        key = read_csv(SAMPLE / "clean_day" / "answer_key.csv")
        self.assertEqual(len(key), 40)
        self.assertEqual({row["planted"] for row in key}, {"clean"})
        self.assertEqual({row["expected_outcome"] for row in key}, {"booked"})

    def test_problem_files_are_all_there(self):
        folder = SAMPLE / "problem_files"
        names = {p.name for p in folder.iterdir()}
        for name in ("orders_missing_column.csv", "orders_empty.csv", "orders_notes.txt",
                     "orders_bad_cells.csv", "orders_duplicate_conflict.csv", "day.json", "answer_key.csv"):
            self.assertIn(name, names)
        self.assertNotIn("weight_lb", (folder / "orders_missing_column.csv").read_text().splitlines()[0])
        self.assertEqual(len((folder / "orders_empty.csv").read_text().splitlines()), 1)
        bad = (folder / "orders_bad_cells.csv").read_text()
        self.assertIn("12OO", bad)
        self.assertIn("soon", bad)

    def test_self_check_fails_loudly_on_a_wrong_answer_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            day = Path(tmp) / "clean_day"
            shutil.copytree(SAMPLE / "clean_day", day)
            key = read_csv(day / "answer_key.csv")
            key[0]["expected_outcome"] = "needs_you"
            key[0]["expected_reason"] = "ADDR_NEW_DESTINATION"
            with open(day / "answer_key.csv", "w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(key[0]))
                writer.writeheader()
                writer.writerows(key)
            mismatches = make_sample_data.self_check(day, REFERENCE)
            self.assertEqual(len(mismatches), 1)
            self.assertIn(key[0]["order_id"], mismatches[0])
            self.assertIn("got status BOOKED", mismatches[0])

    def test_sample_days_match_their_answer_keys(self):
        for name in ("clean_day", "summer_rush_day", "problem_files"):
            mismatches = make_sample_data.self_check(SAMPLE / name, REFERENCE)
            self.assertEqual(mismatches, [], f"{name}:\n" + "\n".join(mismatches))


if __name__ == "__main__":
    unittest.main()
