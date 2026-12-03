"""A sample day: its day.json, the feed that releases orders as the clock reaches them, and the carriers' answers."""
from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path
from typing import TYPE_CHECKING

from freight_desk.clock import SimClock
from freight_desk.intake import read_order_file
from freight_desk.models import Order

if TYPE_CHECKING:  # only for the type hint; the engine is passed in, never built here
    from freight_desk.engine import Engine

ORDERS_FILE = "orders.csv"
RESPONSES_FILE = "carrier_responses.csv"
ANSWER_KEY_FILE = "answer_key.csv"
DAY_FILE = "day.json"
# Files in a day folder that are never order files.
NOT_ORDER_FILES = {DAY_FILE, ANSWER_KEY_FILE, RESPONSES_FILE}


@dataclass
class Day:
    """One sample day: its folder, the operating date that counts as "today", and the simulated day's start and end."""

    name: str
    folder: Path
    operating_date: date
    start: time
    end: time

    @property
    def orders_file(self) -> Path:
        """Return the path of the day's orders file."""
        return self.folder / ORDERS_FILE

    @property
    def responses_file(self) -> Path:
        """Return the path of the day's carrier responses file."""
        return self.folder / RESPONSES_FILE

    @property
    def answer_key_file(self) -> Path:
        """Return the path of the day's answer key."""
        return self.folder / ANSWER_KEY_FILE


def _clock_time(text: str) -> time:
    """Read 'HH:MM' as a time."""
    return datetime.strptime(text.strip(), "%H:%M").time()


def load_day(folder: Path) -> Day:
    """Read a sample day's day.json (operating_date, start, end and an optional name)."""
    folder = Path(folder)
    data = json.loads((folder / DAY_FILE).read_text(encoding="utf-8"))
    return Day(
        name=data.get("name", folder.name),
        folder=folder,
        operating_date=date.fromisoformat(data["operating_date"]),
        start=_clock_time(data["start"]),
        end=_clock_time(data["end"]),
    )


def _arrival(order: Order) -> time:
    """Return when the order comes in; an unreadable arrival time counts as the very start of the day."""
    try:
        return _clock_time(order.arrival_time)
    except (ValueError, AttributeError):
        return time(0, 0)


class DayFeed:
    """Hands out a day's orders as the simulated clock reaches each one's arrival time, each order once."""

    def __init__(self, orders: list[Order]) -> None:
        """Keep the orders waiting, earliest arrival first (ties keep their file order)."""
        self._waiting = sorted(orders, key=_arrival)

    def due(self, now: datetime) -> list[Order]:
        """Return (and stop holding) every waiting order whose arrival time is at or before now."""
        released = [order for order in self._waiting if _arrival(order) <= now.time()]
        self._waiting = [order for order in self._waiting if _arrival(order) > now.time()]
        return released

    @property
    def remaining(self) -> int:
        """Return how many orders have not arrived yet."""
        return len(self._waiting)


def _key(text: str) -> str:
    """Trim and uppercase a PO number or carrier ID so lookups ignore spaces and case."""
    return text.strip().upper()


class FileResponses:
    """Carrier answers read from carrier_responses.csv: a listed decline declines, everything else accepts."""

    def __init__(self, path: Path) -> None:
        """Read the declines from the file; a missing file means every carrier accepts every order."""
        self._declines: set[tuple[str, str]] = set()
        path = Path(path)
        if not path.exists():
            return
        with open(path, newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                if (row.get("response") or "").strip().lower() == "decline":
                    self._declines.add((_key(row["po_number"]), _key(row["carrier_id"])))

    def responds(self, po_number: str, carrier_id: str) -> str:
        """Return "decline" if the file lists this carrier declining this PO, otherwise "accept"."""
        return "decline" if (_key(po_number), _key(carrier_id)) in self._declines else "accept"


def read_day_orders(day: Day) -> tuple[list[Order], list[str], list[str]]:
    """Read a day's orders.csv, or else every order file in its folder; return the orders, errors and rejected files."""
    if day.orders_file.exists():
        files = [day.orders_file]
    else:
        files = sorted(p for p in day.folder.iterdir()
                       if p.is_file() and p.name not in NOT_ORDER_FILES
                       and not p.name.startswith("."))  # .DS_Store and other hidden files are never orders
    orders, errors, rejected = [], [], []
    for path in files:
        result = read_order_file(path)
        orders.extend(result.orders)
        errors.extend(result.errors)
        if result.errors:
            rejected.append(path.name)
    return orders, errors, rejected


def run_day_through(engine: Engine, day: Day, clock: SimClock, feed: DayFeed) -> None:
    """Run the day tick by tick (ingest arrivals, tick the engine) until every order is in and the day has ended."""
    tick_minutes = engine.settings.tick_minutes
    for _ in range(24 * 60 // tick_minutes + 1):  # never more than one simulated day of ticks
        arrived = feed.due(clock.now())
        if arrived:
            engine.ingest(arrived)
        engine.tick()
        if feed.remaining == 0 and clock.now().time() >= day.end:
            return
        clock.advance(tick_minutes)
    raise RuntimeError(f"{day.name}: the simulated day never reached its end at {day.end:%H:%M}")
