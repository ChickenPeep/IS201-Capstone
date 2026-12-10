"""The end-of-day report (design §9): a summary that leads with impact, three CSVs and the outcomes chart."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # before seaborn, which imports pyplot; the GUI embeds the Figure on its own canvas

import pandas as pd  # noqa: E402
import seaborn as sns  # noqa: E402
from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

from freight_desk.engine import (  # noqa: E402
    CHECK_FAILED, DECLINED, FIX_UNDONE, OFFERED, PRICED, UNBOOKED, UNPRICEABLE, reason_text,
)
from freight_desk.gui.theme import CHART_COLORS  # noqa: E402 - pure color helper; theme loads tkinter lazily
from freight_desk.models import BOOKED, CANCELLED, DROPPED, HELD, NEEDS_YOU, Order  # noqa: E402
from freight_desk.rules.address import ADDRESS_FIELDS  # noqa: E402
from freight_desk.settings import Settings, load_settings  # noqa: E402
from freight_desk.store import Store  # noqa: E402

SETTINGS_FILE = Path(__file__).resolve().parent.parent / "data" / "reference" / "settings.json"

SUMMARY_FILE = "summary.txt"
BOOKINGS_FILE = "bookings.csv"
NEEDS_YOU_FILE = "needs_you.csv"
FIXES_FILE = "fixes.csv"
CHART_FILE = "outcomes_by_failure.png"

CHART_TITLE = "What went wrong today, and who handled it"
FIXED = "Fixed automatically"
SET_ASIDE = "Set aside for coordinator"
CHART_DPI = 150
TEXT_COLOR = "#1F2328"
MUTED_COLOR = "#6B6F76"
# The saved chart is light whatever the window's preset, so it prints and pastes into documents cleanly.
PAPER = "#FFFFFF"
BASELINE_COLOR = "#C9C9C9"
BAR_WIDTH = 0.42       # of a row: thin bars with air between them
MARGIN = 0.03          # the left and right margins, as a fraction of the figure's width
BARS_END = 0.94        # where the longest bar ends, leaving room for its number

# A carrier said no and the order was rebooked with the next one (not a "Needs you" reason, so not in REASON_TEXT).
CARRIER_DECLINED = "CARRIER_DECLINED"

# Short chart labels, one per failure; the CSVs and the queue use the full reason_text line.
SHORT_LABELS = {
    "CUSTOMER_UNKNOWN": "Unknown customer",
    "ADDR_MISSING_FIELD": "Address incomplete",
    "ADDR_CITY_MISSPELLED": "City misspelled",
    "ADDR_ZIP_WRONG": "Wrong ZIP code",
    "ADDR_STREET_MISSPELLED": "Street misspelled",
    "ADDR_NEW_DESTINATION": "New destination",
    "SKU_UNKNOWN": "Unknown product",
    "WEIGHT_MISSING": "Weight missing",
    "PALLETS_MISSING": "Pallet count missing",
    "WEIGHT_DECIMAL": "Misplaced decimal in weight",
    "WEIGHT_UNITS": "Weight in kilograms",
    "WEIGHT_PALLET_MISMATCH": "Weight and pallets disagree",
    "TOO_BIG_FOR_LTL": "Too big for a shared truck",
    "SHIP_DATE_MISSING": "Ship date missing",
    "SHIP_DATE_PAST": "Ship date in the past",
    "DUE_DATE_MISSING": "Due date missing",
    "DATES_BACKWARDS": "Due before ship date",
    "DUPLICATE_PO": "Duplicate PO",
    "NO_CARRIER": "No carrier can take it",
    "NO_CARRIER_UNDER_CAP": "No carrier under price cap",
    "SCHOOL_CLOSED": "School closed",
    "DEADLINE_UNREACHABLE": "Can't make the due date",
    "COULD_NOT_SETTLE": "Fixes wouldn't settle",
    FIX_UNDONE: "Automatic fix undone",
    CHECK_FAILED: "Check couldn't finish",
    UNPRICEABLE: "Can't be priced",
    CARRIER_DECLINED: "Carrier declined → rebooked",
}

BOOKINGS_COLUMNS = [
    "order_id", "po_number", "school", "carrier_id", "ship_date", "delivery_date", "price", "benchmark",
    "over_benchmark", "entered_price", "price_error_caught", "touched_by_coordinator", "booked_at",
]
NEEDS_YOU_COLUMNS = ["order_id", "po_number", "school", "due_date", "size", "reason", "evidence"]
FIXES_COLUMNS = ["order_id", "po_number", "at", "problem", "code", "field", "before", "after", "evidence", "undone"]


@dataclass
class ReportSummary:
    """The day's outcomes, as numbers the summary line and the GUI both read.

    price_error_caught: over bookings whose weight was fixed, the gap between the quote at the weight as
    entered and the quote on the corrected order. A quote error caught before booking, not cash saved.
    cost_of_declines: over bookings whose order had at least one carrier decline, the booked price minus the
    price of the first carrier it was offered to, each clamped at 0. Zero when nothing was declined (Rulings 23, 24).
    """

    operating_date: date | None
    total_orders: int
    booked: int
    needs_you: int
    held: int
    cancelled: int
    dropped: int
    touchless: int
    touchless_pct: float
    fixes_by_code: dict[str, int]
    fixes_undone: int
    price_error_caught: float
    cost_of_declines: float


def short_label(code: str) -> str:
    """Return the short plain-English chart label for a failure code, never the code itself."""
    return SHORT_LABELS.get(code) or reason_text(code).split(":")[0]


def _operating_date(store: Store) -> date | None:
    """Return the day the store holds (its "day" meta, else the latest booking, fix or decision date)."""
    saved = store.get_meta("day")
    if saved:
        try:
            return date.fromisoformat(saved)
        except ValueError:
            pass
    stamps = [b["booked_at"] for b in store.bookings()] + [f["at"] for f in store.fixes()]
    stamps += [d["at"] for d in store.decisions()]
    return max(stamps).date() if stamps else None


def summarize(store: Store) -> ReportSummary:
    """Count the day's outcomes from the store: statuses, touchless share, fixes and the two money lines."""
    orders = pd.DataFrame([{"order_id": o.order_id, "status": o.status} for o in store.orders()],
                          columns=["order_id", "status"])
    statuses = orders["status"].value_counts()
    touched = {d["order_id"] for d in store.decisions()}
    booked_ids = orders.loc[orders["status"] == BOOKED, "order_id"]
    touchless = int((~booked_ids.isin(touched)).sum())
    dropped = int(statuses.get(DROPPED, 0))
    counted = len(orders) - dropped

    fixes = pd.DataFrame(store.fixes(), columns=["code", "undone"])
    kept = fixes.loc[~fixes["undone"].astype(bool), "code"]
    booking_rows = store.bookings()
    bookings = pd.DataFrame(booking_rows, columns=["price", "benchmark", "entered_price"])
    timelines = store.events_by_order()  # one query for the whole day, not one per booking
    with_entered = bookings.dropna(subset=["entered_price"])

    return ReportSummary(
        operating_date=_operating_date(store),
        total_orders=len(orders),
        booked=int(statuses.get(BOOKED, 0)),
        needs_you=int(statuses.get(NEEDS_YOU, 0)),
        held=int(statuses.get(HELD, 0)),
        cancelled=int(statuses.get(CANCELLED, 0)),
        dropped=dropped,
        touchless=touchless,
        touchless_pct=touchless / counted * 100 if counted else 0.0,
        fixes_by_code={str(code): int(n) for code, n in kept.value_counts().items()},
        fixes_undone=int(fixes["undone"].astype(bool).sum()),
        price_error_caught=float((with_entered["entered_price"] - with_entered["price"]).abs().sum()),
        cost_of_declines=float(sum(decline_cost(store, booking, timelines.get(booking["order_id"], []))
                                   for booking in booking_rows)),
    )


def decline_cost(store: Store, booking: dict, events: list[dict] | None = None) -> float:
    """Return what declines added to one booking: its price minus the first offered carrier's, never below 0.

    Only the timeline since the booking's last cancellation counts, so an earlier, cancelled round never adds
    to the booking that stands. The first offer's price is on its OFFERED event; a store written before offers
    carried prices falls back to the PRICED benchmark (the cheapest eligible carrier). A decline that ends on a
    cheaper carrier costs 0, not a negative amount: a cost is never negative (Ruling 24).
    """
    if events is None:  # the order's timeline, unless the caller already read every timeline at once
        events = store.events(booking["order_id"])
    since = max((i for i, e in enumerate(events) if e["kind"] == UNBOOKED), default=-1) + 1
    current = events[since:]
    if not any(e["kind"] == DECLINED for e in current):
        return 0.0
    first_offer = next((e for e in current if e["kind"] == OFFERED), None)
    first_price = (first_offer["data"] or {}).get("price") if first_offer else None
    if first_price is None:
        priced = next((e for e in current if e["kind"] == PRICED and (e["data"] or {}).get("benchmark") is not None),
                      None)
        first_price = priced["data"]["benchmark"] if priced else booking["benchmark"]
    return 0.0 if first_price is None else max(0.0, float(booking["price"] - first_price))


def touchless_share(touchless: int, counted: int) -> str:
    """Write the touchless share as a whole percent, floored so it never shows 100% unless every order was.

    The floor is taken in whole numbers: 29 / 50 * 100 is 57.99999... as a float and would floor to 57%.
    """
    if counted <= 0:
        return "0%"
    return "100%" if touchless >= counted else f"{touchless * 100 // counted}%"


def _count(n: int, one: str, many: str) -> str:
    """Write a count with the right noun, e.g. 1 → '1 order', 3 → '3 orders'."""
    return f"{n:,} {one if n == 1 else many}"


def _dollars(amount: float) -> str:
    """Write a whole-dollar amount with thousands separators, e.g. 4320.4 → '$4,320'."""
    rounded = round(amount)
    return f"-${-rounded:,}" if rounded < 0 else f"${rounded:,}"


def summary_text(summary: ReportSummary) -> str:
    """Return the one-line day summary, leading with impact (orders, untouched share, what needs you, money)."""
    counted = summary.total_orders - summary.dropped
    parts = [
        _count(counted, "order", "orders"),
        f"{summary.touchless:,} shipped with no human touch ({touchless_share(summary.touchless, counted)})",
        f"{summary.needs_you:,} {'needs' if summary.needs_you == 1 else 'need'} you",
        f"{_dollars(summary.price_error_caught)} of price error caught",
        f"{_dollars(summary.cost_of_declines)} cost of declines",
        _count(summary.fixes_undone, "automatic fix undone", "automatic fixes undone"),
    ]
    if summary.held:
        parts.append(f"{summary.held:,} on hold")
    if summary.cancelled:
        parts.append(f"{summary.cancelled:,} cancelled")
    if summary.dropped:
        parts.append(_count(summary.dropped, "duplicate copy dropped", "duplicate copies dropped"))
    return " · ".join(parts)


def _plain(value: object) -> str:
    """Write a stored value for a CSV reader: blank, a date, a trimmed number or a one-line address."""
    if value is None:
        return ""
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else f"{value:.2f}".rstrip("0")
    if isinstance(value, dict) and all(name in value for name in ADDRESS_FIELDS):
        return f"{value['street']}, {value['city']}, {value['state']} {value['zip']}"
    return str(value)


def _size(order: Order) -> str:
    """Describe an order's size in one line, e.g. '4 pallets · 2,800 lb · $3,900' (blank parts left out)."""
    parts = []
    if order.pallets is not None:
        parts.append(_count(order.pallets, "pallet", "pallets"))
    if order.weight_lb is not None:
        parts.append(f"{order.weight_lb:,.0f} lb")
    if order.order_value_usd is not None:
        parts.append(_dollars(order.order_value_usd))
    return " · ".join(parts)


def _money_cell(amount: float | None) -> float | None:
    """Round a dollar amount to cents for a CSV cell, keeping blanks blank."""
    return None if amount is None or pd.isna(amount) else round(float(amount), 2)


def bookings_frame(store: Store) -> pd.DataFrame:
    """Return one row per booking: carrier, dates, price against the benchmark and whether a person touched it."""
    touched = {d["order_id"] for d in store.decisions()}
    rows = []
    for booking in store.bookings():
        order = store.get_order(booking["order_id"])
        price, benchmark, entered = booking["price"], booking["benchmark"], booking["entered_price"]
        rows.append({
            "order_id": booking["order_id"],
            "po_number": booking["po_number"],
            "school": order.school_name if order else "",
            "carrier_id": booking["carrier_id"],
            "ship_date": booking["ship_date"].isoformat(),
            "delivery_date": order.delivery_date.isoformat() if order and order.delivery_date else "",
            "price": _money_cell(price),
            "benchmark": _money_cell(benchmark),
            "over_benchmark": _money_cell(price - benchmark) if benchmark is not None else None,
            "entered_price": _money_cell(entered),
            "price_error_caught": _money_cell(abs(entered - price)) if entered is not None else None,
            "touched_by_coordinator": "yes" if booking["order_id"] in touched else "no",
            "booked_at": booking["booked_at"].isoformat(timespec="minutes"),
        })
    return pd.DataFrame(rows, columns=BOOKINGS_COLUMNS)


def needs_you_frame(store: Store) -> pd.DataFrame:
    """Return one row per order waiting on the coordinator, soonest due first, with its reason and evidence."""
    rows = [
        {
            "order_id": o.order_id,
            "po_number": o.po_number,
            "school": o.school_name,
            "due_date": o.due_date.isoformat() if o.due_date else "",
            "size": _size(o),
            "reason": o.reason_text or reason_text(o.reason_code),
            "evidence": " | ".join(o.evidence),
        }
        for o in store.orders(NEEDS_YOU)
    ]
    return pd.DataFrame(rows, columns=NEEDS_YOU_COLUMNS)


def fixes_frame(store: Store) -> pd.DataFrame:
    """Return every automatic fix with before, after, evidence and whether the coordinator undid it."""
    rows = [
        {
            "order_id": f["order_id"],
            "po_number": f["po_number"],
            "at": f["at"].isoformat(timespec="minutes"),
            "problem": short_label(f["code"]),
            "code": f["code"],
            "field": f["field"],
            "before": _plain(f["before"]),
            "after": _plain(f["after"]),
            "evidence": " | ".join(f["evidence"]),
            "undone": "yes" if f["undone"] else "no",
        }
        for f in store.fixes()
    ]
    return pd.DataFrame(rows, columns=FIXES_COLUMNS)


def failure_counts(store: Store) -> list[dict]:
    """Count each failure the day met as fixed automatically or set aside, as rows {problem, handled, count}.

    Fixed: kept automatic fixes (a dropped identical copy is one), plus school closures and carrier declines
    booked around with no coordinator decision. Set aside: every order sent to "Needs you", once per reason (resolved or not).
    """
    touched = {d["order_id"] for d in store.decisions()}
    fixed: dict[str, int] = {}
    set_aside: dict[str, int] = {}
    for fix in store.fixes(include_undone=False):
        fixed[fix["code"]] = fixed.get(fix["code"], 0) + 1
    timelines = store.events_by_order()  # one query for the whole day, not one per order
    for order in store.orders():
        events = timelines.get(order.order_id, [])
        if order.status == BOOKED and order.order_id not in touched:
            if order.requested_ship_date is not None:
                fixed["SCHOOL_CLOSED"] = fixed.get("SCHOOL_CLOSED", 0) + 1
            if any(e["kind"] == DECLINED for e in events):
                fixed[CARRIER_DECLINED] = fixed.get(CARRIER_DECLINED, 0) + 1
        reasons = {e["data"].get("reason_code") for e in events if e["kind"] == NEEDS_YOU and e["data"]}
        for code in filter(None, reasons):
            set_aside[code] = set_aside.get(code, 0) + 1

    codes = sorted(set(fixed) | set(set_aside),
                   key=lambda c: (-(fixed.get(c, 0) + set_aside.get(c, 0)), short_label(c)))
    rows = []
    for code in codes:
        rows.append({"problem": short_label(code), "handled": FIXED, "count": fixed.get(code, 0)})
        rows.append({"problem": short_label(code), "handled": SET_ASIDE, "count": set_aside.get(code, 0)})
    return rows


def outcome_rows(store: Store) -> list[tuple[str, int, int]]:
    """Return the chart's rows as (problem, fixed, set aside), largest total first (failure_counts' order)."""
    rows: dict[str, list[int]] = {}
    for row in failure_counts(store):
        rows.setdefault(row["problem"], [0, 0])[row["handled"] == SET_ASIDE] += row["count"]
    return [(problem, fixed, set_aside) for problem, (fixed, set_aside) in rows.items()]


def chart_message(store: Store) -> str:
    """Return what the chart says when it has no rows to draw."""
    return "Nothing went wrong today. Every order went through without a problem." if store.orders() \
        else "No orders yet today."


def _settings(settings: Settings | None) -> Settings:
    """Return the given settings, or the ones in data/reference/settings.json."""
    return settings if settings is not None else load_settings(SETTINGS_FILE)


def build_chart_figure(store: Store, settings: Settings | None = None) -> Figure:
    """Draw the outcomes chart (failure type x who handled it) as the Figure Save report writes.

    The same picture the window draws (gui/chart.py), always on white so it prints and pastes cleanly: one thin
    bar per failure type, the fixed part from the baseline and the set-aside part after a small gap, with the
    total at the bar's end. No axis or gridlines: every bar carries its own number.
    """
    fixed_color, set_aside_color = CHART_COLORS(_settings(settings).theme, paper=True)
    rows = outcome_rows(store)
    figure = Figure(figsize=(9.5, max(2.6, 1.15 + 0.34 * len(rows))), dpi=CHART_DPI, facecolor=PAPER)
    FigureCanvasAgg(figure)  # a canvas, so text can be measured before saving
    ax = figure.add_subplot(facecolor=PAPER)
    figure.suptitle(CHART_TITLE, x=MARGIN, y=1 - 0.2 / figure.get_figheight(), ha="left", va="top",
                    fontsize=14, fontweight="bold", color=TEXT_COLOR)
    if not rows:
        ax.set_axis_off()
        ax.text(0.5, 0.5, chart_message(store).replace(". ", ".\n"), ha="center", va="center", fontsize=12,
                color=MUTED_COLOR, transform=ax.transAxes)
        figure.subplots_adjust(top=0.8, bottom=0.05, left=0.05, right=0.95)
        return figure

    bars = pd.DataFrame(rows, columns=["problem", FIXED, SET_ASIDE])
    bars["total"] = bars[FIXED] + bars[SET_ASIDE]
    problems = bars["problem"].tolist()
    common = dict(data=bars, y="problem", order=problems, orient="h", ax=ax, width=BAR_WIDTH, errorbar=None,
                  saturation=1, linewidth=0)  # exact theme colors; no rim around the bars
    with sns.axes_style("white"):
        sns.barplot(x="total", color=set_aside_color, **common)  # the whole bar in the set-aside color,
        sns.barplot(x=FIXED, color=fixed_color, **common)        # then the fixed part over it from zero
    for row, (_problem, fixed, set_aside) in enumerate(rows):
        if fixed and set_aside:  # the paper's own color between the two parts, instead of an outline
            ax.plot([fixed, fixed], [row - BAR_WIDTH / 2, row + BAR_WIDTH / 2], color=PAPER, linewidth=2,
                    solid_capstyle="butt")

    ax.set_xlabel("")
    ax.set_ylabel("")
    ax.set_xticks([])
    ax.set_xlim(0, max(1, int(bars["total"].max())))
    ax.set_ylim(len(rows) - 0.5, -0.5)  # the baseline ends with the first and last rows
    ax.tick_params(axis="y", length=0, labelsize=10, labelcolor=TEXT_COLOR)
    for side in ("top", "right", "bottom"):
        ax.spines[side].set_visible(False)
    ax.spines["left"].set_color(BASELINE_COLOR)
    ax.spines["left"].set_linewidth(0.8)

    ax.bar_label(ax.containers[0], labels=[f"{total:,}" for total in bars["total"]], padding=5, fontsize=10,
                 color=TEXT_COLOR)  # one number at each bar's end: its total

    # Names start at the left margin and the bars after the longest name; the legend sits level with the title.
    width_in, height_in = figure.get_size_inches()
    renderer = figure.canvas.get_renderer()
    names_in = max(t.get_window_extent(renderer).width for t in ax.get_yticklabels()) / figure.dpi + 0.16
    figure.subplots_adjust(left=MARGIN + names_in / width_in, right=BARS_END, top=1 - 0.75 / height_in,
                           bottom=0.2 / height_in)
    for tick in ax.get_yticklabels():
        tick.set_horizontalalignment("left")
    ax.tick_params(axis="y", pad=names_in * 72)
    handles = [Patch(color=fixed_color, label=FIXED), Patch(color=set_aside_color, label=SET_ASIDE)]
    figure.legend(handles=handles, loc="upper right", bbox_to_anchor=(1 - MARGIN, 1 - 0.2 / height_in), ncol=2,
                  frameon=False, fontsize=9, handlelength=0.9, handleheight=0.9, handletextpad=0.5,
                  columnspacing=1.6, borderaxespad=0, borderpad=0.25, labelcolor=MUTED_COLOR)
    return figure


def _write_csv(frame: pd.DataFrame, path: Path) -> None:
    """Write a DataFrame as a UTF-8 CSV with no index column."""
    with open(path, "w", encoding="utf-8", newline="") as handle:
        frame.to_csv(handle, index=False, lineterminator="\n")


def build_report(store: Store, out_dir: Path, settings: Settings | None = None) -> ReportSummary:
    """Write summary.txt, bookings.csv, needs_you.csv, fixes.csv and outcomes_by_failure.png to out_dir."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    settings = _settings(settings)
    summary = summarize(store)

    lines = [summary_text(summary)]
    if summary.operating_date is not None:
        lines.append(f"Operating date: {summary.operating_date.isoformat()}")
    with open(out_dir / SUMMARY_FILE, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")

    _write_csv(bookings_frame(store), out_dir / BOOKINGS_FILE)
    _write_csv(needs_you_frame(store), out_dir / NEEDS_YOU_FILE)
    _write_csv(fixes_frame(store), out_dir / FIXES_FILE)
    build_chart_figure(store, settings).savefig(out_dir / CHART_FILE, dpi=CHART_DPI, facecolor=PAPER)
    return summary
