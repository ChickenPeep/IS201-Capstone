"""The desk behind the window: the database, the active day, the demo feed, the inbox and every coordinator action.

No tkinter here. The window asks the desk to do things and redraws from what the store then holds,
so the whole working day can be driven (and tested) without a screen.
"""
from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from freight_desk.clock import SimClock
from freight_desk.day import DAY_FILE, Day, DayFeed, FileResponses, load_day, read_day_orders
from freight_desk.engine import DECLINED, Engine
from freight_desk.intake import read_order_file
from freight_desk.models import BOOKED, DROPPED, NEEDS_YOU, Order
from freight_desk.reference import Reference, load_reference
from freight_desk.report import ReportSummary, build_report
from freight_desk.settings import Settings, load_settings
from freight_desk.store import Store

EDIT_ACTIONS = ("edit_field", "accept_suggestion", "undo_fix")  # a person changed the order's data by hand


REPO_ROOT = Path(__file__).resolve().parents[2]

log = logging.getLogger(__name__)

# Engine actions a queue option may name, other than edit_field (which needs a field and a value).
SIMPLE_ACTIONS = {"accept_suggestion", "confirm", "choose_carrier", "hold", "release", "cancel"}


@dataclass
class DeskPaths:
    """Where the window keeps its database, watches for order files and writes reports and archives."""

    db: Path
    inbox: Path
    reports: Path
    archive: Path
    samples: Path
    reference: Path

    @property
    def processed(self) -> Path:
        """Return the folder inbox files move to once they have been read."""
        return self.inbox / "processed"

    @classmethod
    def default(cls) -> DeskPaths:
        """Return the standard locations, found from the package folder rather than the current folder."""
        return cls(db=REPO_ROOT / "freight_desk.db", inbox=REPO_ROOT / "data" / "inbox",
                   reports=REPO_ROOT / "output" / "reports", archive=REPO_ROOT / "output" / "archive",
                   samples=REPO_ROOT / "data" / "sample", reference=REPO_ROOT / "data" / "reference")


def _free_path(folder: Path, stem: str, suffix: str) -> Path:
    """Return folder/stem+suffix, or stem-2, stem-3 … when that name is taken, so nothing is overwritten."""
    candidate = folder / f"{stem}{suffix}"
    number = 2
    while candidate.exists():
        candidate = folder / f"{stem}-{number}{suffix}"
        number += 1
    return candidate


def _reason(error: OSError) -> str:
    """Return an OS error's plain reason, e.g. "Permission denied", without the file paths it carries."""
    return (error.strerror or type(error).__name__).rstrip(".").lower()


class Desk:
    """One working day: the store, engine, simulated clock and demo feed, plus the coordinator's actions."""

    def __init__(self, paths: DeskPaths, settings: Settings | None = None, ref: Reference | None = None) -> None:
        """Open the database (creating it if missing) and the active day; an empty database starts the default day."""
        self.paths = paths
        self.settings = settings or load_settings(paths.reference / "settings.json")
        self.ref = ref or load_reference(paths.reference)
        self.store = Store(paths.db)
        self.day_errors: list[str] = []
        self.price_note = ""  # why the latest action booked at another price than its card showed
        self._unmovable: set[str] = set()  # inbox files whose failed move was already reported
        fresh = not self.store.orders()
        name = self.store.get_meta("day_name") or self.settings.default_day
        if not (paths.samples / name / DAY_FILE).is_file():
            name = self.settings.default_day
        self._open_day(name, fresh)

    # ---------------------------------------------------------------- the day

    def _open_day(self, name: str, fresh: bool) -> None:
        """Load a sample day: clock at its start (or where it was saved), its feed, and an engine over the store."""
        self.day: Day = load_day(self.paths.samples / name)
        orders, self.day_errors, _rejected = read_day_orders(self.day)
        self.clock = SimClock(self.day.operating_date, self.day.start)
        saved = None if fresh else self.store.get_meta("clock")
        if saved:
            minutes = (datetime.fromisoformat(saved) - self.clock.now()).total_seconds() // 60
            self.clock.advance(int(max(0, minutes)))
        self.feed = DayFeed(orders)
        self._started = bool(saved)
        if self._started:
            self.feed.due(self.clock.now())  # these already arrived before the window was closed
        self.store.set_meta("day", self.day.operating_date.isoformat())
        self.store.set_meta("day_name", self.day.name)
        self.engine = Engine(self.ref, self.settings, self.store, FileResponses(self.day.responses_file), self.clock)

    def day_names(self) -> list[str]:
        """Return the sample days a new day can start from."""
        return sorted(p.name for p in self.paths.samples.iterdir() if (p / DAY_FILE).is_file())

    @property
    def complete(self) -> bool:
        """Return True once every order of the day has arrived and the clock has reached the day's end."""
        return self.feed.remaining == 0 and self.clock.now().time() >= self.day.end

    def demo_tick(self) -> dict | None:
        """Move the day on one step (the first step works the start time), bring in what has arrived and run the loop.

        Returns the engine's counts, or None when the day is already complete.
        """
        if self.complete:
            return None
        with self.store.batch():  # one commit for the whole step
            if self._started:
                self.clock.advance(self.settings.tick_minutes)
            self._started = True
            arrived = self.feed.due(self.clock.now())
            if arrived:
                self.engine.ingest(arrived)
            counts = self.engine.tick()
            self.store.set_meta("clock", self.clock.now().isoformat())
        return counts

    def start_new_day(self, name: str) -> list[str]:
        """Archive today's database, then start the named sample day fresh; return its file errors.

        When the archive move fails, today stays open as it was and a ValueError says so in plain words.
        """
        self.store.close()
        if self.paths.db.exists():
            stamp = self.clock.now().strftime("%Y-%m-%dT%H%M")  # the simulated time: the tool never reads the real date
            try:
                self.paths.archive.mkdir(parents=True, exist_ok=True)
                shutil.move(str(self.paths.db), str(_free_path(self.paths.archive, f"freight_desk-{stamp}", ".db")))
            except OSError as error:
                self._reopen_today()
                raise ValueError(f"Today couldn't be moved to the archive folder ({_reason(error)}), so the new day "
                                 "didn't start. Today is still open.") from error
        self.store = Store(self.paths.db)
        self._open_day(name, fresh=True)
        return list(self.day_errors)

    def _reopen_today(self) -> None:
        """Open today's database and day again after a failed archive; a failure there is said in plain words."""
        try:
            self.store = Store(self.paths.db)
            self._open_day(self.day.name, fresh=False)
        except Exception as error:  # noqa: BLE001 - sqlite and file errors alike; the details go to the log
            log.exception("Reopening today's database failed")
            raise ValueError("Today couldn't be moved to the archive folder, and it couldn't be opened again either. "
                             "Nothing was deleted. Close Freight Desk and open it again.") from error

    # ---------------------------------------------------------------- order files

    def _bring_in(self, path: Path) -> tuple[int, list[str]]:
        """Read one order file and run what it holds through the loop; return (orders brought in, file errors)."""
        result = read_order_file(path)
        if result.orders:
            self.engine.ingest(result.orders)
            self.engine.tick()
        return len(result.orders), list(result.errors)

    def poll_inbox(self) -> list[dict]:
        """Move each inbox CSV to processed/, then bring it in; return {"file", "count", "problem", "errors"} per file.

        Moving first means a file is never read twice. A file that can't be moved stays in the inbox unread and is
        reported once (not on every look); a file that can't be read reports why in its errors.
        """
        if not self.paths.inbox.is_dir():
            return []
        results = []
        for path in sorted(self.paths.inbox.glob("*.csv")):
            if path.name.startswith(".") or not path.is_file():
                continue
            try:
                self.paths.processed.mkdir(parents=True, exist_ok=True)
                moved = Path(shutil.move(str(path), str(_free_path(self.paths.processed, path.stem, path.suffix))))
            except OSError as error:
                if path.name not in self._unmovable:
                    self._unmovable.add(path.name)
                    results.append({"file": path.name, "count": 0, "problem": "move", "errors": [
                        f"{path.name} couldn't be moved to inbox/processed ({_reason(error)}), so it wasn't read. "
                        "It will be read once it can be moved."]})
                continue
            self._unmovable.discard(path.name)
            try:
                count, errors = self._bring_in(moved)
            except OSError as error:
                count, errors = 0, [f"{path.name} couldn't be read ({_reason(error)}). It is in inbox/processed."]
            results.append({"file": path.name, "count": count, "problem": "read", "errors": errors})
        return results

    def import_file(self, path: Path) -> tuple[int, list[str]]:
        """Bring in an order file the coordinator picked, leaving the file where it is."""
        return self._bring_in(Path(path))

    # ---------------------------------------------------------------- reading

    def search_orders(self, term: str | None) -> list[Order]:
        """Return every order matching a search on PO, school, ZIP, carrier code or carrier name, in order-id order."""
        term = (term or "").strip()
        if not term:
            return self.store.orders()
        wanted = term.lower()
        carriers = {c.carrier_id for c in self.ref.carriers if wanted in c.name.lower()}
        found = {o.order_id: o for o in self.store.orders(search=term)}
        if carriers:
            found.update((o.order_id, o) for o in self.store.orders() if o.carrier_id in carriers)
        return sorted(found.values(), key=lambda o: o.order_id)

    def edited_ids(self) -> set[str]:
        """Return the orders a person changed by hand (edited a field, used a suggestion or undid a fix)."""
        return {d["order_id"] for d in self.store.decisions() if d["action"] in EDIT_ACTIONS}

    def decisions_by_order(self) -> dict[str, list[dict]]:
        """Return each order a person acted on → its decisions, oldest first (for who-did-it marks)."""
        found: dict[str, list[dict]] = {}
        for decision in self.store.decisions():
            found.setdefault(decision["order_id"], []).append(decision)
        return found

    def counts(self) -> dict:
        """Count the day for the status line: orders (dropped copies aside), handled on their own, needing you."""
        touched = {d["order_id"] for d in self.store.decisions()}
        live = [(order_id, status) for order_id, status in self.store.statuses() if status != DROPPED]
        return {
            "total": len(live),
            "handled": sum(1 for order_id, status in live if status == BOOKED and order_id not in touched),
            "need_you": sum(1 for _order_id, status in live if status == NEEDS_YOU),
        }

    def carrier_name(self, carrier_id: str | None) -> str | None:
        """Return a carrier's name from the reference data, or None for no carrier."""
        if not carrier_id:
            return None
        return next((c.name for c in self.ref.carriers if c.carrier_id == carrier_id), carrier_id)

    def declined_carriers(self, order_id: str) -> set[str]:
        """Return the carriers that have said no to this order."""
        return {e["data"]["carrier_id"] for e in self.store.events(order_id)
                if e["kind"] == DECLINED and e["data"] and e["data"].get("carrier_id")}

    def ship_to(self, order: Order):
        """Return the known delivery address record for the order (receiving hours, dock), or None."""
        return self.ref.find_ship_to(order.customer_id, order.street, order.zip)

    # ---------------------------------------------------------------- the coordinator's actions

    def act(self, order_id: str, option: dict) -> Order:
        """Run one queue option on the order and return the order as it now stands; a refused action raises ValueError."""
        action = option["action"]
        if action not in SIMPLE_ACTIONS:
            raise ValueError("That choice needs more from you first")
        before = self.store.get_order(order_id)
        declined_before = self.declined_carriers(order_id)
        getattr(self.engine, action)(order_id, **option.get("args", {}))
        after = self.store.get_order(order_id)
        self.price_note = self._price_note(before, after, action, declined_before)
        return after

    def _price_note(self, before: Order | None, after: Order, action: str, declined_before: set[str]) -> str:
        """Say why a booking's price isn't the one its card showed ("" when it is, or nothing was booked)."""
        wanted = {"confirm": "As ordered", "accept_suggestion": "Suggested address"}.get(action)
        shown = next((o.get("price") for o in (before.options if before else []) if wanted and o.get("label") == wanted),
                     None)
        if after.status != BOOKED or shown is None or after.price is None or abs(after.price - shown) < 0.005:
            return ""
        said_no = [self.carrier_name(c) for c in sorted(self.declined_carriers(after.order_id) - declined_before)]
        why = f"{', '.join(said_no)} declined" if said_no else "the prices changed since it was shown"
        return f". Not the ${shown:,.2f} shown: {why}"

    def edit(self, order_id: str, field: str, raw: str) -> Order:
        """Change one field of the order from typed text and return the order as it now stands."""
        self.price_note = ""
        self.engine.edit_field(order_id, field, raw)
        return self.store.get_order(order_id)

    def undo(self, order_id: str, fix_id: int) -> Order:
        """Undo one automatic fix on the order and return the order as it now stands."""
        self.price_note = ""
        self.engine.undo_fix(order_id, fix_id)
        return self.store.get_order(order_id)

    def save_report(self) -> tuple[ReportSummary, Path]:
        """Write the day's report to reports/<operating date>/ and return its summary and folder."""
        folder = self.paths.reports / self.day.operating_date.isoformat()
        return build_report(self.store, folder, self.settings), folder

    def close(self) -> None:
        """Close the database."""
        self.store.close()
