from __future__ import annotations

import csv
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

from freight_desk import report
from freight_desk.day import load_day
from freight_desk.engine import REASON_TEXT, reason_text
from freight_desk.gui import theme
from freight_desk.models import BOOKED, DROPPED, NEEDS_YOU, Fix, Quote
from freight_desk.settings import Settings
from freight_desk.store import Store
from tests.helpers import make_order
from tools.make_sample_data import read_day_orders, run_through_engine

AT = datetime(2026, 7, 28, 9, 0)
RAW_CODE = re.compile(r"^[A-Z][A-Z_]+$")
REPORT_FILES = ["summary.txt", "bookings.csv", "needs_you.csv", "fixes.csv", "outcomes_by_failure.png"]
NEEDS_YOU_COLUMNS = ["order_id", "po_number", "school", "due_date", "size", "reason", "evidence"]


def quote(carrier_id: str, price: float) -> Quote:
    """Return a booked quote shipping 2026-07-29."""
    return Quote(carrier_id, price, {}, 2, date(2026, 7, 29), date(2026, 7, 31))


def save(store: Store, order_id: str, status: str, **overrides):
    """Save an order under order_id with the given status and return it."""
    order = make_order(po_number=order_id.split("#")[0], **overrides)
    order.order_id = order_id
    order.status = status
    store.save_order(order)
    return order


def hand_built_store() -> Store:
    """Five orders: 3 booked (one through a coordinator decision), 1 needs you, 1 dropped duplicate."""
    store = Store(":memory:")
    save(store, "A1", BOOKED)
    save(store, "A2", BOOKED)
    save(store, "A3", BOOKED)
    save(store, "A4", NEEDS_YOU, pallets=4, weight_lb=2800.0, order_value_usd=3900.0)
    save(store, "A1#2", DROPPED)
    store.add_booking("A1", quote("CAR1", 500.0), 500.0, 950.0, AT)    # price error caught: 450
    store.add_booking("A2", quote("CAR2", 330.0), 300.0, None, AT)     # declined by CAR9 at 310: cost 20
    store.add_event("A2", AT, "PRICED", "Priced", {"benchmark": 300.0})
    store.add_event("A2", AT, "OFFERED", "Offered to CAR9", {"carrier_id": "CAR9", "price": 310.0})
    store.add_event("A2", AT, "DECLINED", "CAR9 declined", {"carrier_id": "CAR9"})
    store.add_event("A2", AT, "OFFERED", "Offered to CAR2", {"carrier_id": "CAR2", "price": 330.0})
    store.add_booking("A3", quote("CAR3", 420.0), 400.0, 380.0, AT)    # caught 40; nobody declined, so 0
    store.add_decision("A3", AT, "Coordinator", "choose_carrier", "Booked by hand")
    store.add_fix("A1", AT, Fix("WEIGHT_DECIMAL", "weight_lb", 18000.0, 1800.0, ["a", "b"]))
    store.add_fix("A1#2", AT, Fix("DUPLICATE_PO", "status", "NEW", DROPPED, ["a", "b"]))  # how the engine drops
    store.add_fix("A2", AT, Fix("ADDR_CITY_MISSPELLED", "city", "OSHKSH", "OSHKOSH", ["a", "b"]))
    undone = store.add_fix("A3", AT, Fix("WEIGHT_UNITS", "weight_lb", 800.0, 1764.0, ["a", "b"]))
    store.mark_fix_undone(undone)
    order = store.get_order("A4")
    order.reason_code = "ADDR_NEW_DESTINATION"
    order.reason_text = reason_text("ADDR_NEW_DESTINATION")
    order.evidence = ["Never shipped here before", "Closest known address is 2 miles away"]
    store.save_order(order)
    store.add_event("A4", AT, NEEDS_YOU, "Needs you", {"reason_code": "ADDR_NEW_DESTINATION"})
    return store


class SummaryTests(unittest.TestCase):
    def setUp(self):
        self.store = hand_built_store()
        self.addCleanup(self.store.close)
        self.summary = report.summarize(self.store)

    def test_touchless_pct_counts_booked_without_decisions_over_orders_not_dropped(self):
        self.assertEqual(self.summary.touchless, 2)
        self.assertEqual(self.summary.touchless_pct, 50.0)

    def test_counts_by_status(self):
        s = self.summary
        self.assertEqual((s.total_orders, s.booked, s.needs_you, s.held, s.cancelled, s.dropped), (5, 3, 1, 0, 0, 1))

    def test_money_lines(self):
        self.assertAlmostEqual(self.summary.price_error_caught, 490.0)
        self.assertAlmostEqual(self.summary.cost_of_declines, 20.0)

    def test_undone_fixes_are_counted_apart(self):
        self.assertEqual(self.summary.fixes_by_code, {"WEIGHT_DECIMAL": 1, "ADDR_CITY_MISSPELLED": 1, "DUPLICATE_PO": 1})
        self.assertEqual(self.summary.fixes_undone, 1)

    def test_summary_text_leads_with_impact(self):
        self.assertEqual(
            report.summary_text(self.summary),
            "4 orders · 2 shipped with no human touch (50%) · 1 needs you · $490 of price error caught"
            " · $20 cost of declines · 1 automatic fix undone · 1 duplicate copy dropped",
        )

    def test_summary_text_plural_and_thousands(self):
        s = report.ReportSummary(
            operating_date=date(2026, 7, 28), total_orders=216, booked=205, needs_you=3, held=0, cancelled=0,
            dropped=2, touchless=205, touchless_pct=205 / 214 * 100, fixes_by_code={}, fixes_undone=0,
            price_error_caught=4320.4, cost_of_declines=85.0,
        )
        self.assertEqual(
            report.summary_text(s),
            "214 orders · 205 shipped with no human touch (95%) · 3 need you · $4,320 of price error caught"
            " · $85 cost of declines · 0 automatic fixes undone · 2 duplicate copies dropped",
        )

    def test_touchless_share_floors_and_never_shows_100_unless_every_order(self):
        def shown(touchless: int, counted: int) -> str:
            s = report.ReportSummary(
                operating_date=None, total_orders=counted, booked=touchless, needs_you=counted - touchless, held=0,
                cancelled=0, dropped=0, touchless=touchless, touchless_pct=touchless / counted * 100,
                fixes_by_code={}, fixes_undone=0, price_error_caught=0.0, cost_of_declines=0.0,
            )
            return report.summary_text(s).split("(")[1].split(")")[0]

        self.assertEqual(shown(199, 200), "99%")
        self.assertEqual(shown(29, 50), "58%")   # 29 / 50 * 100 is 57.99999... as a float: floor in whole numbers
        self.assertEqual(shown(57, 100), "57%")  # 56.99999... as a float
        for counted in range(1, 401):  # never one below the true whole percent, for any day up to 400 orders
            for touchless in range(counted + 1):
                expected = "100%" if touchless == counted else f"{touchless * 100 // counted}%"
                self.assertEqual(shown(touchless, counted), expected, (touchless, counted))
        self.assertEqual(shown(1999, 2000), "99%")
        self.assertEqual(shown(200, 200), "100%")
        self.assertEqual(shown(188, 198), "94%")  # 94.9 floors

    def test_empty_store(self):
        with Store(":memory:") as store:
            summary = report.summarize(store)
        self.assertEqual(summary.touchless_pct, 0.0)
        self.assertTrue(report.summary_text(summary).startswith("0 orders · 0 shipped"))

    def test_operating_date_comes_from_the_day_meta(self):
        self.store.set_meta("day", "2026-07-28")
        self.assertEqual(report.summarize(self.store).operating_date, date(2026, 7, 28))


class CostOfDeclinesTests(unittest.TestCase):
    """Ruling 23: booked price minus the first offered carrier's price, only on orders something was declined on."""

    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)

    def booked(self, order_id: str, price: float, benchmark: float) -> None:
        save(self.store, order_id, BOOKED)
        self.store.add_booking(order_id, quote("CARB", price), benchmark, None, AT)

    def offer(self, order_id: str, carrier_id: str, price: float | None, declined: bool) -> None:
        data = {"carrier_id": carrier_id} if price is None else {"carrier_id": carrier_id, "price": price}
        self.store.add_event(order_id, AT, "OFFERED", f"Offered to {carrier_id}", data)
        if declined:
            self.store.add_event(order_id, AT, "DECLINED", f"{carrier_id} declined", {"carrier_id": carrier_id})

    def cost(self) -> float:
        return report.summarize(self.store).cost_of_declines

    def test_zero_when_nothing_was_declined_even_above_the_cheapest_price(self):
        self.booked("B1", 450.0, 400.0)  # the scorer picked a better-on-time carrier: not a decline cost
        self.offer("B1", "CARB", 450.0, declined=False)
        self.assertEqual(self.cost(), 0.0)

    def test_booked_price_minus_the_first_carrier_offered(self):
        self.booked("B1", 450.0, 380.0)
        self.offer("B1", "CARX", 410.0, declined=True)
        self.offer("B1", "CARY", 430.0, declined=True)
        self.offer("B1", "CARB", 450.0, declined=False)
        self.assertAlmostEqual(self.cost(), 40.0)

    def test_a_decline_that_rebooked_cheaper_costs_nothing(self):
        self.booked("B1", 380.0, 380.0)
        self.offer("B1", "CARX", 410.0, declined=True)  # the best-scored carrier was dearer than the one that took it
        self.offer("B1", "CARB", 380.0, declined=False)
        self.booked("B2", 450.0, 400.0)
        self.offer("B2", "CARY", 430.0, declined=True)
        self.offer("B2", "CARB", 450.0, declined=False)
        self.assertAlmostEqual(self.cost(), 20.0)  # B1 adds 0, never -30; B2 adds 20

    def test_first_offer_without_a_price_falls_back_to_the_priced_benchmark(self):
        self.booked("B1", 450.0, 380.0)
        self.store.add_event("B1", AT, "PRICED", "Priced", {"benchmark": 380.0})
        self.offer("B1", "CARX", None, declined=True)  # a store written before offers carried prices
        self.assertAlmostEqual(self.cost(), 70.0)

    def test_only_the_booking_that_stands_counts(self):
        self.booked("B1", 450.0, 400.0)
        self.offer("B1", "CARX", 300.0, declined=True)  # an earlier round, before the booking was cancelled
        self.store.add_event("B1", AT, "UNBOOKED", "Booking cancelled", {"carrier_id": "CARB"})
        self.offer("B1", "CARB", 450.0, declined=False)
        self.assertEqual(self.cost(), 0.0)

    def test_unbooked_orders_with_declines_cost_nothing(self):
        save(self.store, "B2", NEEDS_YOU)
        self.offer("B2", "CARX", 410.0, declined=True)
        self.assertEqual(self.cost(), 0.0)


class FilesTests(unittest.TestCase):
    def setUp(self):
        self.store = hand_built_store()
        self.addCleanup(self.store.close)
        self.out = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.out, ignore_errors=True)
        self.summary = report.build_report(self.store, self.out, Settings())

    def read(self, name: str) -> list[dict[str, str]]:
        with open(self.out / name, newline="", encoding="utf-8") as handle:
            return list(csv.DictReader(handle))

    def test_all_five_files_written(self):
        for name in REPORT_FILES:
            self.assertTrue((self.out / name).exists(), name)

    def test_summary_file_holds_the_summary_line(self):
        text = (self.out / "summary.txt").read_text(encoding="utf-8")
        self.assertTrue(text.startswith(report.summary_text(self.summary)))

    def test_needs_you_csv(self):
        with open(self.out / "needs_you.csv", newline="", encoding="utf-8") as handle:
            self.assertEqual(next(csv.reader(handle)), NEEDS_YOU_COLUMNS)
        (row,) = self.read("needs_you.csv")
        self.assertEqual(row["order_id"], "A4")
        self.assertEqual(row["school"], "Oak Ridge Elementary")
        self.assertEqual(row["due_date"], "2026-08-20")
        self.assertEqual(row["size"], "4 pallets · 2,800 lb · $3,900")
        self.assertEqual(row["reason"], REASON_TEXT["ADDR_NEW_DESTINATION"])
        self.assertEqual(row["evidence"], "Never shipped here before | Closest known address is 2 miles away")

    def test_bookings_csv(self):
        rows = {r["order_id"]: r for r in self.read("bookings.csv")}
        self.assertEqual(set(rows), {"A1", "A2", "A3"})
        self.assertEqual(rows["A1"]["carrier_id"], "CAR1")
        self.assertEqual(float(rows["A2"]["price"]), 330.0)
        self.assertEqual(rows["A3"]["touched_by_coordinator"], "yes")
        self.assertEqual(rows["A1"]["touched_by_coordinator"], "no")

    def test_fixes_csv_lists_every_fix_with_undone_flag(self):
        rows = self.read("fixes.csv")
        self.assertEqual([r["order_id"] for r in rows], ["A1", "A1#2", "A2", "A3"])
        self.assertEqual(rows[0]["before"], "18000")
        self.assertEqual(rows[0]["after"], "1800")
        self.assertEqual(rows[0]["evidence"], "a | b")
        self.assertEqual([r["undone"] for r in rows], ["no", "no", "no", "yes"])
        for row in rows:
            self.assertFalse(RAW_CODE.match(row["problem"]), row["problem"])


class ChartTests(unittest.TestCase):
    def setUp(self):
        self.store = hand_built_store()
        self.addCleanup(self.store.close)

    def axes(self, figure):
        return figure.axes[0]

    def test_labels_are_plain_english_and_hue_names_are_fixed(self):
        figure = report.build_chart_figure(self.store, Settings())
        ax = self.axes(figure)
        labels = [t.get_text() for t in ax.get_yticklabels()]
        self.assertIn("Misplaced decimal in weight", labels)
        self.assertIn("New destination", labels)
        for label in labels:
            self.assertFalse(RAW_CODE.match(label), label)
        texts = [t.get_text() for t in figure.legends[0].get_texts()] if figure.legends else \
            [t.get_text() for t in ax.get_legend().get_texts()]
        self.assertEqual(texts, ["Fixed automatically", "Set aside for coordinator"])
        self.assertIn("What went wrong today, and who handled it", self.all_text(figure))

    def test_one_stacked_bar_per_failure_type_centred_on_its_label(self):
        ax = self.axes(report.build_chart_figure(self.store, Settings()))
        ticks = {round(float(y), 3) for y in ax.get_yticks()}
        centres = [round(p.get_y() + p.get_height() / 2, 3) for p in ax.patches]
        self.assertEqual(set(centres), ticks)
        self.assertEqual(len(ticks), len(ax.get_yticklabels()))
        for tick in ticks:  # the total bar and the fixed bar on top of it, nothing dodged beside them
            self.assertLessEqual(centres.count(tick), 2)
        for patch in ax.patches:
            self.assertEqual(patch.get_x(), 0)

    def test_rows_sorted_by_total_descending(self):
        ax = self.axes(report.build_chart_figure(self.store, Settings()))
        totals = {}
        for row in report.failure_counts(self.store):
            totals[row["problem"]] = totals.get(row["problem"], 0) + row["count"]
        top_to_bottom = [t.get_text() for t in sorted(ax.get_yticklabels(), key=lambda t: t.get_position()[1])]
        if ax.yaxis_inverted() is False:
            top_to_bottom.reverse()
        shown = [totals[label] for label in top_to_bottom]
        self.assertEqual(shown, sorted(shown, reverse=True))

    def test_one_number_at_each_bar_end_its_total(self):
        self.store.add_event("A4", AT, NEEDS_YOU, "Needs you", {"reason_code": "WEIGHT_DECIMAL"})
        ax = self.axes(report.build_chart_figure(self.store, Settings()))
        labels = [t.get_text() for t in ax.texts if t.get_text()]
        self.assertEqual(labels, [str(fixed + aside) for _name, fixed, aside in report.outcome_rows(self.store)])
        self.assertEqual(labels[0], "2")  # 1 fixed and 1 set aside: the split is the bar's two colors

    def test_no_axis_or_grid_competes_with_the_bars(self):
        ax = self.axes(report.build_chart_figure(self.store, Settings()))
        self.assertEqual(list(ax.get_xticks()), [])
        self.assertEqual(ax.get_xlabel(), "")
        self.assertFalse(any(line.get_visible() for line in ax.get_xgridlines()))
        self.assertEqual([side for side in ax.spines if ax.spines[side].get_visible()], ["left"])

    def test_outcome_rows_pair_each_problem_with_its_two_counts(self):
        rows = report.outcome_rows(self.store)
        counts = report.failure_counts(self.store)
        self.assertEqual([name for name, _f, _a in rows], list(dict.fromkeys(r["problem"] for r in counts)))
        for name, fixed, aside in rows:
            by_kind = {r["handled"]: r["count"] for r in counts if r["problem"] == name}
            self.assertEqual((fixed, aside), (by_kind[report.FIXED], by_kind[report.SET_ASIDE]))

    def test_carrier_declined_label_says_what_happened(self):
        self.assertEqual(report.short_label(report.CARRIER_DECLINED), "Carrier declined → rebooked")

    def test_undone_fix_counts_as_set_aside_not_fixed(self):
        rows = report.failure_counts(self.store)
        by_label = {(r["problem"], r["handled"]): r["count"] for r in rows}
        self.assertEqual(by_label[("Misplaced decimal in weight", "Fixed automatically")], 1)
        self.assertNotIn(("Weight in kilograms", "Fixed automatically"), {k for k, v in by_label.items() if v})
        self.assertEqual(by_label[("Duplicate PO", "Fixed automatically")], 1)

    def test_palette_follows_the_theme_and_a_dark_preset_saves_in_the_default_colors(self):
        for name, pair in (("clean", theme.CHART_COLORS("clean")), ("night", theme.CHART_COLORS("dispatch"))):
            figure = report.build_chart_figure(self.store, Settings(theme=name))
            colors = {self.hex(p.get_facecolor()) for p in self.axes(figure).patches if p.get_width() > 0}
            with self.subTest(name=name):
                self.assertEqual(colors, {pair[0].upper(), pair[1].upper()})

    def test_the_saved_chart_is_on_white_whatever_the_preset_with_no_rim_around_bars(self):
        figure = report.build_chart_figure(self.store, Settings(theme="night"))
        ax = self.axes(figure)
        self.assertEqual(self.hex(figure.get_facecolor()), "#FFFFFF")
        self.assertEqual(self.hex(ax.get_facecolor()), "#FFFFFF")
        for patch in ax.patches:
            self.assertEqual(patch.get_linewidth(), 0)

    def test_clean_day_shows_a_friendly_message(self):
        with Store(":memory:") as store:
            save(store, "C1", BOOKED)
            store.add_booking("C1", quote("CAR1", 400.0), 400.0, None, AT)
            figure = report.build_chart_figure(store, Settings())
        self.assertEqual(len(self.axes(figure).patches), 0)
        self.assertIn("Nothing went wrong", self.all_text(figure))

    def test_no_orders_says_so(self):
        with Store(":memory:") as store:
            figure = report.build_chart_figure(store, Settings())
        self.assertEqual(len(self.axes(figure).patches), 0)
        self.assertIn("No orders yet today", self.all_text(figure))

    def test_every_reason_has_a_short_label(self):
        for code in REASON_TEXT:
            with self.subTest(code=code):
                self.assertIn(code, report.SHORT_LABELS)
                self.assertLessEqual(len(report.SHORT_LABELS[code]), 30)

    @staticmethod
    def hex(rgba) -> str:
        return "#{:02X}{:02X}{:02X}".format(*(round(c * 255) for c in rgba[:3]))

    @staticmethod
    def all_text(figure) -> str:
        texts = [t.get_text() for t in figure.findobj(lambda o: hasattr(o, "get_text"))]
        return " ".join(texts)


class RushDayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        day = load_day(Path("data/sample/summer_rush_day"))
        orders, _errors, _rejected = read_day_orders(day)
        cls.store = run_through_engine(day, Path("data/reference"), orders)
        cls.out = Path(tempfile.mkdtemp())
        cls.summary = report.build_report(cls.store, cls.out)

    @classmethod
    def tearDownClass(cls):
        cls.store.close()
        shutil.rmtree(cls.out, ignore_errors=True)

    def test_files_exist_and_chart_is_substantial(self):
        for name in REPORT_FILES:
            self.assertTrue((self.out / name).exists(), name)
        self.assertGreater((self.out / "outcomes_by_failure.png").stat().st_size, 10_000)

    def test_summary_starts_with_the_order_count_without_dropped_copies(self):
        orders = self.store.orders()
        dropped = sum(o.status == DROPPED for o in orders)
        self.assertGreater(dropped, 0)
        text = (self.out / "summary.txt").read_text(encoding="utf-8")
        self.assertTrue(text.startswith(f"{len(orders) - dropped} orders · "), text)
        self.assertIn(f"{dropped} duplicate copies dropped", text)

    def test_needs_you_csv_has_one_plain_row_per_queued_order(self):
        with open(self.out / "needs_you.csv", newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(len(rows), len(self.store.orders(NEEDS_YOU)))
        for row in rows:
            self.assertFalse(RAW_CODE.match(row["reason"]), row["reason"])
            self.assertTrue(row["evidence"])

    def test_each_dropped_copy_counts_once(self):
        rows = report.failure_counts(self.store)
        dropped = sum(o.status == DROPPED for o in self.store.orders())
        (fixed,) = [r["count"] for r in rows if r["problem"] == "Duplicate PO" and r["handled"] == "Fixed automatically"]
        self.assertEqual(fixed, dropped)

    def test_chart_has_both_kinds_of_bars(self):
        rows = report.failure_counts(self.store)
        handled = {r["handled"] for r in rows if r["count"]}
        self.assertEqual(handled, {"Fixed automatically", "Set aside for coordinator"})


class NoTkinterTests(unittest.TestCase):
    def test_importing_report_does_not_import_tkinter(self):
        code = "import sys, freight_desk.report; print('tkinter' in sys.modules)"
        result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
        self.assertEqual(result.stdout.strip(), "False")


if __name__ == "__main__":
    unittest.main()
