"""DeepSeek provider (spec §3.1).

GET https://api.deepseek.com/user/balance
Authorization: Bearer {API_KEY}
Shows real account balance; does NOT convert balance to tokens.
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

DEFAULT_BASE = "https://api.deepseek.com"


class DeepSeekProvider(BaseProvider):
    provider_type = ProviderType.DEEPSEEK

    def __init__(self, http_client: HttpClient, secret_store: SecretResolver) -> None:
        super().__init__(http_client, secret_store)

    async def test_connection(self, config: ProviderConfig) -> ConnectionResult:
        try:
            await self._fetch(config)
            return ConnectionResult(ConnectionStatus.SUCCESS, "连接成功")
        except Exception as exc:  # noqa: BLE001
            return self._connection_result(exc)

    async def get_snapshot(
        self, config: ProviderConfig, period_start: datetime, period_end: datetime
    ) -> ProviderSnapshot:
        try:
            data = await self._fetch(config)
        except Exception as exc:  # noqa: BLE001
            return self._error_snapshot(config, MetricKind.BALANCE, exc)

        return self._build(config, data)

    async def _fetch(self, config: ProviderConfig) -> dict[str, Any]:
        secret = self._require_secret(config)
        base = self._base_url(config, DEFAULT_BASE)
        headers = {"Authorization": f"Bearer {secret}"}
        return await self._http.get_json(f"{base}/user/balance", headers=headers)  # type: ignore[no-any-return]

    def _build(self, config: ProviderConfig, data: dict[str, Any]) -> ProviderSnapshot:
        infos = data.get("balance_infos") or []
        if not infos:
            return ProviderSnapshot(
                provider_id=config.id,
                display_name=config.display_name,
                state=ProviderState.PARTIAL,  # noqa: F821
                metric_kind=MetricKind.BALANCE,
                error_message="响应缺少余额信息",
                updated_at=datetime.now(),
            )
        # Use the first currency bucket; sum totals if multiple exist.
        currency = infos[0].get("currency")
        total = sum(self._decimal(i.get("total_balance")) or Decimal("0") for i in infos)
        granted = sum(self._decimal(i.get("granted_balance")) or Decimal("0") for i in infos)
        topped = sum(self._decimal(i.get("topped_up_balance")) or Decimal("0") for i in infos)
        is_available = bool(data.get("is_available", True))

        state = ProviderState.AVAILABLE if is_available else ProviderState.PARTIAL  # noqa: F821
        summary = f"充值 {topped:.2f} · 赠送 {granted:.2f}"
        return ProviderSnapshot(
            provider_id=config.id,
            display_name=config.display_name,
            state=state,
            metric_kind=MetricKind.BALANCE,
            balance=Decimal(total),
            currency=currency,
            summary=summary,
            error_message=None if is_available else "账户当前不可用",
            updated_at=datetime.now(),
        )
