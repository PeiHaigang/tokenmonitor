"""Qoder Credits provider (spec §3.5).

Only the Teams/Enterprise official OpenAPI (https://api.qoder.com) is a formal
automatic source. Personal accounts use a manual mode (no web scraping, no
cookie/localstorage/CLI token reading).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from ai_token_monitor.domain.calculations import calculate_quota_remaining
from ai_token_monitor.domain.config import ProviderConfig
from ai_token_monitor.domain.enums import ConnectionStatus, MetricKind, ProviderState, ProviderType
from ai_token_monitor.domain.errors import (
    NotConfiguredError,
    ResponseFormatError,
)
from ai_token_monitor.domain.models import ConnectionResult, ProviderSnapshot
from ai_token_monitor.domain.protocols import SecretResolver
from ai_token_monitor.infrastructure.http_client import HttpClient
from ai_token_monitor.infrastructure.providers.base import BaseProvider

DEFAULT_BASE = "https://api.qoder.com"
PERSONAL_USAGE_URL = "https://qoder.com.cn/account/usage"


# --------------------------------------------------------------------------
# Qoder OpenAPI data structures
# --------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class QoderQuotaSummary:
    used_value: Decimal
    limit_value: Decimal
    unit: str


@dataclass(frozen=True, slots=True)
class QoderMemberQuota:
    plan_quota: QoderQuotaSummary | None
    resource_package_quota: QoderQuotaSummary | None
    total_quota: QoderQuotaSummary | None
    shared_quota: QoderQuotaSummary | None
    last_reset_at: datetime | None
    next_reset_at: datetime | None
    status: str | None


@dataclass(frozen=True, slots=True)
class QoderUsageEvent:
    timestamp: datetime | None
    user_id: str | None
    user_email: str | None
    source: str | None
    operation: str | None
    model_tier: str | None
    credits: Decimal
    cost: Decimal | None


@dataclass(frozen=True, slots=True)
class QoderUsageSummary:
    group_by: str
    rows: list[dict[str, Any]]


def _parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    text = str(value)
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _parse_summary(node: Any) -> QoderQuotaSummary | None:
    if not isinstance(node, dict):
        return None
    inner = node.get("quotaSummary", node)
    if not isinstance(inner, dict):
        return None
    used = inner.get("usedValue")
    limit = inner.get("limitValue")
    unit = inner.get("unit")
    if used is None or limit is None:
        return None
    return QoderQuotaSummary(
        used_value=Decimal(str(used)),
        limit_value=Decimal(str(limit)),
        unit=str(unit or ""),
    )


class QoderTeamsClient:
    """Thin async client for the Qoder Teams/Enterprise OpenAPI (spec §3.5.4-5)."""

    def __init__(self, http_client: HttpClient, secret: str, base_url: str = DEFAULT_BASE) -> None:
        self._http = http_client
        self._secret = secret
        self._base = base_url.rstrip("/")

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._secret}"}

    async def get_member_quota(
        self, organization_id: str, member_id: str
    ) -> QoderMemberQuota:
        url = (
            f"{self._base}/v1/organizations/{organization_id}"
            f"/members/{member_id}/quota"
        )
        data = await self._http.get_json(url, headers=self._headers())
        return QoderMemberQuota(
            plan_quota=_parse_summary(data.get("planQuota")),
            resource_package_quota=_parse_summary(data.get("resourcePackageQuota")),
            total_quota=_parse_summary(data.get("totalQuota")),
            shared_quota=_parse_summary(data.get("sharedQuota")),
            last_reset_at=_parse_dt(data.get("lastResetAt")),
            next_reset_at=_parse_dt(data.get("nextResetAt")),
            status=data.get("status"),
        )

    async def get_usage_events(
        self,
        organization_id: str,
        member_id: str,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[QoderUsageEvent]:
        url = (
            f"{self._base}/v1/organizations/{organization_id}"
            f"/members/{member_id}/usage-events"
        )
        events: list[QoderUsageEvent] = []
        params: dict[str, Any] = {}
        if start is not None:
            params["start_time"] = int(start.timestamp())
        if end is not None:
            params["end_time"] = int(end.timestamp())
        next_token: str | None = None
        while True:
            if next_token:
                params["nextToken"] = next_token
            data = await self._http.get_json(url, headers=self._headers(), params=params)
            for item in data.get("data", []) if isinstance(data, dict) else []:
                credits = item.get("credits")
                credits = Decimal(str(credits)) if credits is not None else Decimal("0")
                cost = item.get("cost")
                cost = Decimal(str(cost)) if cost is not None else None
                events.append(
                    QoderUsageEvent(
                        timestamp=_parse_dt(item.get("timestamp")),
                        user_id=item.get("userId"),
                        user_email=item.get("userEmail"),
                        source=item.get("source"),
                        operation=item.get("operation"),
                        model_tier=item.get("modelTier"),
                        credits=credits,
                        cost=cost,
                    )
                )
            next_token = data.get("nextToken") if isinstance(data, dict) else None
            if not next_token:
                break
        return events

    async def get_usage_summary(
        self,
        organization_id: str,
        member_id: str,
        start: datetime,
        end: datetime,
        group_by: str,
    ) -> QoderUsageSummary:
        url = (
            f"{self._base}/v1/organizations/{organization_id}"
            f"/members/{member_id}/usage-summary"
        )
        params = {
            "start_time": int(start.timestamp()),
            "end_time": int(end.timestamp()),
            "group_by": group_by,
        }
        data = await self._http.get_json(url, headers=self._headers(), params=params)
        rows = data.get("data", []) if isinstance(data, dict) else []
        return QoderUsageSummary(group_by=group_by, rows=rows)


class QoderCreditsProvider(BaseProvider):
    provider_type = ProviderType.QODER

    def __init__(self, http_client: HttpClient, secret_store: SecretResolver) -> None:
        super().__init__(http_client, secret_store)

    # -- connection test ------------------------------------------------
    async def test_connection(self, config: ProviderConfig) -> ConnectionResult:
        if (config.options or {}).get("account_mode") == "personal":
            if config.options.get("manual_credits_remaining") is not None:
                return ConnectionResult(ConnectionStatus.SUCCESS, "手动数据已记录")
            return ConnectionResult(
                ConnectionStatus.UNSUPPORTED, "官方个人用量 API 暂未开放"
            )
        try:
            client = self._build_client(config)
            org_id = config.organization_id or ""
            member_id = config.member_id or ""
            await client.get_member_quota(org_id, member_id)
            return ConnectionResult(ConnectionStatus.SUCCESS, "连接成功")
        except Exception as exc:  # noqa: BLE001
            return self._connection_result(exc)

    # -- snapshot -------------------------------------------------------
    async def get_snapshot(
        self, config: ProviderConfig, period_start: datetime, period_end: datetime
    ) -> ProviderSnapshot:
        options = config.options or {}
        if options.get("account_mode") == "personal":
            return self._personal_snapshot(config, options)

        if not config.organization_id or not config.member_id:
            return self._error_snapshot(
                config,
                MetricKind.CREDITS,
                NotConfiguredError("缺少 Organization ID 或 Member ID"),
            )
        try:
            client = self._build_client(config)
            quota = await client.get_member_quota(
                config.organization_id, config.member_id
            )
        except Exception as exc:  # noqa: BLE001
            return self._error_snapshot(config, MetricKind.CREDITS, exc)

        return self._build_from_quota(config, options, quota)

    # -- internals ------------------------------------------------------
    def _build_client(self, config: ProviderConfig) -> QoderTeamsClient:
        secret = self._require_secret(config)
        base = self._base_url(config, DEFAULT_BASE)
        return QoderTeamsClient(self._http, secret, base_url=base)

    def _personal_snapshot(
        self, config: ProviderConfig, options: dict[str, Any]
    ) -> ProviderSnapshot:
        plan_name = options.get("plan_name")
        raw_credits = options.get("manual_credits_remaining")
        if raw_credits is None:
            return ProviderSnapshot(
                provider_id=config.id,
                display_name=f"{config.display_name} · 个人账户",
                state=ProviderState.PARTIAL,
                metric_kind=MetricKind.UNAVAILABLE,
                plan_name=plan_name,
                error_message="官方个人用量 API 暂未开放",
                summary=PERSONAL_USAGE_URL,
                updated_at=datetime.now(),
            )
        try:
            credits = Decimal(str(raw_credits))
        except Exception as exc:  # noqa: BLE001
            return self._error_snapshot(config, MetricKind.CREDITS, ResponseFormatError(str(exc)))

        updated = _parse_dt(options.get("manual_updated_at"))
        time_label = updated.strftime("%H:%M") if updated else "—"
        return ProviderSnapshot(
            provider_id=config.id,
            display_name=f"{config.display_name} · 个人账户",
            state=ProviderState.AVAILABLE,
            metric_kind=MetricKind.CREDITS,
            credits_remaining=credits,
            plan_name=plan_name,
            summary=f"手动更新 · {time_label}",
            updated_at=updated or datetime.now(),
        )

    def _build_from_quota(
        self,
        config: ProviderConfig,
        options: dict[str, Any],
        quota: QoderMemberQuota,
    ) -> ProviderSnapshot:
        total = quota.total_quota
        if total is None:
            return ProviderSnapshot(
                provider_id=config.id,
                display_name=config.display_name,
                state=ProviderState.PARTIAL,
                metric_kind=MetricKind.CREDITS,
                error_message="响应缺少 totalQuota",
                plan_name=options.get("plan_name"),
                reset_at=quota.next_reset_at,
                updated_at=datetime.now(),
            )
        if total.unit and total.unit.lower() != "credits":
            return ProviderSnapshot(
                provider_id=config.id,
                display_name=config.display_name,
                state=ProviderState.PARTIAL,
                metric_kind=MetricKind.CREDITS,
                error_message=f"未知单位: {total.unit}",
                plan_name=options.get("plan_name"),
                reset_at=quota.next_reset_at,
                updated_at=datetime.now(),
            )

        limit = total.limit_value
        used = total.used_value
        remaining, percent = calculate_quota_remaining(limit, used)

        windows = []
        if quota.plan_quota is not None:
            r, p = calculate_quota_remaining(
                quota.plan_quota.limit_value, quota.plan_quota.used_value
            )
            windows.append(
                self._window("plan", "Plan Credits", quota.plan_quota, r, p)
            )
        if quota.resource_package_quota is not None:
            r, p = calculate_quota_remaining(
                quota.resource_package_quota.limit_value,
                quota.resource_package_quota.used_value,
            )
            windows.append(
                self._window("addon", "Add-on", quota.resource_package_quota, r, p)
            )
        if quota.shared_quota is not None:
            r, p = calculate_quota_remaining(
                quota.shared_quota.limit_value, quota.shared_quota.used_value
            )
            windows.append(
                self._window("shared", "共享额度", quota.shared_quota, r, p)
            )

        if quota.status == "restricted":
            return ProviderSnapshot(
                provider_id=config.id,
                display_name=config.display_name,
                state=ProviderState.ERROR,
                metric_kind=MetricKind.CREDITS,
                credits_limit=limit,
                credits_used=used,
                credits_remaining=remaining,
                quota_windows=tuple(windows),
                plan_name=options.get("plan_name"),
                reset_at=quota.next_reset_at,
                error_message="额度受限",
                updated_at=datetime.now(),
            )

        return ProviderSnapshot(
            provider_id=config.id,
            display_name=config.display_name,
            state=ProviderState.AVAILABLE,
            metric_kind=MetricKind.CREDITS,
            credits_limit=limit,
            credits_used=used,
            credits_remaining=remaining,
            quota_windows=tuple(windows),
            plan_name=options.get("plan_name"),
            reset_at=quota.next_reset_at,
            usage_percent=percent,
            updated_at=datetime.now(),
        )

    @staticmethod
    def _window(
        wid: str,
        name: str,
        summary: QoderQuotaSummary,
        remaining: Decimal | None,
        percent: float | None,
    ) -> QuotaWindow:  # type: ignore[name-defined]  # noqa: F821
        from ai_token_monitor.domain.models import QuotaWindow

        return QuotaWindow(
            window_id=wid,
            display_name=name,
            limit=summary.limit_value,
            used=summary.used_value,
            remaining=remaining,
            usage_percent=percent,
            reset_at=None,
        )
