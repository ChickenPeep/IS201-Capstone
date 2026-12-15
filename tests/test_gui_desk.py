from __future__ import annotations

import dataclasses
import shutil
import sqlite3
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from freight_desk.gui.desk import Desk, DeskPaths
from freight_desk.models import BOOKED, HELD, NEEDS_YOU
from freight_desk.settings import load_settings
from tests.helpers import make_order

REPO = Path(__file__).resolve().parent.parent
GOOD_ROW = ("po_number,customer_id,school_name,street,city,state,zip,sku,pallets,weight_lb,order_value_usd,"
            "ship_date,due_date,arrival_time\n"
            "9900001,C053,Willowquist Middle School,8710 LAKESHORE RD,MARSHFIELD,WI,54449,SCI-400,5,2882,2600,"
            "2026-07-29,2026-08-18,07:51\n")


def temp_paths(folder: Path) -> DeskPaths:
    """Return desk paths with the db, inbox and outputs in a temp folder and the real sample and reference data."""
    return DeskPaths(db=folder / "freight_desk.db", inbox=folder / "inbox", reports=folder / "output" / "reports",
                     archive=folder / "output" / "archive", samples=REPO / "data" / "sample",
                     reference=REPO / "data" / "reference")


class DeskTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.settings = dataclasses.replace(load_settings(REPO / "data" / "reference" / "settings.json"),
                                            default_day="clean_day")
        self.desk = Desk(temp_paths(self.folder), self.settings)

    def tearDown(self):
        self.desk.close()
        shutil.rmtree(self.folder)

    def test_default_paths_sit_at_the_repo_root(self):
        paths = DeskPaths.default()
        self.assertEqual(paths.db, REPO / "freight_desk.db")
        self.assertEqual(paths.inbox, REPO / "data" / "inbox")
        self.assertEqual(paths.processed, REPO / "data" / "inbox" / "processed")
        self.assertEqual(paths.reports, REPO / "output" / "reports")

    def test_first_launch_loads_the_default_day_at_its_start_not_running(self):
        self.assertEqual(self.desk.day.name, "clean_day")
        self.assertEqual(self.desk.clock.now(), datetime(2026, 7, 28, 7, 0))
        self.assertEqual(self.desk.store.get_meta("day"), "2026-07-28")
        self.assertEqual(self.desk.store.get_meta("day_name"), "clean_day")
        self.assertEqual(self.desk.counts()["total"], 0)
        self.assertFalse(self.desk.complete)

    def test_demo_ticks_bring_orders_in_and_move_the_clock(self):
        self.desk.demo_tick()  # the first tick works the day's start without moving the clock
        self.assertEqual(self.desk.clock.now(), datetime(2026, 7, 28, 7, 0))
        for _ in range(4):
            self.desk.demo_tick()
        self.assertEqual(self.desk.clock.now(), datetime(2026, 7, 28, 8, 0))
        self.assertGreater(self.desk.counts()["total"], 0)

    def test_the_feed_ends_at_the_end_of_the_day(self):
        for _ in range(60):
            self.desk.demo_tick()
        self.assertTrue(self.desk.complete)
        self.assertEqual(self.desk.clock.now(), datetime(2026, 7, 28, 17, 0))
        self.assertIsNone(self.desk.demo_tick())  # nothing more happens once the day is complete
        self.assertEqual(self.desk.counts()["total"], 40)

    def test_reopening_resumes_the_day_without_bringing_orders_in_twice(self):
        for _ in range(8):
            self.desk.demo_tick()
        count, now = self.desk.counts()["total"], self.desk.clock.now()
        self.desk.close()
        self.desk = Desk(temp_paths(self.folder), self.settings)
        self.assertEqual(self.desk.clock.now(), now)
        for _ in range(60):
            self.desk.demo_tick()
        self.assertGreater(count, 0)
        self.assertEqual(self.desk.counts()["total"], 40)

    def test_inbox_files_are_brought_in_and_moved_to_processed(self):
        self.desk.paths.inbox.mkdir(parents=True, exist_ok=True)
        (self.desk.paths.inbox / "morning.csv").write_text(GOOD_ROW, encoding="utf-8")
        (self.desk.paths.inbox / "broken.csv").write_text("nothing,useful\n1,2\n", encoding="utf-8")
        (self.desk.paths.inbox / ".DS_Store").write_text("x", encoding="utf-8")
        results = self.desk.poll_inbox()
        self.assertEqual(sorted(r["file"] for r in results), ["broken.csv", "morning.csv"])
        problems = [r for r in results if r["errors"]]
        self.assertEqual(len(problems), 1)
        self.assertIn("missing column", problems[0]["errors"][0])
        self.assertEqual(self.desk.counts()["total"], 1)
        self.assertTrue((self.desk.paths.processed / "morning.csv").exists())
        self.assertTrue((self.desk.paths.processed / "broken.csv").exists())
        self.assertEqual(self.desk.poll_inbox(), [])  # each file once

    def test_a_processed_name_is_never_overwritten(self):
        self.desk.paths.inbox.mkdir(parents=True, exist_ok=True)
        for _ in range(2):
            (self.desk.paths.inbox / "same.csv").write_text(GOOD_ROW, encoding="utf-8")
            self.desk.poll_inbox()
        self.assertEqual(len(list(self.desk.paths.processed.glob("same*.csv"))), 2)

    def test_import_file_brings_orders_in_and_leaves_the_file(self):
        path = self.folder / "picked.csv"
        path.write_text(GOOD_ROW, encoding="utf-8")
        count, errors = self.desk.import_file(path)
        self.assertEqual((count, errors), (1, []))
        self.assertTrue(path.exists())

    def test_save_report_writes_to_the_days_folder(self):
        for _ in range(5):
            self.desk.demo_tick()
        summary, folder = self.desk.save_report()
        self.assertEqual(folder, self.desk.paths.reports / "2026-07-28")
        self.assertTrue((folder / "summary.txt").exists())
        self.assertGreater(summary.total_orders, 0)

    def test_start_new_day_archives_the_database_first(self):
        for _ in range(5):
            self.desk.demo_tick()
        errors = self.desk.start_new_day("summer_rush_day")
        self.assertEqual(errors, [])
        archived = list(self.desk.paths.archive.glob("freight_desk-*.db"))
        self.assertEqual(len(archived), 1)
        self.assertEqual(self.desk.day.name, "summer_rush_day")
        self.assertEqual(self.desk.counts()["total"], 0)
        self.assertEqual(self.desk.store.get_meta("day_name"), "summer_rush_day")
        self.assertIn("clean_day", self.desk.day_names())
        self.assertIn("summer_rush_day", self.desk.day_names())

    def test_a_day_with_unreadable_files_reports_them(self):
        errors = self.desk.start_new_day("problem_files")
        self.assertTrue(errors)
        self.assertTrue(all(isinstance(e, str) for e in errors))

    def test_search_finds_orders_by_carrier_name(self):
        for po, carrier in (("9900101", "FOXV"), ("9900102", "FOXV"), ("9900103", None)):
            self.desk.store.save_order(make_order(po_number=po, order_id=po, carrier_id=carrier, status=BOOKED))
        self.assertEqual([o.order_id for o in self.desk.search_orders("Fox Valley")], ["9900101", "9900102"])
        self.assertEqual([o.order_id for o in self.desk.search_orders("fox valley ltl")], ["9900101", "9900102"])
        self.assertEqual([o.order_id for o in self.desk.search_orders("9900103")], ["9900103"])
        self.assertEqual(len(self.desk.search_orders("")), 3)

    def test_an_inbox_file_that_cannot_be_moved_is_reported_once_and_never_read(self):
        inbox = self.desk.paths.inbox
        inbox.mkdir(parents=True, exist_ok=True)
        self.desk.paths.processed.write_text("not a folder", encoding="utf-8")  # so the move fails
        (inbox / "morning.csv").write_text(GOOD_ROW, encoding="utf-8")
        results = self.desk.poll_inbox()
        self.assertEqual([r["file"] for r in results], ["morning.csv"])
        self.assertEqual(results[0]["count"], 0)
        self.assertIn("morning.csv", results[0]["errors"][0])
        self.assertEqual(self.desk.counts()["total"], 0)
        self.assertTrue((inbox / "morning.csv").exists())
        self.assertEqual(self.desk.poll_inbox(), [])  # the same failure is not reported again
        self.desk.paths.processed.unlink()  # fixed: the next look moves it, then reads it once
        self.assertEqual([r["count"] for r in self.desk.poll_inbox()], [1])
        self.assertEqual(self.desk.poll_inbox(), [])
        self.assertEqual(self.desk.counts()["total"], 1)
        self.assertTrue((self.desk.paths.processed / "morning.csv").exists())

    def test_an_inbox_file_that_cannot_be_read_stays_in_processed_with_its_error(self):
        self.desk.paths.inbox.mkdir(parents=True, exist_ok=True)
        (self.desk.paths.inbox / "locked.csv").write_text(GOOD_ROW, encoding="utf-8")
        with mock.patch("freight_desk.gui.desk.read_order_file", side_effect=PermissionError(13, "Permission denied")):
            results = self.desk.poll_inbox()
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["count"], 0)
        self.assertIn("locked.csv", results[0]["errors"][0])
        self.assertTrue((self.desk.paths.processed / "locked.csv").exists())
        self.assertEqual(self.desk.poll_inbox(), [])  # never read twice

    def test_inbox_problems_say_whether_the_file_was_moved_or_read(self):
        inbox = self.desk.paths.inbox
        inbox.mkdir(parents=True, exist_ok=True)
        (inbox / "binary.csv").write_bytes(b"\xff\xfe\x00P\x00O\x81\x8d")
        results = self.desk.poll_inbox()
        self.assertEqual(results[0]["problem"], "read")
        self.assertIn("isn't plain CSV text", results[0]["errors"][0])
        self.assertNotIn("codec", results[0]["errors"][0])
        self.desk.paths.processed.rename(self.folder / "elsewhere")
        self.desk.paths.processed.write_text("not a folder", encoding="utf-8")
        (inbox / "morning.csv").write_text(GOOD_ROW, encoding="utf-8")
        self.assertEqual(self.desk.poll_inbox()[0]["problem"], "move")

    def test_a_day_that_cannot_be_opened_again_says_so_plainly(self):
        self.desk.paths.archive.parent.mkdir(parents=True, exist_ok=True)
        self.desk.paths.archive.write_text("not a folder", encoding="utf-8")
        with mock.patch("freight_desk.gui.desk.Store", side_effect=sqlite3.OperationalError("disk I/O error")), \
                self.assertLogs("freight_desk", level="ERROR"):
            with self.assertRaises(ValueError) as caught:
                self.desk.start_new_day("summer_rush_day")
        self.assertIn("Close Freight Desk and open it again", str(caught.exception))
        self.assertNotIn("disk I/O", str(caught.exception))

    def test_a_failed_archive_keeps_today_open_and_says_so_plainly(self):
        for _ in range(5):
            self.desk.demo_tick()
        before, now = self.desk.counts(), self.desk.clock.now()
        self.desk.paths.archive.parent.mkdir(parents=True, exist_ok=True)
        self.desk.paths.archive.write_text("not a folder", encoding="utf-8")
        with self.assertRaises(ValueError) as caught:
            self.desk.start_new_day("summer_rush_day")
        self.assertIn("archive", str(caught.exception))
        self.assertEqual(self.desk.day.name, "clean_day")
        self.assertEqual(self.desk.counts(), before)
        self.assertEqual(self.desk.clock.now(), now)
        self.assertTrue(self.desk.paths.db.exists())
        self.desk.demo_tick()  # the store and engine still work
        self.assertGreaterEqual(self.desk.counts()["total"], before["total"])

    def _queued(self, **overrides) -> str:
        values = dict(po_number="9900077", ship_date=datetime(2026, 7, 30).date(),
                      due_date=datetime(2026, 7, 28).date(), customer_id="C053",
                      school_name="Willowquist Middle School", street="8710 LAKESHORE RD", city="MARSHFIELD",
                      zip="54449", sku="SCI-400", pallets=5, weight_lb=2882.0)
        values.update(overrides)
        self.desk.engine.ingest([make_order(**values)])
        self.desk.engine.tick()
        order = self.desk.store.get_order(values["po_number"])
        self.assertEqual(order.status, NEEDS_YOU)
        return order.order_id

    def test_act_runs_an_engine_option(self):
        order_id = self._queued()
        hold = next(o for o in self.desk.engine.options_for(order_id) if o["action"] == "hold")
        after = self.desk.act(order_id, hold)
        self.assertEqual(after.status, HELD)

    def test_edit_raises_plain_errors_and_saves_good_values(self):
        order_id = self._queued()
        with self.assertRaises(ValueError):
            self.desk.edit(order_id, "due_date", "soon")
        after = self.desk.edit(order_id, "due_date", "2026-08-20")
        self.assertEqual(after.status, BOOKED)
        self.assertTrue(self.desk.carrier_name(after.carrier_id))


class PriceShownIsPriceBookedTests(unittest.TestCase):
    """The price on an address choice is the price that choice books (PO 4600115 showed $932.55, booked $964.94)."""

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        settings = dataclasses.replace(load_settings(REPO / "data" / "reference" / "settings.json"),
                                       default_day="summer_rush_day")
        self.desk = Desk(temp_paths(self.folder), settings)
        while self.desk.demo_tick() is not None:
            pass

    def tearDown(self):
        self.desk.close()
        shutil.rmtree(self.folder)

    def _shown(self, order, label):
        return next(o["price"] for o in order.options if o["label"] == label)

    def test_po_4600115_books_at_the_price_its_card_shows(self):
        order = self.desk.store.get_order("4600115")
        self.assertEqual(order.status, NEEDS_YOU)
        shown = self._shown(order, "As ordered")
        book = next(o for o in self.desk.engine.options_for(order.order_id) if o["action"] == "confirm")
        self.assertIn(f"${shown:,.2f}", book["label"])
        after = self.desk.act(order.order_id, book)
        self.assertEqual(after.status, BOOKED)
        self.assertAlmostEqual(after.price, shown, places=2)
        self.assertEqual(self.desk.price_note, "")

    def test_every_address_choice_books_at_its_shown_price_or_says_why(self):
        queued = [o for o in self.desk.store.orders(NEEDS_YOU) if any(p.get("label") == "As ordered" for p in o.options)]
        self.assertGreaterEqual(len(queued), 3)
        for order in queued:
            choice = next(o for o in self.desk.engine.options_for(order.order_id) if o.get("primary"))
            label = {"confirm": "As ordered", "accept_suggestion": "Suggested address"}.get(choice["action"])
            if label is None:
                continue
            shown = self._shown(order, label)
            after = self.desk.act(order.order_id, choice)
            with self.subTest(po=order.po_number):
                if after.status == BOOKED and shown is not None and abs(after.price - shown) >= 0.005:
                    self.assertIn("shown", self.desk.price_note)  # a decline is the only way to differ, and it says so

    def test_a_decline_after_the_card_was_shown_is_explained(self):
        order = self.desk.store.get_order("4600115")
        shown = next(o for o in order.options if o["label"] == "As ordered")
        refuses = shown["carrier_id"]
        real = self.desk.engine.responses
        self.desk.engine.responses = mock.Mock(responds=lambda po, carrier: "decline" if carrier == refuses
                                               else real.responds(po, carrier))
        book = next(o for o in self.desk.engine.options_for(order.order_id) if o["action"] == "confirm")
        after = self.desk.act(order.order_id, book)
        self.assertEqual(after.status, BOOKED)
        self.assertNotEqual(after.carrier_id, refuses)
        self.assertIn(f"Not the ${shown['price']:,.2f} shown: {self.desk.carrier_name(refuses)} declined",
                      self.desk.price_note)

if __name__ == "__main__":
    unittest.main()
