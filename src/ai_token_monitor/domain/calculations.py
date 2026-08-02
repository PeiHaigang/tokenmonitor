"""Pure calculation rules for budget and usage. No I/O, no Qt."""

from __future__ import annotations

from decimal import Decimal


def calculate_remaining_budget(
    budget: Decimal | None,
    cost: Decimal | None,
) -> tuple[Decimal | None, float | None]:
    """Return ``(remaining, used_percent)``.

    Rules (spec §13):
    - amounts use Decimal;
    - no budget or no cost -> nothing to show;
    - over budget is clamped to 0 remaining but the percent can exceed 100.
    """
    if budget is None or cost is None or budget <= 0:
        return None, None

    remaining = max(budget - cost, Decimal("0"))
    percent = float(cost / budget * Decimal("100"))
    return remaining, percent


def calculate_quota_remaining(
    limit: Decimal | None,
    used: Decimal | None,
) -> tuple[Decimal | None, float | None]:
    """Return ``(remaining, usage_percent)`` for a quota window."""
    if limit is None or used is None or limit <= 0:
        return None, None

    remaining = max(limit - used, Decimal("0"))
    percent = float(used / limit * Decimal("100"))
    return remaining, percent


def is_over_budget(budget: Decimal | None, cost: Decimal | None) -> bool:
    if budget is None or cost is None or budget <= 0:
        return False
    return cost > budget
