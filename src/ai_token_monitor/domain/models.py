"""Core immutable domain models shared across layers."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from ai_token_monitor.domain.enums import (
    ConnectionStatus,
    MetricKind,
    ProviderState,
    SpendDirection,
)


@dataclass(frozen=True, slots=True)
class QuotaWindow:
    """A single quota window (e.g. Plan Credits, Add-on, Shared)."""

    window_id: str
    display_name: str
    limit: Decimal | None = None
    used: Decimal | None = None
    remaining: Decimal | None = None
    usage_percent: float | None = None
    reset_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class ProviderSnapshot:
    """Unified, platform-agnostic snapshot shown to the UI.

    Everything the UI needs lives here. Providers must NOT pass raw JSON to the UI.
    Missing values use ``None`` (never auto-filled with 0).
    """

    provider_id: str
    display_name: str
    state: ProviderState
    metric_kind: MetricKind

    balance: Decimal | None = None
    currency: str | None = None

    credits_limit: Decimal | None = None
    credits_used: Decimal | None = None
    credits_remaining: Decimal | None = None
    quota_windows: tuple[QuotaWindow, ...] = field(default_factory=tuple)

    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None

    period_cost: Decimal | None = None
    budget: Decimal | None = None
    remaining_budget: Decimal | None = None
    usage_percent: float | None = None

    plan_name: str | None = None
    reset_at: datetime | None = None
    updated_at: datetime | None = None
    is_estimated: bool = False

    summary: str | None = None
    error_message: str | None = None

    def with_error(self, state: ProviderState, message: str) -> ProviderSnapshot:
        """Return a copy with an error state; keeps previously loaded values."""
        return ProviderSnapshot(
            provider_id=self.provider_id,
            display_name=self.display_name,
            state=state,
            metric_kind=self.metric_kind,
            balance=self.balance,
            currency=self.currency,
            credits_limit=self.credits_limit,
            credits_used=self.credits_used,
            credits_remaining=self.credits_remaining,
            quota_windows=self.quota_windows,
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
            total_tokens=self.total_tokens,
            period_cost=self.period_cost,
            budget=self.budget,
            remaining_budget=self.remaining_budget,
            usage_percent=self.usage_percent,
            plan_name=self.plan_name,
            reset_at=self.reset_at,
            updated_at=self.updated_at,
            is_estimated=self.is_estimated,
            summary=self.summary,
            error_message=message,
        )


@dataclass(frozen=True, slots=True)
class UsageSample:
    """One recorded metric value for a provider at a single refresh time.

    Built from a :class:`ProviderSnapshot` during a refresh. ``value`` is the
    primary metric to track; ``direction`` says whether spend makes the value
    go up or down so usage can be derived from value deltas.
    ``usage_percent`` is the snapshot's percentage (e.g. 30 → 30% used) and
    is ``None`` when the provider does not report a percentage.
    ``is_percentage`` indicates that ``value`` itself is a percentage (e.g.
    Codex quota-window usage), so the chart unit should be "%" rather than
    "tokens" or "积分".
    """

    provider_id: str
    timestamp: datetime
    metric_kind: MetricKind
    value: Decimal
    direction: SpendDirection
    currency: str | None = None
    usage_percent: float | None = None
    is_percentage: bool = False


@dataclass(frozen=True, slots=True)
class ConnectionResult:
    """Result of :meth:`UsageProvider.test_connection`."""

    status: ConnectionStatus
    message: str
    detail: str | None = None
