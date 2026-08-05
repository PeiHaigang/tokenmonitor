"""OpenAI provider (spec §3.3).

Uses the Organization Usage API (completions) and Costs API. Requires an
admin/management key; a normal project key yields 401/403 -> permission message.
Never describes usage as recharge balance.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from ai_token_monitor.domain.calculations import calculate_remaining_budget
from ai_token_monitor.domain.config import ProviderConfig
from ai_token_monitor.domain.enums import ConnectionStatus, MetricKind, ProviderState, ProviderType
from ai_token_monitor.domain.errors import PermissionDeniedError, UnauthorizedError
from ai_token_monitor.domain.models import ConnectionResult, ProviderSnapshot
from ai_token_monitor.domain.protocols import SecretResolver
from ai_token_monitor.infrastructure.http_client import HttpClient
from ai_token_monitor.infrastructure.providers.base import BaseProvider

DEFAULT_BASE = "https://api.openai.com"


class OpenAIProvider(BaseProvider):
    provider_type = ProviderType.OPENAI

    def __init__(self, http_client: HttpClient, secret_store: SecretResolver) -> None:
        super().__init__(http_client, secret_store)

    async def test_connection(self, config: ProviderConfig) -> ConnectionResult:
        try:
            await self._fetch_usage(config, period_start=datetime.now(), period_end=datetime.now())
        except Exception as exc:  # noqa: BLE001
            return self._connection_result(exc)
        return ConnectionResult(ConnectionStatus.SUCCESS, "连接成功")

    async def get_snapshot(
        self, config: ProviderConfig, period_start: datetime, period_end: datetime
    ) -> ProviderSnapshot:
        try:
            usage = await self._fetch_usage(config, period_start, period_end)
            costs = await self._fetch_costs(config, period_start, period_end)
        except (UnauthorizedError, PermissionDeniedError) as exc:
            return self._error_snapshot(config, MetricKind.BUDGET, exc)
        except Exception as exc:  # noqa: BLE001
            return self._error_snapshot(config, MetricKind.BUDGET, exc)

        input_tokens = usage.get("input_tokens", 0)
        output_tokens = usage.get("output_tokens", 0)
        total_tokens = input_tokens + output_tokens
        cost = costs.get("amount")

        budget = config.monthly_budget
        remaining_budget, used_percent = calculate_remaining_budget(budget, cost)

        if budget is not None and cost is not None:
            metric = MetricKind.BUDGET
        elif total_tokens > 0 or cost is not None:
            metric = MetricKind.MIXED
        else:
            metric = MetricKind.USAGE

        return ProviderSnapshot(
            provider_id=config.id,
            display_name=config.display_name,
            state=ProviderState.AVAILABLE,
            metric_kind=metric,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            period_cost=cost,
            budget=budget,
            remaining_budget=remaining_budget,
            usage_percent=used_percent,
            currency=config.currency or (costs.get("currency") if costs else None),
            updated_at=datetime.now(),
        )

    async def _fetch_usage(
        self, config: ProviderConfig, period_start: datetime, period_end: datetime
    ) -> dict[str, Any]:
        secret = self._require_secret(config)
        base = self._base_url(config, DEFAULT_BASE)
        params = {
            "start_time": int(period_start.timestamp()),
            "end_time": int(period_end.timestamp()),
            "bucket_width": "1d",
        }
        headers = {"Authorization": f"Bearer {secret}"}
        if config.organization_id:
            headers["OpenAI-Organization"] = config.organization_id
        data = await self._http.get_json(
            f"{base}/v1/organization/usage/completions", headers=headers, params=params
        )
        return self._aggregate_usage(data)

    async def _fetch_costs(
        self, config: ProviderConfig, period_start: datetime, period_end: datetime
    ) -> dict[str, Any]:
        secret = self._require_secret(config)
        base = self._base_url(config, DEFAULT_BASE)
        params = {
            "start_time": int(period_start.timestamp()),
            "end_time": int(period_end.timestamp()),
            "bucket_width": "1d",
        }
        headers = {"Authorization": f"Bearer {secret}"}
        if config.organization_id:
            headers["OpenAI-Organization"] = config.organization_id
        data = await self._http.get_json(
            f"{base}/v1/organization/costs", headers=headers, params=params
        )
        return self._aggregate_costs(data)

    @staticmethod
    def _aggregate_usage(data: dict[str, Any]) -> dict[str, Any]:
        input_tokens = 0
        output_tokens = 0
        for bucket in data.get("data", []) if isinstance(data, dict) else []:
            for result in bucket.get("results", []):
                input_tokens += int(result.get("input_tokens", 0) or 0)
                output_tokens += int(result.get("output_tokens", 0) or 0)
        return {"input_tokens": input_tokens, "output_tokens": output_tokens}

    @staticmethod
    def _aggregate_costs(data: dict[str, Any]) -> dict[str, Any]:
        amount = Decimal("0")
        currency: str | None = None
        for item in data.get("data", []) if isinstance(data, dict) else []:
            value = (item.get("amount") or {}).get("value")
            if value is not None:
                try:
                    amount += Decimal(str(value))
                    currency = (item.get("amount") or {}).get("currency", currency)
                except Exception:  # noqa: BLE001
                    continue
        return {"amount": amount, "currency": currency}
