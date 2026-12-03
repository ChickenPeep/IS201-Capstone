"""Load the reference tables (ZIPs, customers, addresses, products, carriers, rates, history)."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import pandas as pd

from freight_desk.cleanup import normalize_zip, street_base
from freight_desk.dates import parse_date
from freight_desk.models import Carrier, Customer, Product, ShipTo, ZipInfo

# The columns each reference file must have.
EXPECTED_COLUMNS = {
    "zip_codes.csv": ["zip", "city", "state", "lat", "lon"],
    "customers.csv": ["customer_id", "school_name", "district", "first_day_of_school"],
    "ship_to.csv": [
        "customer_id", "street", "city", "state", "zip",
        "has_dock", "receiving_hours", "closed_from", "closed_to",
    ],
    "products.csv": ["sku", "description", "freight_class", "lb_per_pallet"],
    "carriers.csv": [
        "carrier_id", "name", "states_served", "rate_multiplier", "min_charge", "fuel_pct",
        "liftgate_available", "liftgate_fee", "limited_access_fee", "max_weight_lb",
        "daily_capacity", "on_time_pct", "insurance_expires", "blocked",
    ],
    "rate_table.csv": ["freight_class", "miles_min", "miles_max", "rate_per_cwt"],
    "order_history.csv": ["customer_id", "street", "state", "zip", "carrier_id"],
}


def _yes(raw: str) -> bool:
    """Read a Y/N flag as a bool."""
    return raw.strip().upper() == "Y"


def _required_date(row: dict[str, str], name: str, column: str) -> date:
    """Parse a date the file must have, or raise ValueError naming the file, column and bad value."""
    value = parse_date(row[column])
    if value is None:
        raise ValueError(f"{name}: column {column} has an unreadable date: {row[column]!r}")
    return value


def _read(folder: Path, name: str) -> list[dict[str, str]]:
    """Read one CSV as text only (ZIPs keep leading zeros, blanks stay ''), raising ValueError if a column is missing."""
    frame = pd.read_csv(folder / name, dtype=str, keep_default_na=False)
    missing = [column for column in EXPECTED_COLUMNS[name] if column not in frame.columns]
    if missing:
        raise ValueError(f"{name}: missing column(s): {', '.join(missing)}")
    return frame.to_dict("records")


@dataclass
class Reference:
    zips: dict[str, ZipInfo] = field(default_factory=dict)
    customers: dict[str, Customer] = field(default_factory=dict)
    ship_to: dict[str, list[ShipTo]] = field(default_factory=dict)
    products: dict[str, Product] = field(default_factory=dict)
    carriers: list[Carrier] = field(default_factory=list)
    rates: list[tuple[int, float, float, float]] = field(default_factory=list)
    address_counts: dict[str, Counter] = field(default_factory=dict)
    lane_counts: dict[tuple[str, str], int] = field(default_factory=dict)

    def known_addresses(self, customer_id: str) -> list[ShipTo]:
        """Return the customer's known delivery addresses, or an empty list for an unknown customer."""
        return list(self.ship_to.get(customer_id, []))

    def find_ship_to(self, customer_id: str, street: str, zip: str) -> ShipTo | None:
        """Return the known address whose cleaned street (ignoring a trailing unit like "STE 4") and ZIP match these, or None."""
        wanted = (street_base(street), normalize_zip(zip))
        for address in self.ship_to.get(customer_id, []):
            if (street_base(address.street), normalize_zip(address.zip)) == wanted:
                return address
        return None

    def most_used_address(self, customer_id: str) -> ShipTo | None:
        """Return the known address with the most past shipments (ties go to the first listed), or None."""
        counts = self.address_counts.get(customer_id, Counter())
        best: ShipTo | None = None
        best_count = -1
        for address in self.ship_to.get(customer_id, []):
            count = counts[(street_base(address.street), normalize_zip(address.zip))]
            if count > best_count:
                best, best_count = address, count
        return best


def load_reference(folder: Path) -> Reference:
    """Read every reference CSV in the folder into one Reference object."""
    folder = Path(folder)
    ref = Reference()

    for row in _read(folder, "zip_codes.csv"):
        ref.zips[row["zip"]] = ZipInfo(
            zip=row["zip"],
            city=row["city"],
            state=row["state"],
            lat=float(row["lat"]),
            lon=float(row["lon"]),
        )

    for row in _read(folder, "customers.csv"):
        ref.customers[row["customer_id"]] = Customer(
            customer_id=row["customer_id"],
            school_name=row["school_name"],
            district=row["district"],
            first_day_of_school=_required_date(row, "customers.csv", "first_day_of_school"),
        )

    for row in _read(folder, "ship_to.csv"):
        address = ShipTo(
            customer_id=row["customer_id"],
            street=row["street"],
            city=row["city"],
            state=row["state"],
            zip=row["zip"],
            has_dock=_yes(row["has_dock"]),
            receiving_hours=row["receiving_hours"],
            closed_from=parse_date(row["closed_from"]),
            closed_to=parse_date(row["closed_to"]),
        )
        ref.ship_to.setdefault(address.customer_id, []).append(address)

    for row in _read(folder, "products.csv"):
        ref.products[row["sku"]] = Product(
            sku=row["sku"],
            description=row["description"],
            freight_class=int(row["freight_class"]),
            lb_per_pallet=float(row["lb_per_pallet"]),
        )

    carriers = []
    for row in _read(folder, "carriers.csv"):
        states = frozenset(s.strip() for s in row["states_served"].split(";") if s.strip())
        carriers.append(
            Carrier(
                carrier_id=row["carrier_id"],
                name=row["name"],
                states_served=states,
                rate_multiplier=float(row["rate_multiplier"]),
                min_charge=float(row["min_charge"]),
                fuel_pct=float(row["fuel_pct"]),
                liftgate_available=_yes(row["liftgate_available"]),
                liftgate_fee=float(row["liftgate_fee"]),
                limited_access_fee=float(row["limited_access_fee"]),
                max_weight_lb=float(row["max_weight_lb"]),
                daily_capacity=int(row["daily_capacity"]),
                on_time_pct=float(row["on_time_pct"]),
                insurance_expires=_required_date(row, "carriers.csv", "insurance_expires"),
                blocked=_yes(row["blocked"]),
            )
        )
    ref.carriers = sorted(carriers, key=lambda c: c.carrier_id)

    for row in _read(folder, "rate_table.csv"):
        ref.rates.append(
            (
                int(row["freight_class"]),
                float(row["miles_min"]),
                float(row["miles_max"]),
                float(row["rate_per_cwt"]),
            )
        )

    lanes: Counter = Counter()
    for row in _read(folder, "order_history.csv"):
        key = (street_base(row["street"]), normalize_zip(row["zip"]))
        ref.address_counts.setdefault(row["customer_id"], Counter())[key] += 1
        lanes[(row["carrier_id"], row["state"])] += 1
    ref.lane_counts = dict(lanes)

    return ref
