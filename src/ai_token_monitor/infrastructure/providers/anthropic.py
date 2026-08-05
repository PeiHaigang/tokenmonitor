"""Anthropic provider (spec §3.4).

Uses the Admin API usage_report and cost_report. Requires an Admin API key
with organization management permission; a normal Claude key yields a clear
permission message. Never converts cost to official "remaining tokens".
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

DEFAULT_BASE = "https://api.anthropic.com"
DEFAULT_ANTHROPIC_VERSION = "2023-06-01"


class AnthropicProvider(BaseProvider):
    provider_type = ProviderType.ANTHROPIC

    def __init__(self, http_client: HttpClient, secret_store: SecretResolver) -> None:
        super().__init__(http_client, secret_store)

    async def test_connection(self, config: ProviderConfig) -> ConnectionResult:
        try:
            await self._fetch_usage(config)
        except Exception as exc:  # noqa: BLE001
            return self._connection_result(exc)
        return ConnectionResult(ConnectionStatus.SUCCESS, "连接成功")

    async def get_snapshot(
        self, config: ProviderConfig, period_start: datetime, period_end: datetime
    ) -> ProviderSnapshot:
        try:
            usage = await self._fetch_usage(config)
            costs = await self._fetch_costs(config)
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
            currency=config.currency or costs.get("currency"),
            updated_at=datetime.now(),
        )

    def _headers(self, config: ProviderConfig, secret: str) -> dict[str, str]:
        version = str(config.options.get("anthropic_version") or DEFAULT_ANTHROPIC_VERSION)
        return {
            "x-api-key": secret,
            "anthropic-version": version,
            "Content-Type": "application/json",
        }

    async def _fetch_usage(self, config: ProviderConfig) -> dict[str, Any]:
        secret = self._require_secret(config)
        base = self._base_url(config, DEFAULT_BASE)
        params = {"format": "json"}
        data = await self._http.get_json(
            f"{base}/v1/organizations/usage_report/messages",
            headers=self._headers(config, secret),
            params=params,
        )
        return self._aggregate_usage(data)

    async def _fetch_costs(self, config: ProviderConfig) -> dict[str, Any]:
        secret = self._require_secret(config)
        base = self._base_url(config, DEFAULT_BASE)
        params = {"format": "json"}
        data = await self._http.get_json(
            f"{base}/v1/organizations/cost_report",
            headers=self._headers(config, secret),
            params=params,
        )
        return self._aggregate_costs(data)

    @staticmethod
    def _aggregate_usage(data: dict[str, Any]) -> dict[str, Any]:
        input_tokens = 0
        output_tokens = 0
        for row in data.get("data", []) if isinstance(data, dict) else []:
            input_tokens += int(row.get("input_tokens", 0) or 0)
            output_tokens += int(row.get("output_tokens", 0) or 0)
        return {"input_tokens": input_tokens, "output_tokens": output_tokens}

    @staticmethod
    def _aggregate_costs(data: dict[str, Any]) -> dict[str, Any]:
        amount = Decimal("0")
        currency: str | None = None
        for row in data.get("data", []) if isinstance(data, dict) else []:
            value = (row.get("amount") or {}).get("value")
            if value is not None:
                try:
                    amount += Decimal(str(value))
                    currency = (row.get("amount") or {}).get("currency", currency)
                except Exception:  # noqa: BLE001
                    continue
        return {"amount": amount, "currency": currency}
