"""Load the reference tables (ZIPs, customers, addresses, products, carriers, rates, history)."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from freight_desk.dates import parse_date
from freight_desk.models import Carrier, Customer, Product, ShipTo, ZipInfo


def _normalize_street(street: str) -> str:
    """Uppercase a street, collapse runs of whitespace and trim the ends (stand-in until cleanup.normalize_street)."""
    return " ".join(str(street).upper().split())


def _yes(raw: str) -> bool:
    """Read a Y/N flag as a bool."""
    return raw.strip().upper() == "Y"


def _read(folder: Path, name: str) -> list[dict[str, str]]:
    """Read one CSV as text only, so ZIPs and ids keep their leading zeros and blanks stay empty strings."""
    frame = pd.read_csv(folder / name, dtype=str, keep_default_na=False)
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
        """Return the known address matching this street (normalized) and ZIP exactly, or None."""
        wanted = _normalize_street(street)
        for address in self.ship_to.get(customer_id, []):
            if _normalize_street(address.street) == wanted and address.zip == zip:
                return address
        return None

    def most_used_address(self, customer_id: str) -> ShipTo | None:
        """Return the known address with the most past shipments (ties go to the first listed), or None."""
        counts = self.address_counts.get(customer_id, Counter())
        best: ShipTo | None = None
        best_count = -1
        for address in self.ship_to.get(customer_id, []):
            count = counts[(_normalize_street(address.street), address.zip)]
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
            first_day_of_school=parse_date(row["first_day_of_school"]),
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
                insurance_expires=parse_date(row["insurance_expires"]),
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
        key = (_normalize_street(row["street"]), row["zip"])
        ref.address_counts.setdefault(row["customer_id"], Counter())[key] += 1
        lanes[(row["carrier_id"], row["state"])] += 1
    ref.lane_counts = dict(lanes)

    return ref
