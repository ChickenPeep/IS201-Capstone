"""The plain data records the whole tool passes around."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date

# Order statuses. Each one is a string equal to its own name.
NEW = "NEW"
READY = "READY"
BOOKED = "BOOKED"
NEEDS_YOU = "NEEDS_YOU"
HELD = "HELD"
CANCELLED = "CANCELLED"
DROPPED = "DROPPED"


@dataclass
class ZipInfo:
    zip: str
    city: str
    state: str
    lat: float
    lon: float


@dataclass
class Customer:
    customer_id: str
    school_name: str
    district: str
    first_day_of_school: date


@dataclass
class ShipTo:
    customer_id: str
    street: str
    city: str
    state: str
    zip: str
    has_dock: bool
    receiving_hours: str
    closed_from: date | None
    closed_to: date | None


@dataclass
class Product:
    sku: str
    description: str
    freight_class: int
    lb_per_pallet: float


@dataclass
class Carrier:
    carrier_id: str
    name: str
    states_served: frozenset[str]
    rate_multiplier: float
    min_charge: float
    fuel_pct: float
    liftgate_available: bool
    liftgate_fee: float
    limited_access_fee: float
    max_weight_lb: float
    daily_capacity: int
    on_time_pct: float
    insurance_expires: date
    blocked: bool


@dataclass(frozen=True)
class Failure:
    code: str
    field: str | None
    message: str


@dataclass
class Fix:
    code: str
    field: str
    before: object
    after: object
    evidence: list[str]

    def __post_init__(self) -> None:
        """Refuse a fix that is not backed by at least two pieces of evidence."""
        if len(self.evidence) < 2:
            raise ValueError(f"Fix {self.code} needs at least two pieces of evidence")


@dataclass
class Quote:
    carrier_id: str
    price: float
    breakdown: dict[str, float]
    transit_days: int
    ship_date: date
    delivery_date: date
    workable: bool = True
    problem: str | None = None


# Order fields that hold dates or sets, so to_dict/from_dict know what to convert.
ORDER_DATE_FIELDS = ("ship_date", "due_date", "delivery_date", "requested_ship_date")
ORDER_SET_FIELDS = ("confirmed", "blocked_fixes")


@dataclass
class Order:
    po_number: str
    customer_id: str
    school_name: str
    street: str
    city: str
    state: str
    zip: str
    sku: str
    pallets: int | None
    weight_lb: float | None
    order_value_usd: float | None
    ship_date: date | None
    due_date: date | None
    arrival_time: str  # HH:MM
    entered: dict[str, str] = field(default_factory=dict)  # raw text as read
    status: str = NEW
    reason_code: str | None = None
    reason_text: str = ""
    evidence: list[str] = field(default_factory=list)
    suggestion: dict | None = None  # a Fix as a dict, for "accept suggested fix"
    options: list[dict] = field(default_factory=list)  # priced choices
    confirmed: set[str] = field(default_factory=set)  # codes the coordinator OK'd
    blocked_fixes: set[str] = field(default_factory=set)  # codes undone
    carrier_id: str | None = None
    price: float | None = None
    benchmark: float | None = None
    entered_price: float | None = None
    delivery_date: date | None = None
    requested_ship_date: date | None = None  # the ship date before booking moved it past a closure
    order_id: str = ""  # the store's key: the PO, or "<PO>#2", "<PO>#3" for later copies of the same PO

    def to_dict(self) -> dict:
        """Return the order as a JSON-safe dict (dates as ISO strings, sets as sorted lists)."""
        data = asdict(self)
        for name in ORDER_DATE_FIELDS:
            if data[name] is not None:
                data[name] = data[name].isoformat()
        for name in ORDER_SET_FIELDS:
            data[name] = sorted(data[name])
        if _is_date_suggestion(data["suggestion"]):
            for key in ("before", "after"):
                if isinstance(data["suggestion"].get(key), date):
                    data["suggestion"][key] = data["suggestion"][key].isoformat()
        return data

    @classmethod
    def from_dict(cls, d: dict) -> Order:
        """Rebuild an order from a dict made by to_dict."""
        data = dict(d)
        for name in ORDER_DATE_FIELDS:
            if data.get(name) is not None:
                data[name] = date.fromisoformat(data[name])
        for name in ORDER_SET_FIELDS:
            data[name] = set(data.get(name, []))
        if _is_date_suggestion(data.get("suggestion")):
            data["suggestion"] = dict(data["suggestion"])
            for key in ("before", "after"):
                if isinstance(data["suggestion"].get(key), str):
                    data["suggestion"][key] = date.fromisoformat(data["suggestion"][key])
        return cls(**data)


def _is_date_suggestion(suggestion: dict | None) -> bool:
    """Tell whether a suggested fix (as a dict) changes one of the order's date fields."""
    return bool(suggestion) and suggestion.get("field") in ORDER_DATE_FIELDS
