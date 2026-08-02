"""Custom OpenAI-compatible HTTP provider (spec §3.6).

User-configurable generic adapter. Only HTTPS allowed (localhost/127.0.0.1 may
use HTTP). No web scraping, no cookie reading, no key auto-discovery.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
from urllib.parse import urlparse

from ai_token_monitor.domain.config import ProviderConfig
from ai_token_monitor.domain.enums import ConnectionStatus, MetricKind, ProviderState, ProviderType
from ai_token_monitor.domain.errors import NotConfiguredError, ResponseFormatError
from ai_token_monitor.domain.models import ConnectionResult, ProviderSnapshot
from ai_token_monitor.domain.protocols import SecretResolver
from ai_token_monitor.infrastructure.http_client import HttpClient
from ai_token_monitor.infrastructure.providers.base import BaseProvider

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}

# Snapshot field name -> which MetricKind it implies.
_PRIMARY_FIELDS = {
    "balance": MetricKind.BALANCE,
    "credits_remaining": MetricKind.CREDITS,
    "total_tokens": MetricKind.USAGE,
    "input_tokens": MetricKind.USAGE,
    "output_tokens": MetricKind.USAGE,
    "period_cost": MetricKind.COST,
}


class CustomHttpProvider(BaseProvider):
    provider_type = ProviderType.CUSTOM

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
        options = config.options or {}
        try:
            self._validate_url(config)
            data = await self._fetch(config)
        except Exception as exc:  # noqa: BLE001
            return self._error_snapshot(config, MetricKind.BALANCE, exc)

        paths: dict[str, str] = options.get("paths", {})
        values: dict[str, Any] = {}
        for field_name, path in paths.items():
            values[field_name] = self._extract(data, path)

        metric = MetricKind.BALANCE
        for fname, kind in _PRIMARY_FIELDS.items():
            if values.get(fname) is not None:
                metric = kind
                break

        if metric == MetricKind.BALANCE and values.get("balance") is None:
            return ProviderSnapshot(
                provider_id=config.id,
                display_name=config.display_name,
                state=ProviderState.PARTIAL,
                metric_kind=MetricKind.BALANCE,
                error_message="未解析到配置字段",
                updated_at=datetime.now(),
            )

        return ProviderSnapshot(
            provider_id=config.id,
            display_name=config.display_name,
            state=ProviderState.AVAILABLE,
            metric_kind=metric,
            balance=self._dec(values.get("balance")),
            credits_remaining=self._dec(values.get("credits_remaining")),
            credits_limit=self._dec(values.get("limit")),
            credits_used=self._dec(values.get("used")),
            input_tokens=self._int(values.get("input_tokens")),
            output_tokens=self._int(values.get("output_tokens")),
            total_tokens=self._int(values.get("total_tokens")),
            period_cost=self._dec(values.get("period_cost")),
            budget=config.monthly_budget,
            currency=config.currency or options.get("currency"),
            updated_at=datetime.now(),
        )

    # -- internals ------------------------------------------------------
    def _validate_url(self, config: ProviderConfig) -> None:
        if not config.base_url:
            raise NotConfiguredError("未配置 Base URL")
        parsed = urlparse(str(config.base_url))
        if parsed.scheme == "https":
            return
        if parsed.scheme == "http" and parsed.hostname in _LOCAL_HOSTS:
            return
        raise ResponseFormatError("仅允许 HTTPS 或本地 HTTP 地址")

    async def _fetch(self, config: ProviderConfig) -> Any:
        secret = self._require_secret(config)
        options = config.options or {}
        base = str(config.base_url).rstrip("/")
        path = options.get("path", "").lstrip("/")
        url = f"{base}/{path}" if path else base
        method = str(options.get("method", "GET")).upper()
        auth_header = options.get("auth_header", "Authorization")
        auth_prefix = options.get("auth_prefix", "Bearer")
        headers = {auth_header: f"{auth_prefix} {secret}".strip()}
        body = options.get("body")
        if method == "POST":
            return await self._http.post_json(url, headers=headers, json_body=body)
        return await self._http.get_json(url, headers=headers)

    @staticmethod
    def _extract(data: Any, dotted: str) -> Any:
        if not dotted:
            return None
        node: Any = data
        for part in dotted.split("."):
            if isinstance(node, dict) and part in node:
                node = node[part]
            else:
                return None
        return node

    @staticmethod
    def _dec(value: Any) -> Decimal | None:
        if value is None:
            return None
        try:
            return Decimal(str(value))
        except Exception:  # noqa: BLE001
            return None

    @staticmethod
    def _int(value: Any) -> int | None:
        if value is None:
            return None
        try:
            return int(value)
        except (TypeError, ValueError):
            return None
