"""The sqlite store: what lasts after the program closes (orders, timeline, fixes, decisions, bookings, capacity)."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path

from freight_desk.models import NEEDS_YOU, ORDER_DATE_FIELDS, Fix, Order, Quote

MEMORY = ":memory:"

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY,
    po_number TEXT NOT NULL,
    status TEXT NOT NULL,
    due_date TEXT,
    school_name TEXT,
    zip TEXT,
    carrier_id TEXT,
    data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS orders_po ON orders (po_number);
CREATE INDEX IF NOT EXISTS orders_status ON orders (status);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id TEXT NOT NULL,
    po_number TEXT NOT NULL,
    at TEXT NOT NULL,
    kind TEXT NOT NULL,
    message TEXT NOT NULL,
    data TEXT
);
CREATE INDEX IF NOT EXISTS events_order ON events (order_id);

CREATE TABLE IF NOT EXISTS fixes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id TEXT NOT NULL,
    po_number TEXT NOT NULL,
    at TEXT NOT NULL,
    code TEXT NOT NULL,
    field TEXT NOT NULL,
    before TEXT,
    after TEXT,
    evidence TEXT NOT NULL,
    undone INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS fixes_order ON fixes (order_id);

CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id TEXT NOT NULL,
    po_number TEXT NOT NULL,
    at TEXT NOT NULL,
    who TEXT NOT NULL,
    action TEXT NOT NULL,
    detail TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS decisions_order ON decisions (order_id);

CREATE TABLE IF NOT EXISTS bookings (
    order_id TEXT PRIMARY KEY,
    po_number TEXT NOT NULL,
    carrier_id TEXT NOT NULL,
    ship_date TEXT NOT NULL,
    price REAL NOT NULL,
    benchmark REAL,
    entered_price REAL,
    booked_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS capacity_used (
    carrier_id TEXT NOT NULL,
    ship_date TEXT NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (carrier_id, ship_date)
);

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""

# Columns the order search looks in.
SEARCH_COLUMNS = ("order_id", "po_number", "school_name", "zip", "carrier_id")


def _to_json(value: object) -> str:
    """Encode a value as JSON, writing dates as ISO text and sets as sorted lists; refuse anything else."""

    def fallback(obj: object) -> object:
        if isinstance(obj, date):  # datetime is a date too
            return obj.isoformat()
        if isinstance(obj, (set, frozenset)):
            return sorted(obj)
        raise TypeError(f"Cannot store a {type(obj).__name__} value")

    return json.dumps(value, default=fallback)


def _fix_value(field: str, text: str | None) -> object:
    """Decode a fix's before/after value, turning ISO text back into a date for the order's date fields."""
    value = _from_json(text)
    if field in ORDER_DATE_FIELDS and isinstance(value, str):
        return date.fromisoformat(value)
    return value


def _from_json(text: str | None) -> object:
    """Decode JSON text, keeping a missing value as None."""
    return None if text is None else json.loads(text)


def _event(r) -> dict:
    """Turn one events row into the dict the timeline uses."""
    return {
        "id": r["id"], "order_id": r["order_id"], "po_number": r["po_number"],
        "at": datetime.fromisoformat(r["at"]), "kind": r["kind"], "message": r["message"],
        "data": _from_json(r["data"]),
    }


class Store:
    """A sqlite database holding every order, its timeline and the coordinator's history."""

    def __init__(self, path: Path | str) -> None:
        """Open (and create if needed) the database at path; ":memory:" keeps it in memory only."""
        if str(path) != MEMORY:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path))
        self._db.row_factory = sqlite3.Row
        if str(path) != MEMORY:
            # Write-ahead logging: a commit appends to a log instead of rewriting the file and waiting for the disk
            # twice. On Windows each plain commit cost about a millisecond, and a busy demo step makes hundreds.
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("PRAGMA synchronous=NORMAL")
        self._batch = 0
        self._db.executescript(SCHEMA)
        self._db.commit()

    def close(self) -> None:
        """Close the database connection."""
        self._db.close()

    def __enter__(self) -> Store:
        """Use the store in a with-block."""
        return self

    def __exit__(self, *exc: object) -> None:
        """Close the store when the with-block ends."""
        self.close()

    def _write(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        """Run one write statement and commit it at once so it survives a crash (inside batch(), at its end)."""
        cursor = self._db.execute(sql, params)
        if not self._batch:
            self._db.commit()
        return cursor

    @contextmanager
    def batch(self):
        """Commit every write made inside the with-block once, at its end (one demo step is one commit)."""
        self._batch += 1
        try:
            yield self
        finally:
            self._batch -= 1
            if not self._batch:
                self._db.commit()

    def _po_for(self, order_id: str) -> str:
        """Return the PO number of a saved order, or the order_id itself if it is not saved yet."""
        row = self._db.execute("SELECT po_number FROM orders WHERE order_id = ?", (order_id,)).fetchone()
        return row["po_number"] if row else order_id

    # ---- orders ----

    def save_order(self, order: Order) -> None:
        """Insert or update an order under its order_id (which must be set)."""
        if not order.order_id:
            raise ValueError(f"Order {order.po_number} has no order_id")
        due = order.due_date.isoformat() if order.due_date else None
        # An upsert (not INSERT OR REPLACE) keeps the row's rowid, so "oldest first" stays true after updates.
        self._write(
            """
            INSERT INTO orders (order_id, po_number, status, due_date, school_name, zip, carrier_id, data)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (order_id) DO UPDATE SET
                po_number = excluded.po_number, status = excluded.status, due_date = excluded.due_date,
                school_name = excluded.school_name, zip = excluded.zip, carrier_id = excluded.carrier_id,
                data = excluded.data
            """,
            (
                order.order_id, order.po_number, order.status, due, order.school_name,
                order.zip, order.carrier_id, _to_json(order.to_dict()),
            ),
        )

    def get_order(self, order_id: str) -> Order | None:
        """Return the order saved under order_id, or None."""
        row = self._db.execute("SELECT data FROM orders WHERE order_id = ?", (order_id,)).fetchone()
        return Order.from_dict(json.loads(row["data"])) if row else None

    def orders(self, status: str | None = None, search: str | None = None) -> list[Order]:
        """Return orders, optionally of one status and matching a case-insensitive search; "Needs you" by due date."""
        where: list[str] = []
        params: list[object] = []
        if status is not None:
            where.append("status = ?")
            params.append(status)
        if search:
            term = search.lower()
            matches = [f"instr(lower(coalesce({col}, '')), ?) > 0" for col in SEARCH_COLUMNS]
            where.append("(" + " OR ".join(matches) + ")")
            params.extend([term] * len(SEARCH_COLUMNS))
        sql = "SELECT data FROM orders"
        if where:
            sql += " WHERE " + " AND ".join(where)
        if status == NEEDS_YOU:
            sql += " ORDER BY due_date IS NULL, due_date, order_id"
        else:
            sql += " ORDER BY order_id"
        return [Order.from_dict(json.loads(r["data"])) for r in self._db.execute(sql, params)]

    def statuses(self) -> list[tuple[str, str]]:
        """Return (order_id, status) for every order, without loading the orders (fast, for counting)."""
        return [(r["order_id"], r["status"]) for r in self._db.execute("SELECT order_id, status FROM orders")]

    def orders_with_po(self, po_number: str) -> list[Order]:
        """Return every saved order carrying this PO number, oldest first."""
        rows = self._db.execute("SELECT data FROM orders WHERE po_number = ? ORDER BY rowid", (po_number,))
        return [Order.from_dict(json.loads(r["data"])) for r in rows]

    def next_order_id(self, po_number: str) -> str:
        """Return the order_id the next arrival of this PO should get: the PO itself, else "<PO>#<highest + 1>"."""
        if self.get_order(po_number) is None:
            return po_number
        prefix = f"{po_number}#"
        highest = 1  # the PO itself counts as copy 1
        rows = self._db.execute("SELECT order_id FROM orders WHERE po_number = ?", (po_number,))
        for row in rows:
            suffix = row["order_id"][len(prefix):] if row["order_id"].startswith(prefix) else ""
            if suffix.isascii() and suffix.isdigit():
                highest = max(highest, int(suffix))
        return f"{prefix}{highest + 1}"

    # ---- timeline ----

    def add_event(self, order_id: str, at: datetime, kind: str, message: str, data: dict | None = None) -> None:
        """Append one entry to an order's timeline."""
        self._write(
            "INSERT INTO events (order_id, po_number, at, kind, message, data) VALUES (?, ?, ?, ?, ?, ?)",
            (order_id, self._po_for(order_id), at.isoformat(), kind, message,
             None if data is None else _to_json(data)),
        )

    def events(self, order_id: str) -> list[dict]:
        """Return an order's timeline, oldest first."""
        rows = self._db.execute("SELECT * FROM events WHERE order_id = ? ORDER BY at, id", (order_id,))
        return [_event(r) for r in rows]

    def events_by_order(self) -> dict[str, list[dict]]:
        """Return every order's timeline in one query, oldest first, keyed by order id (for day-wide counts)."""
        timelines: dict[str, list[dict]] = {}
        for r in self._db.execute("SELECT * FROM events ORDER BY at, id"):
            timelines.setdefault(r["order_id"], []).append(_event(r))
        return timelines

    # ---- automatic fixes ----

    def add_fix(self, order_id: str, at: datetime, fix: Fix) -> int:
        """Record an automatic fix and return its id."""
        cursor = self._write(
            """INSERT INTO fixes (order_id, po_number, at, code, field, before, after, evidence)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (order_id, self._po_for(order_id), at.isoformat(), fix.code, fix.field,
             _to_json(fix.before), _to_json(fix.after), _to_json(fix.evidence)),
        )
        return cursor.lastrowid

    def fixes(self, order_id: str | None = None, include_undone: bool = True) -> list[dict]:
        """Return recorded fixes (for one order or all), oldest first, optionally leaving out undone ones."""
        where: list[str] = []
        params: list[object] = []
        if order_id is not None:
            where.append("order_id = ?")
            params.append(order_id)
        if not include_undone:
            where.append("undone = 0")
        sql = "SELECT * FROM fixes"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY at, id"
        return [
            {
                "id": r["id"], "order_id": r["order_id"], "po_number": r["po_number"],
                "at": datetime.fromisoformat(r["at"]), "code": r["code"], "field": r["field"],
                "before": _fix_value(r["field"], r["before"]), "after": _fix_value(r["field"], r["after"]),
                "evidence": _from_json(r["evidence"]), "undone": bool(r["undone"]),
            }
            for r in self._db.execute(sql, params)
        ]

    def mark_fix_undone(self, fix_id: int) -> None:
        """Flag a fix as undone by the coordinator."""
        cursor = self._write("UPDATE fixes SET undone = 1 WHERE id = ?", (fix_id,))
        if cursor.rowcount == 0:
            raise KeyError(f"No fix with id {fix_id}")

    # ---- coordinator decisions ----

    def add_decision(self, order_id: str, at: datetime, who: str, action: str, detail: str) -> None:
        """Record one coordinator action on an order."""
        self._write(
            "INSERT INTO decisions (order_id, po_number, at, who, action, detail) VALUES (?, ?, ?, ?, ?, ?)",
            (order_id, self._po_for(order_id), at.isoformat(), who, action, detail),
        )

    def decisions(self, order_id: str | None = None) -> list[dict]:
        """Return coordinator decisions (for one order or all), oldest first."""
        if order_id is None:
            rows = self._db.execute("SELECT * FROM decisions ORDER BY at, id")
        else:
            rows = self._db.execute("SELECT * FROM decisions WHERE order_id = ? ORDER BY at, id", (order_id,))
        return [
            {
                "id": r["id"], "order_id": r["order_id"], "po_number": r["po_number"],
                "at": datetime.fromisoformat(r["at"]), "who": r["who"], "action": r["action"],
                "detail": r["detail"],
            }
            for r in rows
        ]

    # ---- bookings ----

    def add_booking(
        self, order_id: str, quote: Quote, benchmark: float | None, entered_price: float | None, at: datetime
    ) -> None:
        """Record (or replace) the booking for an order."""
        self._write(
            """
            INSERT INTO bookings (order_id, po_number, carrier_id, ship_date, price, benchmark, entered_price, booked_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (order_id) DO UPDATE SET
                po_number = excluded.po_number, carrier_id = excluded.carrier_id, ship_date = excluded.ship_date,
                price = excluded.price, benchmark = excluded.benchmark, entered_price = excluded.entered_price,
                booked_at = excluded.booked_at
            """,
            (order_id, self._po_for(order_id), quote.carrier_id, quote.ship_date.isoformat(), quote.price,
             benchmark, entered_price, at.isoformat()),
        )

    def remove_booking(self, order_id: str) -> None:
        """Delete an order's booking, if it has one."""
        self._write("DELETE FROM bookings WHERE order_id = ?", (order_id,))

    def bookings(self) -> list[dict]:
        """Return every booking, by order_id."""
        rows = self._db.execute("SELECT * FROM bookings ORDER BY order_id")
        return [
            {
                "order_id": r["order_id"], "po_number": r["po_number"], "carrier_id": r["carrier_id"],
                "ship_date": date.fromisoformat(r["ship_date"]), "price": r["price"],
                "benchmark": r["benchmark"], "entered_price": r["entered_price"],
                "booked_at": datetime.fromisoformat(r["booked_at"]),
            }
            for r in rows
        ]

    # ---- carrier capacity (satisfies carriers.Capacity) ----

    def used(self, carrier_id: str, ship_date: date) -> int:
        """Return how many of the carrier's slots are used on this ship date."""
        row = self._db.execute(
            "SELECT count FROM capacity_used WHERE carrier_id = ? AND ship_date = ?",
            (carrier_id, ship_date.isoformat()),
        ).fetchone()
        return row["count"] if row else 0

    def take(self, carrier_id: str, ship_date: date) -> None:
        """Use one of the carrier's slots on this ship date."""
        self._write(
            """INSERT INTO capacity_used (carrier_id, ship_date, count) VALUES (?, ?, 1)
               ON CONFLICT (carrier_id, ship_date) DO UPDATE SET count = count + 1""",
            (carrier_id, ship_date.isoformat()),
        )

    def give_back(self, carrier_id: str, ship_date: date) -> None:
        """Free one of the carrier's slots on this ship date (never going below zero)."""
        self._write(
            "UPDATE capacity_used SET count = MAX(count - 1, 0) WHERE carrier_id = ? AND ship_date = ?",
            (carrier_id, ship_date.isoformat()),
        )

    # ---- meta ----

    def set_meta(self, key: str, value: str) -> None:
        """Save a setting value (stored as text) under key."""
        self._write(
            "INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            (key, None if value is None else str(value)),
        )

    def get_meta(self, key: str, default: str | None = None) -> str | None:
        """Return the text saved under key, or default."""
        row = self._db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default
