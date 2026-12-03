"""LTL pricing (distance, base rate, fuel, school fees) and the delivery schedule (transit, closures, due date)."""
from __future__ import annotations

import math

from freight_desk.dates import add_business_days, next_business_day, subtract_business_days
from freight_desk.models import Carrier, Order, Quote
from freight_desk.reference import Reference
from freight_desk.rules import Context

EARTH_RADIUS_MILES = 3958.8

# Problems a quote can carry when the schedule cannot work.
SCHOOL_CLOSED = "SCHOOL_CLOSED"
DEADLINE_UNREACHABLE = "DEADLINE_UNREACHABLE"


def distance_miles(from_zip: str, to_zip: str, ref: Reference, road_factor: float) -> float:
    """Return the straight-line (haversine) miles between two ZIPs times the road factor."""
    ends = []
    for zip_code in (from_zip, to_zip):
        info = ref.zips.get(zip_code)
        if info is None:
            raise ValueError(f"ZIP {zip_code!r} is not in the ZIP table, so the distance cannot be measured")
        ends.append(info)
    start, end = ends
    lat1, lat2 = math.radians(start.lat), math.radians(end.lat)
    d_lat = lat2 - lat1
    d_lon = math.radians(end.lon - start.lon)
    a = math.sin(d_lat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(d_lon / 2) ** 2
    straight = 2 * EARTH_RADIUS_MILES * math.asin(math.sqrt(a))
    return straight * road_factor


def rate_per_cwt(freight_class: int, miles: float, ref: Reference) -> float:
    """Return the rate per hundred pounds for the class and the band where miles_min <= miles < miles_max."""
    for band_class, miles_min, miles_max, rate in ref.rates:
        if band_class == freight_class and miles_min <= miles < miles_max:
            return rate
    raise ValueError(f"No rate for freight class {freight_class} at {miles:.1f} miles in the rate table")


def needs_liftgate(order: Order, ref: Reference) -> bool:
    """Return True unless the order's address is a known ship-to with a loading dock."""
    ship_to = ref.find_ship_to(order.customer_id, order.street, order.zip)
    return ship_to is None or not ship_to.has_dock


def quote(order: Order, carrier: Carrier, ctx: Context, weight_lb: float | None = None) -> Quote:
    """Price the order with this carrier and schedule its delivery around school closures and the due date."""
    weight = order.weight_lb if weight_lb is None else weight_lb
    if weight is None:
        raise ValueError(f"PO {order.po_number}: cannot price an order with no weight")
    if order.ship_date is None or order.due_date is None:
        raise ValueError(f"PO {order.po_number}: cannot schedule an order without ship and due dates")
    product = ctx.ref.products.get(order.sku)
    if product is None:
        raise ValueError(f"PO {order.po_number}: SKU {order.sku!r} is not in the product table")

    miles = distance_miles(ctx.settings.warehouse_zip, order.zip, ctx.ref, ctx.settings.road_factor)
    rate = rate_per_cwt(product.freight_class, miles, ctx.ref)

    base = round(max(carrier.min_charge, weight / 100 * rate * carrier.rate_multiplier), 2)
    fuel = round(base * carrier.fuel_pct, 2)
    limited_access = round(carrier.limited_access_fee, 2)
    liftgate = round(carrier.liftgate_fee, 2) if needs_liftgate(order, ctx.ref) else 0.0
    breakdown = {"base": base, "fuel": fuel, "limited_access": limited_access, "liftgate": liftgate}
    price = round(base + fuel + limited_access + liftgate, 2)

    transit_days = 1 + math.ceil(miles / ctx.settings.transit_miles_per_day)
    ship_date = order.ship_date
    delivery_date = add_business_days(ship_date, transit_days)

    def result(ship, delivery, problem=None) -> Quote:
        """Build the quote with these dates, marked unworkable when there is a problem."""
        return Quote(
            carrier_id=carrier.carrier_id,
            price=price,
            breakdown=breakdown,
            transit_days=transit_days,
            ship_date=ship,
            delivery_date=delivery,
            workable=problem is None,
            problem=problem,
        )

    ship_to = ctx.ref.find_ship_to(order.customer_id, order.street, order.zip)
    if (
        ship_to is not None
        and ship_to.closed_from is not None
        and ship_to.closed_to is not None
        and ship_to.closed_from <= delivery_date <= ship_to.closed_to
    ):
        new_delivery = next_business_day(ship_to.closed_to)
        new_ship = subtract_business_days(new_delivery, transit_days)
        if new_delivery <= order.due_date:
            return result(new_ship, new_delivery)
        # Too late either way: show the earliest dates it could actually ship and arrive.
        return result(new_ship, new_delivery, SCHOOL_CLOSED)

    if delivery_date > order.due_date:
        return result(ship_date, delivery_date, DEADLINE_UNREACHABLE)
    return result(ship_date, delivery_date)
