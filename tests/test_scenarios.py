"""The three required scenarios (design §11), run headless; writes docs/testing-evidence.md when they finish."""
from __future__ import annotations

import contextlib
import csv
import io
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import run_day
from freight_desk.day import load_day
from freight_desk.answer_check import canon
from freight_desk.models import BOOKED, NEEDS_YOU
from freight_desk.report import summary_text
from freight_desk.settings import load_settings
from freight_desk.store import Store

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLE = REPO_ROOT / "data" / "sample"
EVIDENCE_FILE = REPO_ROOT / "docs" / "testing-evidence.md"
SCENARIOS = ("clean_day", "summer_rush_day", "problem_files")
SCENARIO_TITLES = {
    "clean_day": "1. Normal case: clean_day",
    "summer_rush_day": "2. Different meaningful case: summer_rush_day",
    "problem_files": "3. Problem cases: problem_files",
}
REJECTED_FILES = {
    "orders_missing_column.csv": "missing column",
    "orders_empty.csv": "empty file",
    "orders_notes.txt": "not a CSV file",
}

# Filled in by the tests and written out by tearDownModule.
ROWS: list[tuple[str, str, str, str, bool]] = []
DAY_RESULTS: dict[str, dict[str, str]] = {}
_tmp: tempfile.TemporaryDirectory | None = None


def setUpModule() -> None:
    """Make one scratch output folder for every run in this module, so nothing lands in output/."""
    global _tmp
    _tmp = tempfile.TemporaryDirectory()


def tearDownModule() -> None:
    """Write docs/testing-evidence.md once all three scenarios have run, then remove the scratch folder."""
    try:
        if all(name in DAY_RESULTS for name in SCENARIOS):
            EVIDENCE_FILE.write_text(evidence_markdown(), encoding="utf-8", newline="\n")
    finally:
        if _tmp is not None:
            _tmp.cleanup()


def read_key(name: str) -> list[dict[str, str]]:
    """Read a sample day's answer key."""
    with open(SAMPLE / name / "answer_key.csv", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def cell(text: str) -> str:
    """Make text safe inside a Markdown table cell."""
    return text.replace("|", "/").replace("\n", " ")


def evidence_markdown() -> str:
    """Return the testing-evidence page: intro, the results table, then each day's score and summary."""
    days = sorted({DAY_RESULTS[name]["operating_date"] for name in SCENARIOS})
    day = days[0] if len(days) == 1 else ", ".join(days)
    passed = sum(1 for row in ROWS if row[4])
    lines = [
        "# Freight Desk: testing evidence",
        "",
        "This page is written by `tests/test_scenarios.py` every time the test suite runs. Each scenario feeds a "
        "sample day of orders through the real program with no window open (the same code as "
        "`python run_day.py <day>`), on a simulated clock, and then checks what the program did against what it "
        "should have done. Every sample day comes with an answer key that lists, order by order, the problem that "
        "was planted in it and the outcome the program should reach.",
        "",
        f"Simulated operating date for every run: **{day}** (the program never reads the computer's real date).",
        "",
        f"**Result: {passed} of {len(ROWS)} checks passed.**",
        "",
        "| Scenario | What was tested | Expected | Actual | Result |",
        "|---|---|---|---|---|",
    ]
    order = [SCENARIO_TITLES[name] for name in SCENARIOS]  # unittest runs tests by name; the table runs 1, 2, 3
    for scenario, what, expected, actual, ok in sorted(ROWS, key=lambda row: order.index(row[0])):
        lines.append(f"| {cell(scenario)} | {cell(what)} | {cell(expected)} | {cell(actual)} | "
                     f"{'PASS' if ok else 'FAIL'} |")
    lines += ["", "## Answer-key score and day summary", ""]
    for name in SCENARIOS:
        result = DAY_RESULTS[name]
        lines += [f"### {SCENARIO_TITLES[name]}", "", f"- {result['score']}", f"- Day summary: {result['summary']}"]
        if result["intake_errors"]:
            lines.append("- Files rejected at intake:")
            lines += [f"  - {error}" for error in result["intake_errors"]]
        lines.append("")
    return "\n".join(lines)


class ScenarioTest(unittest.TestCase):
    """Shared helpers: run a day quietly, record each check as a row, and fail once at the end if any failed."""

    def setUp(self) -> None:
        self.failed: list[str] = []

    def run_scenario(self, name: str):
        """Run a sample day headless into the scratch folder and remember its score and summary lines."""
        out_root = Path(_tmp.name)
        summary, score = run_day.run(SAMPLE / name, out_root)
        errors_file = out_root / name / run_day.INTAKE_ERRORS_FILE
        errors = errors_file.read_text(encoding="utf-8").splitlines() if errors_file.exists() else []
        expected_day = load_day(SAMPLE / name).operating_date
        self.check(name, "The run uses the day's simulated date, never the computer's", expected_day.isoformat(),
                   summary.operating_date.isoformat() if summary.operating_date else "none",
                   summary.operating_date == expected_day)
        DAY_RESULTS[name] = {
            "operating_date": summary.operating_date.isoformat() if summary.operating_date else "unknown",
            "score": run_day.score_line(score) if score else "No answer key",
            "summary": summary_text(summary),
            "intake_errors": errors,
        }
        return summary, score, errors, Store(out_root / name / run_day.DB_FILE)

    def check(self, scenario: str, what: str, expected: str, actual: object, ok: bool) -> None:
        """Record one check as a table row; remember it if it failed."""
        ROWS.append((SCENARIO_TITLES[scenario], what, expected, str(actual), bool(ok)))
        if not ok:
            self.failed.append(f"{what}: expected {expected}, got {actual}")

    def tearDown(self) -> None:
        self.assertEqual(self.failed, [], "\n".join(self.failed))


class ThreeScenarios(ScenarioTest):
    def test_normal_clean_day(self):
        summary, score, errors, store = self.run_scenario("clean_day")
        with store:
            name = "clean_day"
            fixes = sum(summary.fixes_by_code.values())
            self.check(name, "Orders read from the file", "40 orders, no file errors",
                       f"{summary.total_orders} orders, {len(errors)} file errors",
                       summary.total_orders == 40 and not errors)
            self.check(name, "Every clean order is booked", "40 booked", f"{summary.booked} booked",
                       summary.booked == 40)
            self.check(name, "Nothing is set aside for the coordinator", "0 need you",
                       f"{summary.needs_you} need you", summary.needs_you == 0)
            self.check(name, "No automatic fixes on clean orders (text clean-up only)", "0 fixes",
                       f"{fixes} fixes", fixes == 0 and summary.fixes_undone == 0)
            self.check(name, "No carrier declined, so declines cost nothing", "$0 cost of declines",
                       f"${summary.cost_of_declines:,.0f} cost of declines", summary.cost_of_declines == 0)
            self.check(name, "Answer key", "every order as the key says",
                       f"{score.clean_total - score.clean_changed} of {score.clean_total} as expected",
                       not score.mismatches)

    def test_meaningful_summer_rush_day(self):
        summary, score, errors, store = self.run_scenario("summer_rush_day")
        name = "summer_rush_day"
        key = read_key(name)
        with store:
            self.check(name, "Every planted failure handled as the answer key says",
                       f"{score.planted_total} of {score.planted_total}",
                       f"{score.planted_ok} of {score.planted_total}",
                       score.planted_total > 0 and score.planted_ok == score.planted_total)
            self.check(name, "Clean orders left unchanged", "0 clean orders changed",
                       f"{score.clean_changed} of {score.clean_total} changed", score.clean_changed == 0)

            declines = [row for row in key if row["planted"] == "CARRIER_DECLINED"]
            rebooked = []
            for row in declines:
                order = store.get_order(row["order_id"])
                if order is not None and order.status == BOOKED and order.carrier_id == row["expected_value"]:
                    rebooked.append(row["order_id"])
            self.check(name, "Orders the first carriers declined are rebooked on the carrier that accepts",
                       f"{len(declines)} of 5 on their designated carrier",
                       f"{len(rebooked)} of {len(declines)}", len(declines) == 5 and len(rebooked) == 5)

            all_decline = [row for row in key if row["planted"] == "NO_CARRIER_UNDER_CAP"]
            order = store.get_order(all_decline[0]["order_id"]) if all_decline else None
            got = f"{order.status} {order.reason_code}" if order else "missing"
            self.check(name, "The order every carrier declines goes to Needs you",
                       f"{NEEDS_YOU} NO_CARRIER_UNDER_CAP", got,
                       order is not None and order.status == NEEDS_YOU
                       and order.reason_code == "NO_CARRIER_UNDER_CAP")

            counted = summary.total_orders - summary.dropped
            share = summary.needs_you / counted if counted else 1.0
            self.check(name, "Share of orders needing a person", "15% or less",
                       f"{summary.needs_you} of {counted} ({share:.0%})", share <= 0.15)
            # Rulings 23/24: of the 5 declined orders, two rebooked dearer ($13.30 + $3.74), three cheaper ($0 each).
            self.check(name, "Cost of declines: extra paid after a decline, never negative",
                       "$17.04 ($13.30 + $3.74; the 3 that rebooked cheaper add $0)",
                       f"${summary.cost_of_declines:,.2f}", abs(summary.cost_of_declines - 17.04) < 0.005)
            self.check(name, "Identical duplicate copies dropped", "2 dropped", f"{summary.dropped} dropped",
                       summary.dropped == 2)

    def test_problem_files(self):
        summary, score, errors, store = self.run_scenario("problem_files")
        name = "problem_files"
        with store:
            self.check(name, "Bad files rejected whole, one message each", "3 file errors",
                       f"{len(errors)} file errors", len(errors) == 3)
            for file_name, problem in REJECTED_FILES.items():
                message = next((e for e in errors if e.startswith(file_name)), "")
                self.check(name, f"{file_name} is rejected with a clear message", f"names the file: {problem}",
                           message or "no message", problem in message)
            self.check(name, "The run finishes and the good files are still processed", "7 orders from 2 good files",
                       f"{summary.total_orders} orders", summary.total_orders == 7)

            key = {row["order_id"]: row for row in read_key(name)}
            for planted, what in (("WEIGHT_MISSING", "Unreadable weight '12OO' filled in from the pallet count"),
                                  ("SHIP_DATE_MISSING", "Unreadable ship date 'soon' set to the next business day")):
                row = next(r for r in key.values() if r["planted"] == planted)
                order = store.get_order(row["order_id"])
                fixes = store.fixes(row["order_id"], include_undone=False)
                made = ", ".join(f"{f['field']} = {canon(f['after'])}" for f in fixes) or "no fixes"
                got = f"{order.status.lower()}, {made}" if order else "missing"
                self.check(name, what, f"booked, {row['expected_field']} = {row['expected_value']}", got,
                           f"{row['order_id']}: planted" not in " ".join(score.mismatches)
                           and order is not None and order.status == BOOKED)

            order = store.get_order("4700011#2")
            got = f"{order.status} {order.reason_code}" if order else "missing"
            self.check(name, "Same PO with different contents is set aside", f"{NEEDS_YOU} DUPLICATE_PO", got,
                       order is not None and order.status == NEEDS_YOU and order.reason_code == "DUPLICATE_PO")
            self.check(name, "Answer key", f"{score.planted_total} of {score.planted_total} planted, 0 clean changed",
                       f"{score.planted_ok} of {score.planted_total} planted, {score.clean_changed} clean changed",
                       not score.mismatches)


class HeadlessRunTests(unittest.TestCase):
    def test_missing_day_folder_exits_1_without_a_traceback(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = run_day.main(["no_such_day"])
        self.assertEqual(code, 1)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("no_such_day", err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())

    def test_a_broken_settings_file_exits_3_with_one_plain_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            broken = Path(tmp) / "settings.json"
            broken.write_text('{"price_cap_pct": 15,', encoding="utf-8")
            out, err = io.StringIO(), io.StringIO()
            with mock.patch.object(run_day, "load_settings", lambda _path: load_settings(broken)), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = run_day.main(["clean_day", "--out", str(Path(tmp) / "runs")])
        self.assertEqual(code, run_day.CANT_START)
        self.assertEqual(code, 3)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("isn't valid JSON", err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())

    def test_main_prints_summary_and_answer_key_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = run_day.main(["clean_day", "--out", tmp])
            self.assertEqual(code, 0)
            text = out.getvalue()
            self.assertIn("40 orders", text)
            self.assertIn("Answer key: 0 of 0 planted failures handled as expected · 0 clean orders wrongly changed",
                          text)
            self.assertTrue((Path(tmp) / "clean_day" / "report" / "summary.txt").exists())

    def test_rerun_replaces_the_run_and_never_double_books(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_day.run(SAMPLE / "clean_day", Path(tmp))
            summary, score = run_day.run(SAMPLE / "clean_day", Path(tmp))
            self.assertEqual((summary.total_orders, summary.booked, summary.dropped), (40, 40, 0))
            with Store(Path(tmp) / "clean_day" / run_day.DB_FILE) as store:
                self.assertEqual(store.get_meta("day"), "2026-07-28")
                self.assertEqual(store.get_meta("day_name"), "clean_day")

    def test_answer_key_mismatch_exits_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            day = Path(tmp) / "clean_day"
            shutil.copytree(SAMPLE / "clean_day", day)
            key = read_key("clean_day")
            key[0]["expected_outcome"], key[0]["expected_reason"] = "needs_you", "ADDR_NEW_DESTINATION"
            with open(day / "answer_key.csv", "w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(key[0]))
                writer.writeheader()
                writer.writerows(key)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = run_day.main([str(day), "--out", str(Path(tmp) / "runs")])
            self.assertEqual(code, 2)
            self.assertIn(key[0]["order_id"], out.getvalue())
            self.assertIn("1 clean order wrongly changed", out.getvalue())


if __name__ == "__main__":
    unittest.main()
