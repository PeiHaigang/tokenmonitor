"""Per-card view model (spec §7, §13). Computes all display strings."""

from __future__ import annotations

from contextlib import suppress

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
        if self._is_codex():
            # Codex：主指标为 Token 用量；若用量接口不可用，回退展示限流百分比
            if s.total_tokens is not None:
                return f"累计 {format_int(s.total_tokens)} Tokens"
            if s.usage_percent is not None:
                return f"限流 {s.usage_percent:.0f}%"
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
        """Return the *remaining* progress percent (0-100), or -1 to hide.

        UI 约定：进度条和百分比始终显示「剩余」语义。
        - 套餐/额度 (CREDITS) → 剩余百分比
        - 用量 (USAGE) → 剩余百分比
        - 预算 (BUDGET) → 剩余预算百分比
        """
        s = self.snapshot
        # 优先：从 quota_windows 取剩余（更精确）
        for w in s.quota_windows:
            if w.remaining is not None:
                try:
                    return max(0, min(100, int(float(w.remaining))))
                except (ValueError, TypeError):
                    continue
            if w.usage_percent is not None:
                return max(0, min(100, int(100 - w.usage_percent)))
            if (
                w.limit is not None
                and w.used is not None
                and float(w.limit) > 0
            ):
                try:
                    used = float(w.used)
                    limit = float(w.limit)
                    return max(0, min(100, int((limit - used) / limit * 100)))
                except (ValueError, TypeError, ArithmeticError):
                    continue
        # Fallback：snapshot.usage_percent
        if s.usage_percent is not None:
            return max(0, min(100, int(100 - s.usage_percent)))
        # 预算
        budget = s.budget
        budget_ok = (
            s.metric_kind == MetricKind.BUDGET and budget is not None and budget > 0
        )
        if budget_ok:
            assert budget is not None
            if s.remaining_budget is not None:
                try:
                    return max(
                        0,
                        min(100, int(float(s.remaining_budget / budget * 100))),
                    )
                except (ValueError, TypeError, ArithmeticError):
                    pass
            if s.period_cost is not None:
                try:
                    rem = budget - s.period_cost
                    return max(0, min(100, int(float(rem / budget * 100))))
                except (ValueError, TypeError, ArithmeticError):
                    pass
        # 余额型 + 月度预算：用余额占预算比例作为剩余百分比
        if (
            s.metric_kind == MetricKind.BALANCE
            and self.config.monthly_budget is not None
            and self.config.monthly_budget > 0
            and s.balance is not None
        ):
            try:
                pct = int(float(s.balance / self.config.monthly_budget * 100))
                return max(0, min(100, pct))
            except (ValueError, TypeError, ArithmeticError):
                pass
        return -1  # hidden

    def quota_rows(self) -> list[tuple[str, str, int]]:
        rows = []
        for w in self.snapshot.quota_windows:
            # 进度条展示剩余比例（与 progress() 保持一致语义）
            pct = self._quota_remaining_percent(w)
            if self._is_codex():
                text = self._format_codex_quota_text(w)
            else:
                used = format_credits(w.used)
                limit = format_credits(w.limit)
                text = f"{used} / {limit}"
            rows.append((w.display_name, text, max(0, min(100, int(pct or 0)))))
        return rows

    @staticmethod
    def _quota_remaining_percent(w: QuotaWindow) -> float | None:
        """Return remaining percent (0-100) of a single QuotaWindow, or None."""
        if w.remaining is not None:
            try:
                return float(w.remaining)
            except (ValueError, TypeError):
                pass
        if w.usage_percent is not None:
            return max(0.0, 100.0 - float(w.usage_percent))
        if w.limit is not None and w.used is not None and float(w.limit) > 0:
            try:
                used = float(w.used)
                limit = float(w.limit)
                return max(0.0, (limit - used) / limit * 100)
            except (ValueError, TypeError, ArithmeticError):
                return None
        return None

    def remaining_percent_text(self) -> str:
        """紧凑版专用：返回当前主套餐窗口的「剩余 X.X%」文本。

        不显示 token 数字，符合 status_bar 紧凑布局的诉求。
        """
        s = self.snapshot
        if s.state in (ProviderState.NOT_CONFIGURED, ProviderState.LOADING):
            return "—"
        # 优先：quota_windows[0]
        for w in s.quota_windows:
            pct = self._quota_remaining_percent(w)
            if pct is not None:
                return f"剩余 {pct:.1f}%"
        # Fallback：snapshot.usage_percent
        if s.usage_percent is not None:
            return f"剩余 {100 - s.usage_percent:.1f}%"
        # 预算
        if (
            s.metric_kind == MetricKind.BUDGET
            and s.budget is not None
            and s.budget > 0
        ):
            if s.remaining_budget is not None:
                try:
                    return (
                        f"剩余 {float(s.remaining_budget / s.budget * 100):.1f}%"
                    )
                except (ValueError, TypeError, ArithmeticError):
                    pass
            if s.period_cost is not None:
                try:
                    rem = s.budget - s.period_cost
                    return f"剩余 {float(rem / s.budget * 100):.1f}%"
                except (ValueError, TypeError, ArithmeticError):
                    pass
        # 余额型 + 月度预算
        if (
            s.metric_kind == MetricKind.BALANCE
            and self.config.monthly_budget is not None
            and self.config.monthly_budget > 0
            and s.balance is not None
        ):
            try:
                return f"剩余 {float(s.balance / self.config.monthly_budget * 100):.1f}%"
            except (ValueError, TypeError, ArithmeticError):
                pass
        return "—"

    def compact_value_text(self) -> str:
        """紧凑状态栏专用：返回要在 _value 显示的字符串。

        BALANCE 类型 + 月度预算时：只显示余额（如 "¥15.00"），
        百分比由进度条直观表示，避免文字过长导致叠压。
        其他情况：纯百分比（如 "86%"）或 "—"。
        """
        s = self.snapshot
        pct = self.progress()

        # BALANCE + 月度预算：只显示余额，百分比交给进度条
        if (
            s.metric_kind == MetricKind.BALANCE
            and self.config.monthly_budget is not None
            and self.config.monthly_budget > 0
        ):
            return format_money(s.balance, s.currency, self.decimal_places)

        if pct >= 0:
            return f"{pct}%"
        return "—"

    def _format_codex_quota_text(self, w: QuotaWindow) -> str:
        """Format Codex quota row: 剩余 Y% — 重置..."""
        parts: list[str] = []
        if w.remaining is not None:
            with suppress(ValueError, TypeError):
                parts.append(f"剩余 {float(w.remaining):.1f}%")
        elif w.usage_percent is not None:
            parts.append(f"剩余 {100 - w.usage_percent:.1f}%")
        if w.reset_at is not None:
            parts.append(f"重置 {short_time(w.reset_at)}")
        if not parts and w.used is not None:
            with suppress(ValueError, TypeError):
                return f"已用 {float(w.used):.1f}%"
        return " — ".join(parts) if parts else "—"

    def _is_codex(self) -> bool:
        return self.config.provider_type == ProviderType.CODEX.value

    def error_text(self) -> str:
        return self.snapshot.error_message or ""

    def updated_text(self) -> str:
        return f"更新 {short_time(self.snapshot.updated_at)}"
