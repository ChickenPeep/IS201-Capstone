"""Shared test builders: a clean order and a check context over the fixture reference data."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from freight_desk.models import Order
from freight_desk.reference import Reference, load_reference
from freight_desk.rules import Context
from freight_desk.settings import Settings

REFERENCE_FIXTURES = Path("tests/fixtures/reference")

_reference: Reference | None = None


def fixture_reference() -> Reference:
    """Load the fixture reference tables once and reuse them."""
    global _reference
    if _reference is None:
        _reference = load_reference(REFERENCE_FIXTURES)
    return _reference


def make_order(**overrides) -> Order:
    """Return a clean, already-normalized C001 order; keyword arguments replace any field (nothing is run on it)."""
    values = dict(
        po_number="10001",
        customer_id="C001",
        school_name="Oak Ridge Elementary",
        street="1200 OAK ST",
        city="OSHKOSH",
        state="WI",
        zip="54901",
        sku="PAP-100",
        pallets=3,
        weight_lb=1800.0,
        order_value_usd=2400.0,
        ship_date=date(2026, 7, 29),
        due_date=date(2026, 8, 20),
        arrival_time="08:00",
    )
    values.update(overrides)
    return Order(**values)


def make_ctx(today: date = date(2026, 7, 28)) -> Context:
    """Return a check context over the fixture reference data, default settings and no earlier orders."""
    return Context(
        ref=fixture_reference(),
        settings=Settings(),
        today=today,
        existing=lambda po: None,
    )


def c002_order(**overrides):
    """Return a clean C002 order: a school with no dock, so it needs a liftgate."""
    values = dict(
        customer_id="C002",
        school_name="Lincoln Middle School",
        street="880 COMMERCE DR",
        city="APPLETON",
        state="WI",
        zip="54914",
        sku="ART-220",
        pallets=2,
        weight_lb=900.0,
        ship_date=date(2026, 7, 29),
        due_date=date(2026, 8, 20),
    )
    values.update(overrides)
    return make_order(**values)


def c003_order(**overrides):
    """Return a clean C003 order to Madison, about 107 road miles from the warehouse."""
    values = dict(
        customer_id="C003",
        school_name="Madison East High School",
        street="2222 E WASHINGTON AVE",
        city="MADISON",
        state="WI",
        zip="53703",
        sku="SCI-400",
        pallets=4,
        weight_lb=2000.0,
        ship_date=date(2026, 7, 29),
        due_date=date(2026, 7, 30),
    )
    values.update(overrides)
    return make_order(**values)
