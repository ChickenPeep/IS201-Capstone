"""Address and customer checks (design §7.3): fix only when two sources agree, and never overwrite a real address."""
from __future__ import annotations

from typing import TYPE_CHECKING

from freight_desk.cleanup import normalize_street, normalize_text, normalize_zip, similarity, street_base, street_unit
from freight_desk.models import Customer, Failure, Fix, Order, ShipTo, ZipInfo

if TYPE_CHECKING:
    from freight_desk.rules import Context

CUSTOMER_UNKNOWN = "CUSTOMER_UNKNOWN"
ADDR_MISSING_FIELD = "ADDR_MISSING_FIELD"
ADDR_CITY_MISSPELLED = "ADDR_CITY_MISSPELLED"
ADDR_ZIP_WRONG = "ADDR_ZIP_WRONG"
ADDR_STREET_MISSPELLED = "ADDR_STREET_MISSPELLED"
ADDR_NEW_DESTINATION = "ADDR_NEW_DESTINATION"

# The order fields that make up a delivery address, in the order they are written.
ADDRESS_FIELDS = ("street", "city", "state", "zip")


# ---------------------------------------------------------------- small helpers


def _pct(score: float) -> str:
    """Write a similarity score as a whole percentage, e.g. 0.857 → '86%'."""
    return f"{score:.0%}"


def _known_address(address: ShipTo) -> dict[str, str]:
    """Return a known address as cleaned street/city/state/zip values, ready to put on an order."""
    return {
        "street": normalize_street(address.street),
        "city": normalize_text(address.city),
        "state": normalize_text(address.state),
        "zip": normalize_zip(address.zip),
    }


def _order_address(order: Order) -> dict[str, str]:
    """Return the order's street/city/state/zip as a dict."""
    return {name: getattr(order, name) for name in ADDRESS_FIELDS}


def _describe(address: dict[str, str]) -> str:
    """Write an address dict on one line, e.g. '1200 OAK ST, OSHKOSH, WI 54901'."""
    return f"{address['street']}, {address['city']}, {address['state']} {address['zip']}"


def _past_orders_to(ctx: Context, customer_id: str, address: ShipTo) -> int:
    """Count the customer's past orders delivered to this known address."""
    counts = ctx.ref.address_counts.get(customer_id, {})
    return counts.get((street_base(address.street), normalize_zip(address.zip)), 0)


def _past_orders_to_zip(ctx: Context, customer_id: str, zip_code: str) -> int:
    """Count the customer's past orders delivered anywhere in this ZIP."""
    counts = ctx.ref.address_counts.get(customer_id, {})
    return sum(n for (_street, past_zip), n in counts.items() if past_zip == zip_code)


def _known_zips(ctx: Context, customer_id: str) -> set[str]:
    """Return the ZIPs of the customer's known delivery addresses."""
    return {normalize_zip(a.zip) for a in ctx.ref.known_addresses(customer_id)}


def _is_real_city(ctx: Context, city: str, state: str) -> bool:
    """Say whether this city and state appear together anywhere in the ZIP table."""
    return any(info.city == city and info.state == state for info in ctx.ref.zips.values())


# ---------------------------------------------------------------- CUSTOMER_UNKNOWN


def _name_matches(order: Order, ctx: Context) -> list[tuple[float, Customer]]:
    """Return customers whose school name is close enough to the order's, best first."""
    matches = []
    for customer in ctx.ref.customers.values():
        score = similarity(order.school_name, customer.school_name)
        if score >= ctx.settings.name_similarity:
            matches.append((score, customer))
    matches.sort(key=lambda pair: (-pair[0], pair[1].customer_id))
    return matches


def _check_customer(order: Order, ctx: Context) -> Failure | None:
    """Flag an order whose customer ID is not in the customer list."""
    if order.customer_id in ctx.ref.customers:
        return None
    shown = order.customer_id or "(blank)"
    return Failure(CUSTOMER_UNKNOWN, "customer_id", f"Customer {shown} is not in the customer list")


def _customer_proposal(order: Order, ctx: Context, score: float, customer: Customer) -> Fix:
    """Build the customer-ID change with its evidence: the name match and the ZIP history."""
    cid = customer.customer_id
    name_line = f"customer list: '{order.school_name}' is {_pct(score)} like {cid} {customer.school_name}"
    if order.zip in _known_zips(ctx, cid):
        past = _past_orders_to_zip(ctx, cid, order.zip)
        zip_line = f"customer {cid}'s known address uses {order.zip} ({past} past orders)"
    else:
        zip_line = f"ZIP {order.zip or '(blank)'} is not one of customer {cid}'s known addresses"
    return Fix(CUSTOMER_UNKNOWN, "customer_id", order.customer_id, cid, [name_line, zip_line])


def _fix_customer(order: Order, ctx: Context) -> Fix | None:
    """Fix the ID when exactly one customer has a close school name and a known address at this ZIP."""
    agreeing = [(s, c) for s, c in _name_matches(order, ctx) if order.zip in _known_zips(ctx, c.customer_id)]
    if len(agreeing) != 1:
        return None
    return _customer_proposal(order, ctx, *agreeing[0])


def _suggest_customer(order: Order, ctx: Context) -> Fix | None:
    """Propose the closest school-name match, preferring one whose known ZIP agrees."""
    matches = _name_matches(order, ctx)
    if not matches:
        return None
    matches.sort(key=lambda pair: order.zip not in _known_zips(ctx, pair[1].customer_id))
    return _customer_proposal(order, ctx, *matches[0])


# ---------------------------------------------------------------- ADDR_MISSING_FIELD


def _missing_fields(order: Order) -> list[str]:
    """Return the address fields that are blank."""
    return [name for name in ADDRESS_FIELDS if not (getattr(order, name) or "").strip()]


def _field_fits(order: Order, known: dict[str, str], name: str, ctx: Context) -> bool:
    """Say whether one entered address field agrees with the same field of a known address."""
    entered = getattr(order, name)
    if name == "street":
        return similarity(street_base(entered), street_base(known["street"])) >= ctx.settings.street_similarity
    if name == "city":
        return similarity(entered, known["city"]) >= ctx.settings.city_similarity
    return entered == known[name]  # state and ZIP must match exactly


def _check_missing(order: Order, ctx: Context) -> Failure | None:
    """Flag an order with a blank street, city, state or ZIP."""
    missing = _missing_fields(order)
    if not missing:
        return None
    return Failure(ADDR_MISSING_FIELD, missing[0], f"Address incomplete: {', '.join(missing)} blank")


def _fill_proposal(order: Order, known: dict[str, str], missing: list[str], evidence: list[str]) -> Fix:
    """Build a fix that fills only the blank fields from a known address."""
    if len(missing) == 1:
        name = missing[0]
        return Fix(ADDR_MISSING_FIELD, name, getattr(order, name), known[name], evidence)
    before = _order_address(order)
    after = dict(before)
    for name in missing:
        after[name] = known[name]
    return Fix(ADDR_MISSING_FIELD, "address", before, after, evidence)


def _fix_missing(order: Order, ctx: Context) -> Fix | None:
    """Fill the blanks when the street or ZIP is given and the rest matches exactly one known address with history."""
    missing = _missing_fields(order)
    given = [name for name in ADDRESS_FIELDS if name not in missing]
    if "street" not in given and "zip" not in given:
        return None
    fitting = [
        a for a in ctx.ref.known_addresses(order.customer_id)
        if all(_field_fits(order, _known_address(a), name, ctx) for name in given)
    ]
    if len(fitting) != 1:
        return None
    address = fitting[0]
    past = _past_orders_to(ctx, order.customer_id, address)
    if past == 0:
        return None  # one source only: the address list, with nothing shipped there to back it up
    known = _known_address(address)
    evidence = [
        f"the {', '.join(given)} given match only one of customer {order.customer_id}'s "
        f"known addresses: {_describe(known)}",
        f"address history: {past} past orders to {_describe(known)}",
    ]
    return _fill_proposal(order, known, missing, evidence)


def _suggest_missing(order: Order, ctx: Context) -> Fix | None:
    """Propose the known address that agrees with the most of the fields given."""
    missing = _missing_fields(order)
    given = [name for name in ADDRESS_FIELDS if name not in missing]
    best: tuple[int, dict[str, str]] | None = None
    for address in ctx.ref.known_addresses(order.customer_id):
        known = _known_address(address)
        fits = sum(_field_fits(order, known, name, ctx) for name in given)
        if best is None or fits > best[0]:
            best = (fits, known)
    if best is None:
        return None
    fits, known = best
    evidence = [
        f"closest known address for customer {order.customer_id}: {_describe(known)}",
        f"it agrees with {fits} of the {len(given)} address fields given",
    ]
    return _fill_proposal(order, known, missing, evidence)


# ---------------------------------------------------------------- ADDR_CITY_MISSPELLED


def _check_city(order: Order, ctx: Context) -> Failure | None:
    """Flag a city that is a near-miss spelling of its ZIP's city, in the right state, and not a real city itself."""
    info = ctx.ref.zips.get(order.zip)
    if info is None or info.city == order.city or info.state != order.state:
        return None
    if similarity(order.city, info.city) < ctx.settings.city_similarity:
        return None  # too different to be a typo: the ZIP check decides
    if _is_real_city(ctx, order.city, order.state):
        return None  # a real city: never overwritten, the ZIP check decides
    return Failure(
        ADDR_CITY_MISSPELLED, "city",
        f"City '{order.city}' doesn't match ZIP {order.zip} ({info.city}, {info.state})",
    )


def _fix_city(order: Order, ctx: Context) -> Fix | None:
    """Use the ZIP table's spelling of the city."""
    if _check_city(order, ctx) is None:
        return None
    info = ctx.ref.zips[order.zip]
    score = similarity(order.city, info.city)
    return Fix(
        ADDR_CITY_MISSPELLED, "city", order.city, info.city,
        [
            f"ZIP table: {info.zip} is {info.city}, {info.state}",
            f"'{order.city}' is {_pct(score)} like {info.city} and the state {order.state} matches",
        ],
    )


# ---------------------------------------------------------------- ADDR_ZIP_WRONG


def _zip_neighbours(zip_code: str) -> list[str]:
    """Return every ZIP one digit change or one adjacent swap away from a five-digit ZIP."""
    if len(zip_code) != 5 or not zip_code.isdigit():
        return []
    found = set()
    for i in range(5):
        for digit in "0123456789":
            if digit != zip_code[i]:
                found.add(zip_code[:i] + digit + zip_code[i + 1:])
    for i in range(4):
        if zip_code[i] != zip_code[i + 1]:
            found.add(zip_code[:i] + zip_code[i + 1] + zip_code[i] + zip_code[i + 2:])
    return sorted(found)


def _zip_candidates(order: Order, ctx: Context) -> list[ZipInfo]:
    """Return neighbouring ZIPs from the table whose city is close to the order's and whose state matches."""
    candidates = []
    for zip_code in _zip_neighbours(order.zip):
        info = ctx.ref.zips.get(zip_code)
        if info is None or info.state != order.state:
            continue
        if similarity(info.city, order.city) >= ctx.settings.city_similarity:
            candidates.append(info)
    return candidates


def _check_zip(order: Order, ctx: Context) -> Failure | None:
    """Flag a ZIP that is not in the table, is in another state, or belongs to a clearly different city."""
    info = ctx.ref.zips.get(order.zip)
    if info is None:
        return Failure(ADDR_ZIP_WRONG, "zip", f"ZIP {order.zip} is not in the ZIP table")
    if info.state == order.state and similarity(info.city, order.city) >= ctx.settings.city_similarity:
        return None
    return Failure(
        ADDR_ZIP_WRONG, "zip",
        f"ZIP {order.zip} is {info.city}, {info.state}, not {order.city}, {order.state}",
    )


def _zip_proposal(order: Order, ctx: Context, info: ZipInfo, history_line: str) -> Fix:
    """Build the ZIP change with the ZIP-table line and the given second line of evidence."""
    return Fix(
        ADDR_ZIP_WRONG, "zip", order.zip, info.zip,
        [f"ZIP table: {info.zip} is {info.city}, {info.state}", history_line],
    )


def _fix_zip(order: Order, ctx: Context) -> Fix | None:
    """Fix the ZIP when exactly one near-miss ZIP fits the city and state and is one of the customer's known ZIPs."""
    known = _known_zips(ctx, order.customer_id)
    agreeing = [info for info in _zip_candidates(order, ctx) if info.zip in known]
    if len(agreeing) != 1:
        return None
    info = agreeing[0]
    past = _past_orders_to_zip(ctx, order.customer_id, info.zip)
    return _zip_proposal(
        order, ctx, info,
        f"customer {order.customer_id}'s known address uses {info.zip} ({past} past orders)",
    )


def _suggest_zip(order: Order, ctx: Context) -> Fix | None:
    """Propose the near-miss ZIP whose city is closest (the customer's own ZIPs first)."""
    candidates = _zip_candidates(order, ctx)
    if not candidates:
        return None
    known = _known_zips(ctx, order.customer_id)
    candidates.sort(key=lambda info: (-similarity(info.city, order.city), info.zip not in known, info.zip))
    best = candidates[0]
    return _zip_proposal(
        order, ctx, best,
        f"{best.zip} is one digit or one swap away from the entered {order.zip}",
    )


# ---------------------------------------------------------------- ADDR_STREET_MISSPELLED / ADDR_NEW_DESTINATION


def _is_known_address(order: Order, ctx: Context) -> bool:
    """Say whether the order's street and ZIP are already one of the customer's known addresses."""
    return ctx.ref.find_ship_to(order.customer_id, order.street, order.zip) is not None


def _house_number(street: str) -> str:
    """Return the leading house number of a cleaned street (its first word when that starts with a digit), else ''."""
    words = street.split()
    return words[0] if words and words[0][0].isdigit() else ""


def _street_candidates(order: Order, ctx: Context) -> list[tuple[float, ShipTo]]:
    """Return known addresses at this ZIP with the same house number and a close street (units ignored), best first."""
    entered = street_base(order.street)
    candidates = []
    for address in ctx.ref.known_addresses(order.customer_id):
        known = street_base(address.street)
        if normalize_zip(address.zip) != order.zip or _house_number(known) != _house_number(entered):
            continue  # a different house number may be a real neighbouring building: never "corrected"
        score = similarity(entered, known)
        if score >= ctx.settings.street_similarity:
            candidates.append((score, address))
    candidates.sort(key=lambda pair: -pair[0])
    return candidates


def _check_street(order: Order, ctx: Context) -> Failure | None:
    """Flag a street that is not known but is a near-miss of a known street at the same ZIP."""
    if _is_known_address(order, ctx) or not _street_candidates(order, ctx):
        return None
    return Failure(
        ADDR_STREET_MISSPELLED, "street",
        f"Street '{order.street}' is not one of customer {order.customer_id}'s known addresses",
    )


def _street_proposal(order: Order, ctx: Context, score: float, address: ShipTo) -> Fix:
    """Build the street change with its evidence; the entered unit (e.g. "STE 4") is kept on the corrected street."""
    known = _known_address(address)
    past = _past_orders_to(ctx, order.customer_id, address)
    unit = street_unit(order.street)
    corrected = f"{street_base(known['street'])} {unit}" if unit else known["street"]
    return Fix(
        ADDR_STREET_MISSPELLED, "street", order.street, corrected,
        [
            f"customer {order.customer_id}'s known address at {known['zip']} is {known['street']} "
            f"({past} past orders)",
            f"'{order.street}' is {_pct(score)} like {known['street']} and the ZIP {order.zip} matches",
        ],
    )


def _fix_street(order: Order, ctx: Context) -> Fix | None:
    """Use the known street when exactly one known street at this ZIP is a near-miss."""
    candidates = _street_candidates(order, ctx)
    if len(candidates) != 1:
        return None
    return _street_proposal(order, ctx, *candidates[0])


def _suggest_street(order: Order, ctx: Context) -> Fix | None:
    """Propose the closest known street at this ZIP."""
    candidates = _street_candidates(order, ctx)
    return _street_proposal(order, ctx, *candidates[0]) if candidates else None


def _check_new_destination(order: Order, ctx: Context) -> Failure | None:
    """Flag a valid address that is nothing like any of the customer's known addresses."""
    if _is_known_address(order, ctx) or _street_candidates(order, ctx):
        return None
    return Failure(
        ADDR_NEW_DESTINATION, None,
        f"New destination for customer {order.customer_id}: {_describe(_order_address(order))}",
    )


def _suggest_new_destination(order: Order, ctx: Context) -> Fix | None:
    """Propose the customer's most-used address instead; this is never applied automatically."""
    usual = ctx.ref.most_used_address(order.customer_id)
    if usual is None:
        return None
    known = _known_address(usual)
    past = _past_orders_to(ctx, order.customer_id, usual)
    entered = _order_address(order)
    return Fix(
        ADDR_NEW_DESTINATION, "address", entered, known,
        [
            f"customer {order.customer_id}'s usual address is {_describe(known)} ({past} past orders)",
            f"{_describe(entered)} is a real address in the ZIP table but new for this customer, "
            "so it may be a new building",
        ],
    )


# ---------------------------------------------------------------- the rule interface

# Checks in order. Each assumes the fields checked before it are sound.
_CHECKS = (
    (CUSTOMER_UNKNOWN, _check_customer),
    (ADDR_MISSING_FIELD, _check_missing),
    (ADDR_CITY_MISSPELLED, _check_city),
    (ADDR_ZIP_WRONG, _check_zip),
    (ADDR_STREET_MISSPELLED, _check_street),
    (ADDR_NEW_DESTINATION, _check_new_destination),
)

_FIXES = {
    CUSTOMER_UNKNOWN: _fix_customer,
    ADDR_MISSING_FIELD: _fix_missing,
    ADDR_CITY_MISSPELLED: _fix_city,
    ADDR_ZIP_WRONG: _fix_zip,
    ADDR_STREET_MISSPELLED: _fix_street,
}

_SUGGESTIONS = {
    CUSTOMER_UNKNOWN: _suggest_customer,
    ADDR_MISSING_FIELD: _suggest_missing,
    ADDR_ZIP_WRONG: _suggest_zip,
    ADDR_STREET_MISSPELLED: _suggest_street,
    ADDR_NEW_DESTINATION: _suggest_new_destination,
}


def check(order: Order, ctx: Context) -> list[Failure]:
    """Return the first address or customer problem found (at most one), skipping codes the coordinator confirmed."""
    for code, detect in _CHECKS:
        if code in order.confirmed:
            continue
        failure = detect(order, ctx)
        if failure is not None:
            return [failure]
    return []


def fix(order: Order, failure: Failure, ctx: Context) -> Fix | None:
    """Return the fix for this problem when two pieces of evidence agree, otherwise None."""
    fixer = _FIXES.get(failure.code)
    return fixer(order, ctx) if fixer else None


def suggest(order: Order, failure: Failure, ctx: Context) -> Fix | None:
    """Return a proposed fix for the coordinator to accept by hand, or None when there is nothing to propose."""
    proposer = _SUGGESTIONS.get(failure.code)
    return proposer(order, ctx) if proposer else None
