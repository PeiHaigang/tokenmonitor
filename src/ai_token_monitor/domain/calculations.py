"""Pure calculation rules for budget and usage. No I/O, no Qt."""

from __future__ import annotations

from decimal import Decimal

from ai_token_monitor.domain.enums import MetricKind, ProviderState, SpendDirection
from ai_token_monitor.domain.models import ProviderSnapshot, UsageSample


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


def usage_unit_label(kind: MetricKind, currency: str | None) -> str:
    """Human-readable unit suffix for a tracked metric kind."""
    if kind in (MetricKind.BALANCE, MetricKind.BUDGET, MetricKind.COST):
        return currency or ""
    if kind == MetricKind.CREDITS:
        return "积分"
    if kind == MetricKind.USAGE:
        return "tokens"
    return ""


def build_usage_sample(provider_id: str, snapshot: ProviderSnapshot) -> UsageSample | None:
    """Build a recordable :class:`UsageSample` from a snapshot.

    Returns ``None`` when the snapshot has no usable primary metric (e.g. an
    error/loading state). The chosen metric and direction follow spec §3.5:

    - BALANCE: drops as you spend (direction DECREASE).
    - BUDGET / COST: accumulates spend (direction INCREASE).
    - CREDITS: ``credits_used`` accumulates (INCREASE); fall back to
      ``credits_remaining`` which drops as you spend (DECREASE).
    - USAGE: ``total_tokens`` accumulates (INCREASE).
    """
    # Only record samples when the provider has usable data.
    if snapshot.state not in (ProviderState.AVAILABLE, ProviderState.PARTIAL):
        return None

    kind = snapshot.metric_kind
    timestamp = snapshot.updated_at
    if timestamp is None:
        return None

    if kind == MetricKind.BALANCE:
        if snapshot.balance is None:
            return None
        return UsageSample(
            provider_id, timestamp, kind, snapshot.balance,
            SpendDirection.DECREASE, snapshot.currency,
            usage_percent=snapshot.usage_percent,
        )
    if kind in (MetricKind.BUDGET, MetricKind.COST):
        if snapshot.period_cost is None:
            return None
        return UsageSample(
            provider_id, timestamp, kind, snapshot.period_cost,
            SpendDirection.INCREASE, snapshot.currency,
            usage_percent=snapshot.usage_percent,
        )
    if kind == MetricKind.CREDITS:
        if snapshot.credits_used is not None:
            return UsageSample(
                provider_id, timestamp, kind, snapshot.credits_used,
                SpendDirection.INCREASE, None,
                usage_percent=snapshot.usage_percent,
            )
        if snapshot.credits_remaining is not None:
            return UsageSample(
                provider_id, timestamp, kind, snapshot.credits_remaining,
                SpendDirection.DECREASE, None,
                usage_percent=snapshot.usage_percent,
            )
        return None
    if kind == MetricKind.USAGE:
        if snapshot.total_tokens is None:
            return None
        return UsageSample(
            provider_id, timestamp, kind,
            Decimal(snapshot.total_tokens),
            SpendDirection.INCREASE, None,
            usage_percent=snapshot.usage_percent,
        )
    return None


def interval_usage(prev: UsageSample, cur: UsageSample) -> Decimal:
    """Usage between two consecutive samples (always non-negative in sign of spend).

    Positive means spend happened in the interval; negative means the tracked
    value moved the opposite way (e.g. a balance top-up or refund).

    For CREDITS providers (e.g. Codex) the meaningful consumption metric is the
    percentage-point change in ``usage_percent``; this makes the bar chart show
    "consumed 10%" instead of the absolute remaining credits level.
    """
    if prev is None or cur is None:
        return Decimal("0")
    if (
        cur.metric_kind == MetricKind.CREDITS
        and prev.usage_percent is not None
        and cur.usage_percent is not None
    ):
        return Decimal(str(round(cur.usage_percent - prev.usage_percent, 1)))
    delta = cur.value - prev.value
    return delta if cur.direction == SpendDirection.INCREASE else -delta


def period_usage(samples: list[UsageSample]) -> Decimal | None:
    """Net usage over a whole sample series (first -> last).

    ``None`` when there are fewer than two samples or values are missing.
    """
    if len(samples) < 2:
        return None
    return interval_usage(samples[0], samples[-1])


def daily_usage(
    samples: list[UsageSample],
    *,
    year: int,
    month: int,
) -> list[Decimal]:
    """Daily total usage for every day of the given month.

    Returns a list of ``Decimal`` whose length equals the number of days in
    the month (28-31 depending on the month). Index ``0`` is day 1. Each entry
    is the sum of the interval usage attributed to that day, i.e. the usage
    measured by each sample whose timestamp falls on that day relative to the
    previous sample. Days without samples are ``Decimal("0")``.
    """
    from calendar import monthrange

    num_days = monthrange(year, month)[1]
    daily = [Decimal("0") for _ in range(num_days)]
    ordered = sorted(samples, key=lambda s: s.timestamp)
    for i in range(1, len(ordered)):
        cur = ordered[i]
        if cur.timestamp.year == year and cur.timestamp.month == month:
            daily[cur.timestamp.day - 1] += interval_usage(ordered[i - 1], cur)
    return daily
