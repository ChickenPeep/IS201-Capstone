"""Run one sample day with no window (design §5, §9): process it, print the summary and score, write the report.

    python run_day.py summer_rush_day            (a name under data/sample/, or a path to a day folder)
    python run_day.py clean_day --out somewhere  (write the run somewhere other than output/runs/)

The run keeps its own database at output/runs/<day>/freight_desk.db, replaced on every run, and never
touches the window's freight_desk.db. Exit code: 0 done, 1 no such day folder, 2 answer-key mismatches,
3 can't start (Python older than 3.10, pandas or seaborn missing, or a broken settings file).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
if str(REPO_ROOT) not in sys.path:  # so the script also runs from another folder
    sys.path.insert(0, str(REPO_ROOT))

CANT_START = 3  # exit code: Python too old, a package missing, or the settings file can't be used

# First, before anything that needs Python 3.10: an old Python ends in one plain message.
# (This file and freight_desk/startup.py stay readable by older Pythons so the check can run.)
from freight_desk import startup  # noqa: E402

startup.stop_if(startup.python_problem(), CANT_START)
startup.stop_if(startup.packages_problem(), CANT_START)

from freight_desk.answer_check import AnswerScore, check_answers, score_line  # noqa: E402
from freight_desk.clock import SimClock  # noqa: E402
from freight_desk.day import DAY_FILE, DayFeed, FileResponses, load_day, read_day_orders, run_day_through  # noqa: E402
from freight_desk.engine import Engine  # noqa: E402
from freight_desk.reference import load_reference  # noqa: E402
from freight_desk.report import ReportSummary, build_report, summary_text  # noqa: E402
from freight_desk.settings import SettingsError, load_settings  # noqa: E402
from freight_desk.store import Store  # noqa: E402

SAMPLE_FOLDER = REPO_ROOT / "data" / "sample"
REFERENCE_FOLDER = REPO_ROOT / "data" / "reference"
RUNS_FOLDER = REPO_ROOT / "output" / "runs"
DB_FILE = "freight_desk.db"
REPORT_FOLDER = "report"
INTAKE_ERRORS_FILE = "intake_errors.txt"


def run(day_folder: Path, out_root: Path = RUNS_FOLDER,
        reference_folder: Path = REFERENCE_FOLDER) -> tuple[ReportSummary, AnswerScore | None]:
    """Process one sample day into a fresh out_root/<day>/ database, write its report, and score it if it has a key."""
    day = load_day(Path(day_folder))
    run_folder = Path(out_root) / day.name
    run_folder.mkdir(parents=True, exist_ok=True)
    for old in (run_folder / DB_FILE, run_folder / INTAKE_ERRORS_FILE):
        old.unlink(missing_ok=True)  # a re-run replaces the last one; it never adds to it

    orders, errors, _rejected = read_day_orders(day)
    if errors:
        (run_folder / INTAKE_ERRORS_FILE).write_text("\n".join(errors) + "\n", encoding="utf-8", newline="\n")

    settings = load_settings(Path(reference_folder) / "settings.json")
    with Store(run_folder / DB_FILE) as store:
        store.set_meta("day", day.operating_date.isoformat())
        store.set_meta("day_name", day.name)
        clock = SimClock(day.operating_date, day.start)
        engine = Engine(load_reference(Path(reference_folder)), settings, store,
                        FileResponses(day.responses_file), clock)
        run_day_through(engine, day, clock, DayFeed(orders))
        summary = build_report(store, run_folder / REPORT_FOLDER, settings)
        score = check_answers(store, day.answer_key_file) if day.answer_key_file.exists() else None
    return summary, score


def find_day(name_or_path: str) -> Path | None:
    """Return the day folder for a sample-day name or a path, or None if there is no such folder with a day.json."""
    for folder in (Path(name_or_path), SAMPLE_FOLDER / name_or_path):
        if (folder / DAY_FILE).is_file():
            return folder
    return None


def shown(path: Path) -> Path:
    """Return the path relative to the current folder when it is inside it, so the printout stays short."""
    path, here = path.resolve(), Path.cwd().resolve()
    if here in path.parents and here != Path(here.anchor):
        return path.relative_to(here)
    return path


def main(argv: list[str] | None = None) -> int:
    """Run the day named on the command line, print the summary, the answer-key score and any intake errors."""
    parser = argparse.ArgumentParser(description="Process one sample day with no window.")
    parser.add_argument("day", help="a sample day under data/sample/ (e.g. summer_rush_day) or a path to a day folder")
    parser.add_argument("--out", default=str(RUNS_FOLDER), help="where to write the run (default: output/runs)")
    args = parser.parse_args(argv)

    folder = find_day(args.day)
    if folder is None:
        names = ", ".join(sorted(p.name for p in SAMPLE_FOLDER.iterdir() if (p / DAY_FILE).is_file()))
        print(f"No sample day called '{args.day}'. Pick one of: {names}, or give the path to a day folder.",
              file=sys.stderr)
        return 1

    out_root = Path(args.out)
    try:
        summary, score = run(folder, out_root)
    except SettingsError as error:
        print(error, file=sys.stderr)
        return CANT_START
    run_folder = out_root / load_day(folder).name
    print(summary_text(summary))
    if score is not None:
        print(score_line(score))
        for line in score.mismatches:
            print(f"  mismatch: {line}")
    errors_file = run_folder / INTAKE_ERRORS_FILE
    if errors_file.exists():
        print("Files rejected at intake:")
        for line in errors_file.read_text(encoding="utf-8").splitlines():
            print(f"  {line}")
    print(f"Report written to {shown(run_folder / REPORT_FOLDER)}")
    return 2 if score is not None and score.mismatches else 0


if __name__ == "__main__":
    sys.exit(main())
