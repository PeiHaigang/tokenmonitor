"""SiliconFlow provider (spec §3.2).

GET https://api.siliconflow.cn/v1/user/info
Authorization: Bearer {API_KEY}

Tolerant parsing: missing non-critical fields (name/email/image) must NOT fail
the request. Tries several candidate balance field names, at root or under ``data``.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from ai_token_monitor.domain.config import ProviderConfig
from ai_token_monitor.domain.enums import ConnectionStatus, MetricKind, ProviderState, ProviderType
from ai_token_monitor.domain.models import ConnectionResult, ProviderSnapshot
from ai_token_monitor.domain.protocols import SecretResolver
from ai_token_monitor.infrastructure.http_client import HttpClient
from ai_token_monitor.infrastructure.providers.base import BaseProvider

DEFAULT_BASE = "https://api.siliconflow.cn"

_BALANCE_CANDIDATES = (
    "balance",
    "totalBalance",
    "total_balance",
    "chargeBalance",
    "charge_balance",
)


class SiliconFlowProvider(BaseProvider):
    provider_type = ProviderType.SILICONFLOW

    def __init__(self, http_client: HttpClient, secret_store: SecretResolver) -> None:
        super().__init__(http_client, secret_store)

    async def test_connection(self, config: ProviderConfig) -> ConnectionResult:
        try:
            data = await self._fetch(config)
        except Exception as exc:  # noqa: BLE001
            return self._connection_result(exc)
        if self._extract_balance(data) is None:
            return ConnectionResult(
                ConnectionStatus.FORMAT_ERROR, "已连接，暂无法解析余额"
            )
        return ConnectionResult(ConnectionStatus.SUCCESS, "连接成功")

    async def get_snapshot(
        self, config: ProviderConfig, period_start: datetime, period_end: datetime
    ) -> ProviderSnapshot:
        try:
            data = await self._fetch(config)
        except Exception as exc:  # noqa: BLE001
            return self._error_snapshot(config, MetricKind.BALANCE, exc)

        balance = self._extract_balance(data)
        if balance is None:
            return ProviderSnapshot(
                provider_id=config.id,
                display_name=config.display_name,
                state=ProviderState.PARTIAL,
                metric_kind=MetricKind.BALANCE,
                error_message="已连接，暂无法解析余额",
                updated_at=datetime.now(),
            )
        return ProviderSnapshot(
            provider_id=config.id,
            display_name=config.display_name,
            state=ProviderState.AVAILABLE,
            metric_kind=MetricKind.BALANCE,
            balance=balance,
            currency=config.currency or "¥",
            updated_at=datetime.now(),
        )

    async def _fetch(self, config: ProviderConfig) -> dict[str, Any]:
        secret = self._require_secret(config)
        base = self._base_url(config, DEFAULT_BASE)
        headers = {"Authorization": f"Bearer {secret}"}
        return await self._http.get_json(f"{base}/v1/user/info", headers=headers)  # type: ignore[no-any-return]

    def _extract_balance(self, data: dict[str, Any]) -> Decimal | None:
        if not isinstance(data, dict):
            return None
        node = data
        if isinstance(data.get("data"), dict):
            node = data["data"]
        for key in _BALANCE_CANDIDATES:
            value = node.get(key)
            if value is None and key in data:
                value = data.get(key)
            if value is not None:
                try:
                    return Decimal(str(value))
                except Exception:  # noqa: BLE001
                    continue
        return None
