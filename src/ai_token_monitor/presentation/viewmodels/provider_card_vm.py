"""Per-card view model (spec §7, §13). Computes all display strings."""

from __future__ import annotations

from ai_token_monitor.domain.config import ProviderConfig
from ai_token_monitor.domain.enums import MetricKind, ProviderState, ProviderType
from ai_token_monitor.domain.models import ProviderSnapshot, QuotaWindow
from ai_token_monitor.presentation.formatting import (
    format_credits,
    format_int,
    format_money,
    short_time,
)

_STATE_LABELS = {
    ProviderState.NOT_CONFIGURED: ("未配置", "#9aa3b5"),
    ProviderState.LOADING: ("加载中", "#7fa8ff"),
    ProviderState.AVAILABLE: ("正常", "#6fdc8c"),
    ProviderState.PARTIAL: ("部分可用", "#ffd166"),
    ProviderState.UNAUTHORIZED: ("认证失败", "#ff7a7a"),
    ProviderState.RATE_LIMITED: ("限流", "#ff9a4d"),
    ProviderState.OFFLINE: ("离线", "#ff7a7a"),
    ProviderState.ERROR: ("错误", "#ff7a7a"),
}

_METRIC_LABELS = {
    MetricKind.BALANCE: "可用余额",
    MetricKind.CREDITS: "剩余额度",
    MetricKind.USAGE: "Tokens",
    MetricKind.COST: "花费",
    MetricKind.BUDGET: "剩余预算",
    MetricKind.MIXED: "用量",
    MetricKind.UNAVAILABLE: "—",
}


class ProviderCardViewModel:
    def __init__(
        self,
        config: ProviderConfig,
        snapshot: ProviderSnapshot | None = None,
        decimal_places: int = 2,
    ) -> None:
        self.config = config
        self.snapshot = snapshot or self._placeholder()
        self.decimal_places = decimal_places

    def _placeholder(self) -> ProviderSnapshot:
        return ProviderSnapshot(
            provider_id=self.config.id,
            display_name=self.config.display_name,
            state=ProviderState.NOT_CONFIGURED,
            metric_kind=MetricKind.UNAVAILABLE,
            error_message="尚未刷新" if self.config.enabled else "已禁用",
        )

    # -- identity -------------------------------------------------------
    @property
    def provider_id(self) -> str:
        return self.config.id

    @property
    def is_qoder_personal_no_data(self) -> bool:
        return (
            self.config.provider_type == ProviderType.QODER.value
            and self.snapshot.state in (ProviderState.PARTIAL,)
            and (self.config.options or {}).get("account_mode") == "personal"
            and self.config.options.get("manual_credits_remaining") is None
        )

    # -- status ---------------------------------------------------------
    def status_label(self) -> str:
        return _STATE_LABELS.get(self.snapshot.state, ("未知", "#9aa3b5"))[0]

    def status_color(self) -> str:
        return _STATE_LABELS.get(self.snapshot.state, ("未知", "#9aa3b5"))[1]

    # -- primary metric -------------------------------------------------
    def primary_label(self) -> str:
        return _METRIC_LABELS.get(self.snapshot.metric_kind, "—")

    def primary_text(self) -> str:
        s = self.snapshot
        if s.state == ProviderState.NOT_CONFIGURED:
            return "—"
        if s.metric_kind in (MetricKind.BALANCE,):
            return format_money(s.balance, s.currency, self.decimal_places)
        if s.metric_kind == MetricKind.CREDITS:
            # Codex: show total_tokens if available (usage metrics are shown
            # in quota_rows), otherwise show credits
            if self._is_codex() and s.total_tokens is not None:
                return f"累计 {format_int(s.total_tokens)} Tokens"
            return format_credits(s.credits_remaining, self.decimal_places)
        if s.metric_kind == MetricKind.BUDGET:
            if s.remaining_budget is not None:
                return format_money(s.remaining_budget, s.currency, self.decimal_places)
            if s.budget is not None:
                return format_money(s.budget, s.currency, self.decimal_places)
            return "—"
        if s.metric_kind in (MetricKind.USAGE, MetricKind.MIXED) and s.total_tokens is not None:
            return format_int(s.total_tokens)
        if s.metric_kind in (MetricKind.USAGE, MetricKind.MIXED) and s.period_cost is not None:
            return format_money(s.period_cost, s.currency, self.decimal_places)
        if s.metric_kind == MetricKind.COST:
            return format_money(s.period_cost, s.currency, self.decimal_places)
        return "—"

    # -- secondary / progress ------------------------------------------
    def secondary_text(self) -> str:
        s = self.snapshot
        if s.metric_kind == MetricKind.BALANCE and s.summary:
            return s.summary
        if s.metric_kind == MetricKind.CREDITS:
            if s.credits_limit is not None:
                used = format_credits(s.credits_used)
                limit = format_credits(s.credits_limit)
                return f"{used} / {limit} Credits"
            # Codex: show plan name + email, or fall through to summary
            if self._is_codex() and s.plan_name:
                return s.plan_name
            return s.plan_name or "Credits"
        if s.metric_kind == MetricKind.BUDGET:
            if s.budget is not None and s.period_cost is not None:
                cost = format_money(s.period_cost, s.currency, self.decimal_places)
                budget = format_money(s.budget, s.currency, self.decimal_places)
                return f"已用 {cost} / 预算 {budget}"
            return s.plan_name or ""
        return s.summary or s.plan_name or ""

    def tokens_text(self) -> str:
        s = self.snapshot
        if s.input_tokens is None and s.output_tokens is None:
            return ""
        return f"↑{format_int(s.input_tokens)}  ↓{format_int(s.output_tokens)}"

    def progress(self) -> int:
        s = self.snapshot
        if s.usage_percent is not None:
            return max(0, min(100, int(s.usage_percent)))
        budget_ok = (
            s.metric_kind == MetricKind.BUDGET
            and s.budget is not None
            and s.period_cost is not None
            and s.budget > 0
        )
        if budget_ok:
            assert s.period_cost is not None
            assert s.budget is not None
            return max(0, min(100, int(float(s.period_cost / s.budget * 100))))
        return -1  # hidden

    def quota_rows(self) -> list[tuple[str, str, int]]:
        rows = []
        for w in self.snapshot.quota_windows:
            pct = w.usage_percent
            if pct is None and w.limit is not None and w.used is not None and w.limit > 0:
                assert w.used is not None
                assert w.limit is not None
                pct = float(w.used / w.limit * 100)

            if self._is_codex():
                text = self._format_codex_quota_text(w)
            else:
                used = format_credits(w.used)
                limit = format_credits(w.limit)
                text = f"{used} / {limit}"
            rows.append((w.display_name, text, max(0, min(100, int(pct or 0)))))
        return rows

    def _format_codex_quota_text(self, w: QuotaWindow) -> str:
        """Format Codex quota row: 已用 X% — 剩余 Y% — 重置..."""
        parts = []
        if w.usage_percent is not None:
            parts.append(f"已用 {w.usage_percent:.1f}%")
        if w.remaining is not None:
            parts.append(f"剩余 {w.remaining:.1f}%")
        if w.reset_at is not None:
            parts.append(f"重置 {short_time(w.reset_at)}")
        if not parts and w.used is not None:
            return f"{w.used:.1f}%"
        return " — ".join(parts) if parts else "—"

    def _is_codex(self) -> bool:
        return self.config.provider_type == ProviderType.CODEX.value

    def error_text(self) -> str:
        return self.snapshot.error_message or ""

    def updated_text(self) -> str:
        return f"更新 {short_time(self.snapshot.updated_at)}"
