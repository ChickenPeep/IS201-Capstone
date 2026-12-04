"""Compare what the engine did with a sample day's answer key (design §6.3, §11): the honest test score."""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from freight_desk.models import BOOKED, DROPPED, NEEDS_YOU, Order
from freight_desk.pricing import SCHOOL_CLOSED
from freight_desk.store import Store

CLEAN = "clean"
DECLINED = "CARRIER_DECLINED"  # a clean order the top carriers decline and a designated carrier accepts
# Plants with no automatic fix: the expected value is read from the booked order itself.
CHECKED_ON_THE_ORDER = {CLEAN, SCHOOL_CLOSED, DECLINED}


@dataclass
class AnswerScore:
    """How a run did against its answer key: planted failures handled, clean orders changed, and every mismatch."""

    planted_total: int
    planted_ok: int
    clean_total: int
    clean_changed: int
    mismatches: list[str] = field(default_factory=list)


def canon(value: object) -> str:
    """Write a value the way the answer key does: dates as ISO, whole floats without '.0', other floats to 0.1."""
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else f"{value:.1f}"
    return "" if value is None else str(value)


def describe(order: Order | None, fixes: list[dict]) -> str:
    """Describe what the engine did with an order, for a mismatch line."""
    if order is None:
        return "no such order in the store"
    made = ", ".join(f"{f['code']} {f['field']}→{canon(f['after'])}" for f in fixes) or "none"
    return f"status {order.status}, reason {order.reason_code}, carrier {order.carrier_id}, fixes: {made}"


def compare_one(store: Store, key: dict[str, str]) -> str | None:
    """Compare one answer-key row with what the engine did; return a mismatch line, or None when it matches."""
    order = store.get_order(key["order_id"])
    fixes = store.fixes(key["order_id"], include_undone=False) if order is not None else []
    planted, outcome = key["planted"], key["expected_outcome"]
    ok = order is not None
    if ok and outcome == "booked" and planted in CHECKED_ON_THE_ORDER:
        ok = order.status == BOOKED and not fixes
        if ok and key["expected_field"]:
            ok = canon(getattr(order, key["expected_field"])) == key["expected_value"]
    elif ok and outcome == "booked":
        ok = (order.status == BOOKED and [f["code"] for f in fixes] == [planted]
              and fixes[0]["field"] == key["expected_field"] and canon(fixes[0]["after"]) == key["expected_value"])
    elif ok and outcome == "needs_you":
        ok = order.status == NEEDS_YOU and order.reason_code == key["expected_reason"]
    elif ok and outcome == "dropped":
        ok = order.status == DROPPED
    elif ok:
        ok = False  # an outcome this check doesn't know
    if ok:
        return None
    wanted = f"{outcome} {key['expected_field']}={key['expected_value']} {key['expected_reason']}".strip()
    return f"{key['order_id']}: planted {planted}, expected {wanted}; got {describe(order, fixes)}"


def read_answer_key(key_path: Path) -> list[dict[str, str]]:
    """Read an answer key's rows (each has an order_id, the store key, since duplicate copies share a PO)."""
    with open(key_path, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def check_answers(store: Store, key_path: Path) -> AnswerScore:
    """Score the store against the answer key: every row compared, plus any order the key doesn't list."""
    keys = read_answer_key(key_path)
    score = AnswerScore(planted_total=0, planted_ok=0, clean_total=0, clean_changed=0)
    for key in keys:
        mismatch = compare_one(store, key)
        if key["planted"] == CLEAN:
            score.clean_total += 1
            score.clean_changed += mismatch is not None
        else:
            score.planted_total += 1
            score.planted_ok += mismatch is None
        if mismatch:
            score.mismatches.append(mismatch)
    keyed = {key["order_id"] for key in keys}
    for order in store.orders():
        if order.order_id not in keyed:
            score.mismatches.append(f"{order.order_id}: in the store but not in the answer key")
    return score


def score_line(score: AnswerScore) -> str:
    """Return the one-line score, e.g. 'Answer key: 66 of 66 planted failures handled as expected · 0 clean ...'."""
    failures = "failure" if score.planted_total == 1 else "failures"
    clean = "clean order" if score.clean_changed == 1 else "clean orders"
    return (f"Answer key: {score.planted_ok} of {score.planted_total} planted {failures} handled as expected"
            f" · {score.clean_changed} {clean} wrongly changed")
