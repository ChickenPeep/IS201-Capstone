"""Run every order check, apply the fixes the data proves, and repeat until the order settles."""
from __future__ import annotations

from dataclasses import dataclass, field

from freight_desk import rules
from freight_desk.models import DROPPED, Failure, Fix, Order


@dataclass
class CheckOutcome:
    fixes: list[Fix] = field(default_factory=list)
    unresolved: list[Failure] = field(default_factory=list)
    suggestion: Fix | None = None


def _failures(order: Order, ctx: rules.Context) -> list[tuple[object, Failure]]:
    """Run every rule's check in precedence order, leaving out codes the coordinator confirmed."""
    found = []
    for rule in rules.ORDER_RULES:
        for failure in rule.check(order, ctx):
            if failure.code not in order.confirmed:
                found.append((rule, failure))
    return found


def run_order_checks(order: Order, ctx: rules.Context) -> CheckOutcome:
    """Check the order, apply each proven fix and re-check, up to settings.max_passes passes plus a final check; stop once it is DROPPED."""
    outcome = CheckOutcome()
    if order.status == DROPPED:
        return outcome  # a dropped copy is never checked again
    max_passes = ctx.settings.max_passes
    for _ in range(max_passes):
        found = _failures(order, ctx)
        if not found:
            return outcome
        applied_any = False
        for rule, failure in found:
            blocked = failure.code in order.blocked_fixes
            fix = None if blocked else rule.fix(order, failure, ctx)
            if fix is not None:
                rules.apply_fix(order, fix)
                outcome.fixes.append(fix)
                applied_any = True
                if order.status == DROPPED:
                    # The order was an identical copy: nothing about it needs the coordinator.
                    outcome.unresolved = []
                    outcome.suggestion = None
                    return outcome
                continue
            outcome.unresolved.append(failure)
            suggest = getattr(rule, "suggest", None)
            if outcome.suggestion is None and suggest is not None and not blocked:
                # A fix the coordinator undid is never proposed again.
                outcome.suggestion = suggest(order, failure, ctx)
        if outcome.unresolved or not applied_any:
            return outcome
    if not _failures(order, ctx):
        return outcome  # the last pass's fixes settled the order
    outcome.unresolved = [
        Failure("COULD_NOT_SETTLE", None, f"Still changing after {max_passes} passes")
    ]
    return outcome
