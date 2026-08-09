"""ViewModel for the usage statistics window (spec §new).

Turns stored :class:`UsageSample` rows into chart-ready series and a summary,
and translates domain models into display strings. Holds no Qt widgets.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from decimal import Decimal
from typing import Any

from PySide6.QtCore import QObject, Signal

from ai_token_monitor.application.commands import AppCommands
from ai_token_monitor.domain.calculations import (
    daily_usage,
    interval_usage,
    period_usage,
    usage_unit_label,
)
from ai_token_monitor.domain.enums import MetricKind
from ai_token_monitor.domain.models import UsageSample
from ai_token_monitor.presentation.formatting import (
    format_credits,
    format_int,
    format_money,
    short_datetime,
)


class StatsViewModel(QObject):
    data_changed = Signal()
    refresh_completed = Signal()

    def __init__(self, commands: AppCommands) -> None:
        super().__init__()
        self._commands = commands
        self._provider_id: str | None = None
        self._since: datetime | None = None
        self._until: datetime | None = None
        self._samples: list[UsageSample] = []
        self._value_series: list[tuple[datetime, Decimal]] = []
        self._usage_series: list[tuple[datetime, Decimal]] = []
        self._summary: dict[str, Any] = {}
        self._comparison_data: list[dict[str, Any]] = []
        self._unit = ""
        self._usage_unit = ""
        self._decimals = 2
        self._monthly_mode = False
        self._month: tuple[int, int] | None = None
        self._daily_series: list[tuple[int, Decimal]] = []
        self._monthly_total: Decimal = Decimal("0")

    # -- inputs ----------------------------------------------------------
    def set_provider(self, provider_id: str | None) -> None:
        self._provider_id = provider_id
        self._reload_current()

    def set_range(self, since: datetime | None, until: datetime | None = None) -> None:
        self._since = since
        self._until = until
        self._monthly_mode = False
        self.reload()

    def load_monthly(self, year: int, month: int) -> None:
        """Switch to monthly mode and compute daily usage for ``(year, month)``."""
        self._month = (year, month)
        self._monthly_mode = True
        self._compute_monthly()

    def set_monthly_mode(self, enabled: bool) -> None:
        """Toggle monthly mode without changing the selected month."""
        self._monthly_mode = enabled
        if enabled:
            if self._month is None:
                months = self.available_months()
                if months:
                    self._month = months[0]
            self._compute_monthly()
        else:
            self.reload()

    def available_months(self) -> list[tuple[int, int]]:
        """Distinct ``(year, month)`` tuples present in the current provider's history."""
        if self._provider_id is None:
            return []
        samples = self._commands.get_usage_history(self._provider_id)
        return sorted(
            {(s.timestamp.year, s.timestamp.month) for s in samples}, reverse=True
        )

    def configured_providers(self) -> list[tuple[str, str]]:
        return [(p.id, p.display_name) for p in self._commands.list_providers()]

    # -- refresh ---------------------------------------------------------
    def refresh(self) -> None:
        """Trigger an immediate provider refresh.

        New :class:`UsageSample` rows are recorded at the current time, so the
        time axis advances to "now". The :class:`RefreshService` listener wired
        in the window reloads and re-renders once the refresh completes.
        """
        asyncio.ensure_future(self._do_refresh())

    async def _do_refresh(self) -> None:
        try:
            await self._commands.refresh_now()
        finally:
            self.refresh_completed.emit()

    def clear_history(self, provider_id: str | None) -> None:
        self._commands.clear_usage_history(provider_id)
        if provider_id is None or provider_id == self._provider_id:
            self.reload()

    # -- outputs ---------------------------------------------------------
    @property
    def has_data(self) -> bool:
        return bool(self._samples)

    @property
    def provider_id(self) -> str | None:
        return self._provider_id

    @property
    def value_series(self) -> list[tuple[datetime, Decimal]]:
        return self._value_series

    @property
    def usage_series(self) -> list[tuple[datetime, Decimal]]:
        return self._usage_series

    @property
    def daily_series(self) -> list[tuple[int, Decimal]]:
        """Per-day total usage for the selected month: ``(day, value)``, day 1-based."""
        return self._daily_series

    @property
    def monthly_total(self) -> Decimal:
        return self._monthly_total

    @property
    def month_label(self) -> str:
        if self._month is None:
            return ""
        return f"{self._month[0]}-{self._month[1]:02d}"

    @property
    def unit(self) -> str:
        return self._unit

    @property
    def usage_unit(self) -> str:
        return self._usage_unit

    @property
    def summary(self) -> dict[str, Any]:
        return self._summary

    def format_value(self, value: Decimal) -> str:
        if self._provider_id is None or not self._samples:
            return f"{value:.{self._decimals}f}"
        kind = self._samples[0].metric_kind
        currency = self._samples[0].currency
        is_pct = self._samples[0].is_percentage
        if kind in (MetricKind.BALANCE, MetricKind.BUDGET, MetricKind.COST):
            return format_money(value, currency, self._decimals)
        if kind == MetricKind.CREDITS:
            return format_credits(value, 0)
        if kind == MetricKind.USAGE:
            if is_pct:
                return f"{int(value)}%"
            return format_int(int(value))
        return f"{value:.{self._decimals}f}"

    def format_usage_value(self, value: Decimal | None) -> str:
        """Format an interval-usage value (e.g. "10%" for Codex percentage tracking)."""
        if value is None:
            return "—"
        if not self._samples:
            return f"{value:.{self._decimals}f}"
        kind = self._samples[0].metric_kind
        is_pct = self._samples[0].is_percentage
        if kind == MetricKind.CREDITS:
            return f"{value:.1f}%"
        if kind == MetricKind.USAGE and is_pct:
            return f"{value:.1f}%"
        return self.format_value(value)

    # -- comparison (multi-provider) -------------------------------------
    @property
    def comparison_chart_items(self) -> list[tuple[str, Decimal, str]]:
        """Return ``(display_name, value, "formatted_value unit")`` for the chart."""
        return [
            (d["display_name"], d["value"], f"{d['formatted']} {d['unit']}")
            for d in self._comparison_data
        ]

    @property
    def comparison_summary(self) -> list[dict[str, Any]]:
        return self._comparison_data

    def load_comparison(self) -> None:
        """Compute the most recent interval usage for every configured provider.

        - CREDITS providers (e.g. Codex): percentage-points difference
          (cur.usage_percent − prev.usage_percent), shown as e.g. "10%".
        - BALANCE providers (e.g. DeepSeek): money spent
          (prev.balance − cur.balance), shown as currency.
        """
        self._comparison_data = []
        configs = self._commands.list_providers()
        for cfg in configs:
            samples = self._commands.get_usage_history(cfg.id)
            samples = sorted(samples, key=lambda s: s.timestamp)
            if len(samples) < 2:
                continue
            prev, cur = samples[-2], samples[-1]

            kind = cur.metric_kind
            currency = cur.currency

            usage = interval_usage(prev, cur)
            if usage is None or usage <= 0:
                continue
            unit = usage_unit_label(kind, currency, is_percentage=cur.is_percentage)
            decimals = (
                self._commands.settings.decimal_places
                if kind in (MetricKind.BALANCE, MetricKind.BUDGET, MetricKind.COST)
                else 0
            )
            if kind == MetricKind.CREDITS or cur.is_percentage:
                unit = "%"
                formatted = f"{usage:.1f}"
            elif kind in (MetricKind.BALANCE, MetricKind.BUDGET, MetricKind.COST):
                formatted = format_money(usage, currency, decimals)
            elif kind == MetricKind.USAGE:
                formatted = format_int(int(usage))
            else:
                formatted = f"{usage:.{decimals}f}"

            self._comparison_data.append({
                "provider_id": cfg.id,
                "display_name": cfg.display_name,
                "value": usage,
                "formatted": formatted,
                "unit": unit,
                "metric_kind": kind,
                "currency": currency,
            })

        self.data_changed.emit()

    # -- computation -----------------------------------------------------
    def _reload_current(self) -> None:
        if self._monthly_mode:
            if self._month is None:
                months = self.available_months()
                self._month = months[0] if months else None
            self._compute_monthly()
        else:
            self.reload()

    def reload(self) -> None:
        if self._monthly_mode:
            self._compute_monthly()
            return
        self._samples = []
        self._value_series = []
        self._usage_series = []
        self._summary = {}
        self._unit = ""
        if self._provider_id is None:
            self.data_changed.emit()
            return

        samples = self._commands.get_usage_history(self._provider_id, self._since)
        if self._until is not None:
            samples = [s for s in samples if s.timestamp <= self._until]
        samples = sorted(samples, key=lambda s: s.timestamp)
        self._samples = samples

        if samples:
            kind = samples[0].metric_kind
            currency = samples[0].currency
            is_pct = samples[0].is_percentage
            self._unit = usage_unit_label(kind, currency, is_percentage=is_pct)
            self._usage_unit = "%" if (kind == MetricKind.CREDITS or is_pct) else self._unit
            self._decimals = (
                self._commands.settings.decimal_places
                if kind in (MetricKind.BALANCE, MetricKind.BUDGET, MetricKind.COST)
                else 0
            )

            self._value_series = [(s.timestamp, s.value) for s in samples]

            # For USAGE providers that track percentage (Codex), skip samples
            # without usage_percent — mixing them with percentage-based samples
            # yields huge negative deltas clamped to zero. For other metric
            # kinds (BALANCE, BUDGET, COST, CREDITS), usage_percent is not
            # expected, so use all samples.
            if kind == MetricKind.USAGE and is_pct:
                calc_samples = [s for s in samples if s.usage_percent is not None]
            else:
                calc_samples = samples
            self._usage_series = [
                (calc_samples[i].timestamp, interval_usage(calc_samples[i - 1], calc_samples[i]))
                for i in range(1, len(calc_samples))
            ]

            total = period_usage(calc_samples) if len(calc_samples) >= 2 else period_usage(samples)
            first, last = samples[0], samples[-1]
            span_seconds = (last.timestamp - first.timestamp).total_seconds()
            intervals = max(len(samples) - 1, 1)
            avg = (total / Decimal(intervals)) if total is not None else None
            self._summary = {
                "count": len(samples),
                "first_time": short_datetime(first.timestamp),
                "last_time": short_datetime(last.timestamp),
                "span": _human_duration(span_seconds),
                "total_usage": total,
                "avg_per_refresh": avg,
                "first_value": first.value,
                "last_value": last.value,
                "metric_kind": kind,
                "currency": currency,
            }

        self.data_changed.emit()

    def _compute_monthly(self) -> None:
        self._daily_series = []
        self._monthly_total = Decimal("0")
        self._summary = {}
        if self._provider_id is None or self._month is None:
            self.data_changed.emit()
            return
        year, month = self._month
        samples = self._commands.get_usage_history(self._provider_id)
        self._samples = samples  # so formatters can read metric_kind / currency
        # Same filtering rationale as reload(): only filter for percentage-based
        # USAGE providers (Codex); other kinds use all samples.
        kind = samples[0].metric_kind if samples else None
        is_pct = samples[0].is_percentage if samples else False
        if kind == MetricKind.USAGE and is_pct:
            calc_samples = [s for s in samples if s.usage_percent is not None]
        else:
            calc_samples = samples
        daily = daily_usage(calc_samples, year=year, month=month)
        self._daily_series = [(d + 1, v) for d, v in enumerate(daily)]
        total = sum(daily, Decimal("0"))
        self._monthly_total = total
        kind = samples[0].metric_kind if samples else None
        currency = samples[0].currency if samples else None
        if kind is not None:
            is_pct = samples[0].is_percentage if samples else False
            self._unit = usage_unit_label(kind, currency, is_percentage=is_pct)
            self._usage_unit = "%" if (kind == MetricKind.CREDITS or is_pct) else self._unit
            self._decimals = (
                self._commands.settings.decimal_places
                if kind in (MetricKind.BALANCE, MetricKind.BUDGET, MetricKind.COST)
                else 0
            )
        self._summary = {
            "month": f"{year}-{month:02d}",
            "total_usage": total,
            "days_with_usage": sum(1 for v in daily if v != 0),
            "metric_kind": kind,
            "currency": currency,
        }
        self.data_changed.emit()


def _human_duration(seconds: float) -> str:
    if seconds < 60:
        return f"{int(seconds)} 秒"
    if seconds < 3600:
        return f"{int(seconds // 60)} 分钟"
    if seconds < 86400:
        return f"{seconds / 3600:.1f} 小时"
    return f"{seconds / 86400:.1f} 天"
