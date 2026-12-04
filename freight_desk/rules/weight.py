"""Product, weight and pallet checks (design §7.3): fix only when the product list and a clean ratio or whole pallet count agree."""
from __future__ import annotations

from typing import TYPE_CHECKING

from freight_desk.cleanup import similarity
from freight_desk.models import Failure, Fix, Order, Product

if TYPE_CHECKING:
    from freight_desk.rules import Context

SKU_UNKNOWN = "SKU_UNKNOWN"
WEIGHT_MISSING = "WEIGHT_MISSING"
PALLETS_MISSING = "PALLETS_MISSING"
WEIGHT_DECIMAL = "WEIGHT_DECIMAL"
WEIGHT_UNITS = "WEIGHT_UNITS"
WEIGHT_PALLET_MISMATCH = "WEIGHT_PALLET_MISMATCH"
TOO_BIG_FOR_LTL = "TOO_BIG_FOR_LTL"

# Unit facts, not thresholds: a weight typed in kg reads 0.4536 of the real pounds.
KG_PER_LB = 0.4536
LB_PER_KG = 2.20462

# The clean ratios a typing slip leaves between the entered and the expected weight:
# (ratio, code, multiplier that undoes the slip, what went wrong).
_SLIPS = (
    (10.0, WEIGHT_DECIMAL, 0.1, "a misplaced decimal point"),
    (0.1, WEIGHT_DECIMAL, 10.0, "a misplaced decimal point"),
    (KG_PER_LB, WEIGHT_UNITS, LB_PER_KG, "the weight entered in kg (1 kg = 2.20462 lb)"),
)


# ---------------------------------------------------------------- small helpers


def _lb(value: float) -> str:
    """Write a weight in pounds without trailing zeros, e.g. 1800.0 → '1800 lb'."""
    return f"{value:g} lb"


def _times(ratio: float) -> str:
    """Write a ratio to three significant figures, e.g. 0.45361 → '0.454×'."""
    return f"{ratio:.3g}×"


def _product(order: Order, ctx: Context) -> Product | None:
    """Return the order's product from the product list, or None when the SKU is unknown."""
    return ctx.ref.products.get(order.sku)


def _has_weight(order: Order) -> bool:
    """Say whether the order has a usable weight (present and above zero)."""
    return order.weight_lb is not None and order.weight_lb > 0


def _has_pallets(order: Order) -> bool:
    """Say whether the order has a usable pallet count (present and above zero)."""
    return order.pallets is not None and order.pallets > 0


def _expected(order: Order, product: Product) -> float:
    """Return the weight the product list expects for the order's pallets."""
    return order.pallets * product.lb_per_pallet


def _product_line(product: Product) -> str:
    """Write the product-list evidence line, e.g. 'product list: PAP-100 is 600 lb per pallet'."""
    return f"product list: {product.sku} is {_lb(product.lb_per_pallet)} per pallet"


def _pallets(count: int) -> str:
    """Write a pallet count with the right noun, e.g. '1 pallet', '10 pallets'."""
    return f"{count} pallet" if count == 1 else f"{count} pallets"


def _whole_pallets(weight: float, product: Product, ctx: Context) -> int | None:
    """Return the whole pallet count this weight proves (within pallet_round_tolerance of a pallet, 1 to ltl_max_pallets), else None."""
    count = weight / product.lb_per_pallet
    whole = round(count)
    if 1 <= whole <= ctx.settings.ltl_max_pallets and abs(count - whole) <= ctx.settings.pallet_round_tolerance:
        return whole  # a count over the shared-truck limit is not proof of anything
    return None


def _other_pallet_count(order: Order, product: Product, ctx: Context) -> int | None:
    """Return a provable whole pallet count for the order's weight that differs from the pallets entered, else None."""
    whole = _whole_pallets(order.weight_lb, product, ctx)
    return whole if whole is not None and whole != order.pallets else None


def _find_slip(ratio: float, ctx: Context) -> tuple[float, str, float, str] | None:
    """Return the typing slip whose clean ratio this one is within ratio_tolerance of, or None."""
    for slip in _SLIPS:
        target = slip[0]
        if abs(ratio - target) <= target * ctx.settings.ratio_tolerance:
            return slip
    return None


# ---------------------------------------------------------------- SKU_UNKNOWN


def _check_sku(order: Order, ctx: Context) -> Failure | None:
    """Flag an SKU that is not in the product list."""
    if _product(order, ctx) is not None:
        return None
    shown = order.sku or "(blank)"
    return Failure(SKU_UNKNOWN, "sku", f"Unknown product {shown}, can't check weight or class")


def _fix_sku(order: Order, ctx: Context) -> Fix | None:
    """Fix the SKU when exactly one product looks like it and the order's weight fits that product."""
    similar = []
    for product in ctx.ref.products.values():
        score = similarity(order.sku, product.sku)
        if score >= ctx.settings.sku_similarity:
            similar.append((score, product))
    if len(similar) != 1 or not _has_weight(order) or not _has_pallets(order):
        return None
    score, product = similar[0]
    expected = _expected(order, product)
    ratio = order.weight_lb / expected
    if abs(ratio - 1) > ctx.settings.weight_band:
        return None  # the name looks right but the weight doesn't back it up: one signal only
    return Fix(
        SKU_UNKNOWN, "sku", order.sku, product.sku,
        [
            f"product list: '{order.sku}' is {score:.0%} like {product.sku} ({product.description})",
            f"the weight fits {product.sku}: {_lb(order.weight_lb)} is {_times(ratio)} the "
            f"{_lb(expected)} expected for {order.pallets} pallets at {_lb(product.lb_per_pallet)} each",
        ],
    )


# ---------------------------------------------------------------- WEIGHT_MISSING / PALLETS_MISSING


def _check_weight_missing(order: Order, ctx: Context) -> Failure | None:
    """Flag a blank, zero or negative weight."""
    if _has_weight(order):
        return None
    if not _has_pallets(order):
        return Failure(WEIGHT_MISSING, "weight_lb", "No weight or pallets")
    return Failure(WEIGHT_MISSING, "weight_lb", "No weight entered")


def _fix_weight_missing(order: Order, ctx: Context) -> Fix | None:
    """Estimate the weight as pallets × the product's pounds per pallet."""
    product = _product(order, ctx)
    if product is None or _has_weight(order) or not _has_pallets(order):
        return None
    estimate = float(_expected(order, product))
    return Fix(
        WEIGHT_MISSING, "weight_lb", order.weight_lb, estimate,
        [
            _product_line(product),
            f"{order.pallets} pallets × {_lb(product.lb_per_pallet)} = {_lb(estimate)}, "
            "estimated because no weight was entered",
        ],
    )


def _check_pallets_missing(order: Order, ctx: Context) -> Failure | None:
    """Flag a blank or zero pallet count."""
    if _has_pallets(order):
        return None
    return Failure(PALLETS_MISSING, "pallets", "No pallet count entered")


def _fix_pallets_missing(order: Order, ctx: Context) -> Fix | None:
    """Set the pallet count when the weight divides into a whole number of the product's pallets."""
    product = _product(order, ctx)
    if product is None or _has_pallets(order) or not _has_weight(order):
        return None
    whole = _whole_pallets(order.weight_lb, product, ctx)
    if whole is None:
        return None
    count = order.weight_lb / product.lb_per_pallet
    return Fix(
        PALLETS_MISSING, "pallets", order.pallets, whole,
        [
            _product_line(product),
            f"{_lb(order.weight_lb)} ÷ {_lb(product.lb_per_pallet)} per pallet = {count:.2f}, "
            f"within {ctx.settings.pallet_round_tolerance:g} of {whole} whole pallets",
        ],
    )


# ---------------------------------------------------------------- WEIGHT_DECIMAL / WEIGHT_UNITS / WEIGHT_PALLET_MISMATCH


def _check_ratio(order: Order, ctx: Context) -> Failure | None:
    """Flag a weight outside weight_band of what the product list expects: a decimal slip, kg, or a pallet mismatch."""
    product = _product(order, ctx)
    if product is None or not _has_weight(order) or not _has_pallets(order):
        return None  # nothing to compare against: an earlier check covers it
    expected = _expected(order, product)
    ratio = order.weight_lb / expected
    if abs(ratio - 1) <= ctx.settings.weight_band:
        return None
    slip = _find_slip(ratio, ctx)
    other = _other_pallet_count(order, product, ctx)
    if slip is not None and other is not None:
        # Two readings each backed by the product list: a slip in the weight, or a wrong pallet count. Never guess.
        corrected = round(order.weight_lb * slip[2], 1)
        return Failure(
            WEIGHT_PALLET_MISMATCH, "pallets",
            f"Weight and pallets disagree: {_lb(order.weight_lb)} fits {_pallets(other)} of {product.sku}, "
            f"or {_pallets(order.pallets)} weighing {_lb(corrected)} if it is {slip[3]}",
        )
    if slip is not None:
        return Failure(
            slip[1], "weight_lb",
            f"Weight {_lb(order.weight_lb)} is {_times(ratio)} the {_lb(expected)} expected "
            f"for {order.pallets} pallets of {product.sku}",
        )
    count = order.weight_lb / product.lb_per_pallet
    return Failure(
        WEIGHT_PALLET_MISMATCH, "pallets",
        f"Weight and pallets disagree: {_lb(order.weight_lb)} implies {count:.1f} pallets of {product.sku}; "
        f"{order.pallets} pallets implies {_lb(expected)}",
    )


def _fix_slip(order: Order, ctx: Context) -> Fix | None:
    """Undo a decimal or kg slip when the ratio to the product list's expected weight is that slip's clean ratio."""
    product = _product(order, ctx)
    if product is None or not _has_weight(order) or not _has_pallets(order):
        return None
    expected = _expected(order, product)
    ratio = order.weight_lb / expected
    slip = _find_slip(ratio, ctx)
    if slip is None or _other_pallet_count(order, product, ctx) is not None:
        return None  # no slip, or a wrong pallet count explains the weight just as well
    _target, code, multiplier, explanation = slip
    corrected = round(order.weight_lb * multiplier, 1)
    return Fix(
        code, "weight_lb", order.weight_lb, corrected,
        [
            f"{_product_line(product)}, so {order.pallets} pallets should weigh about {_lb(expected)}",
            f"the entered {_lb(order.weight_lb)} is {_times(ratio)} that, which points to {explanation}",
        ],
    )


def _fix_mismatch(order: Order, ctx: Context) -> Fix | None:
    """Correct the pallet count when the weight divides into a whole number of the product's pallets."""
    product = _product(order, ctx)
    if product is None or not _has_weight(order) or not _has_pallets(order):
        return None
    whole = _other_pallet_count(order, product, ctx)
    if whole is None or _find_slip(order.weight_lb / _expected(order, product), ctx) is not None:
        return None  # no provable count, or a decimal/kg slip explains the weight just as well
    count = order.weight_lb / product.lb_per_pallet
    return Fix(
        WEIGHT_PALLET_MISMATCH, "pallets", order.pallets, whole,
        [
            f"{_product_line(product)}, so {order.pallets} pallets would weigh about "
            f"{_lb(_expected(order, product))}, not {_lb(order.weight_lb)}",
            f"{_lb(order.weight_lb)} ÷ {_lb(product.lb_per_pallet)} per pallet = {count:.2f}, "
            f"within {ctx.settings.pallet_round_tolerance:g} of {whole} whole pallets",
        ],
    )


# ---------------------------------------------------------------- TOO_BIG_FOR_LTL


def _check_too_big(order: Order, ctx: Context) -> Failure | None:
    """Flag an order a shared truck can't carry: too heavy, too many pallets, or too heavy per pallet."""
    settings = ctx.settings
    reasons = []
    if _has_weight(order) and order.weight_lb > settings.ltl_max_lb:
        reasons.append(f"{_lb(order.weight_lb)} is over the {_lb(settings.ltl_max_lb)} limit")
    if _has_pallets(order) and order.pallets > settings.ltl_max_pallets:
        reasons.append(f"{order.pallets} pallets is over the {settings.ltl_max_pallets}-pallet limit")
    if _has_weight(order) and _has_pallets(order):
        per_pallet = order.weight_lb / order.pallets
        if per_pallet > settings.max_lb_per_pallet:
            reasons.append(
                f"{_lb(round(per_pallet, 1))} per pallet is over the {_lb(settings.max_lb_per_pallet)} limit"
            )
    if not reasons:
        return None
    return Failure(
        TOO_BIG_FOR_LTL, None,
        f"Too big for a shared truck, book a full truck by hand: {'; '.join(reasons)}",
    )


# ---------------------------------------------------------------- the rule interface

# Checks in order. Each assumes the fields checked before it are sound, and TOO_BIG_FOR_LTL comes last
# so it is only raised in a pass with no other product, weight or pallet problem.
_CHECKS = (
    (SKU_UNKNOWN, _check_sku),
    (WEIGHT_MISSING, _check_weight_missing),
    (PALLETS_MISSING, _check_pallets_missing),
    (None, _check_ratio),  # raises WEIGHT_DECIMAL, WEIGHT_UNITS or WEIGHT_PALLET_MISMATCH
    (TOO_BIG_FOR_LTL, _check_too_big),
)

_FIXES = {
    SKU_UNKNOWN: _fix_sku,
    WEIGHT_MISSING: _fix_weight_missing,
    PALLETS_MISSING: _fix_pallets_missing,
    WEIGHT_DECIMAL: _fix_slip,
    WEIGHT_UNITS: _fix_slip,
    WEIGHT_PALLET_MISMATCH: _fix_mismatch,
}


def check(order: Order, ctx: Context) -> list[Failure]:
    """Return the first product, weight or pallet problem found (at most one), skipping codes the coordinator confirmed."""
    for code, detect in _CHECKS:
        if code in order.confirmed:
            continue
        failure = detect(order, ctx)
        if failure is not None and failure.code not in order.confirmed:
            return [failure]
    return []


def fix(order: Order, failure: Failure, ctx: Context) -> Fix | None:
    """Return the fix for this problem when the product list and the numbers agree, otherwise None."""
    fixer = _FIXES.get(failure.code)
    if fixer is None:
        return None
    proposed = fixer(order, ctx)
    return proposed if proposed is not None and proposed.code == failure.code else None
