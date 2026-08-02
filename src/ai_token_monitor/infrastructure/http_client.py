"""Shared async HTTPX client (spec §8.2).

One client per process. Raises domain errors for size/JSON issues; HTTP status
errors are surfaced as ``httpx.HTTPStatusError`` so providers can map them.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

import httpx

from ai_token_monitor.domain.errors import ResponseFormatError

DEFAULT_MAX_BYTES = 1_000_000


class HttpClient:
    def __init__(
        self,
        timeout_seconds: float = 15.0,
        connect_timeout_seconds: float = 8.0,
        use_system_proxy: bool = True,
        max_response_bytes: int = DEFAULT_MAX_BYTES,
    ) -> None:
        self._max_bytes = max_response_bytes
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(timeout_seconds, connect=connect_timeout_seconds),
            follow_redirects=False,
            trust_env=use_system_proxy,
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
            headers={
                "User-Agent": "AiTokenMonitor/0.1.0",
                "Accept": "application/json",
            },
        )

    @property
    def raw(self) -> httpx.AsyncClient:
        return self._client

    async def aclose(self) -> None:
        await self._client.aclose()

    async def get_json(
        self,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        params: Mapping[str, Any] | None = None,
    ) -> Any:
        return await self._request("GET", url, headers=headers, params=params)

    async def post_json(
        self,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        params: Mapping[str, Any] | None = None,
        json_body: Any = None,
    ) -> Any:
        return await self._request(
            "POST", url, headers=headers, params=params, json_body=json_body
        )

    async def _request(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str] | None,
        params: Mapping[str, Any] | None,
        json_body: Any = None,
    ) -> Any:
        async with self._client.stream(
            method,
            url,
            headers=dict(headers or {}),
            params=dict(params or {}),
            json=json_body,
        ) as response:
            body = await response.aread()
            if len(body) > self._max_bytes:
                raise ResponseFormatError("响应体积超过上限")
            response.raise_for_status()
            if not body:
                return None
            try:
                return json.loads(body)
            except json.JSONDecodeError as exc:
                raise ResponseFormatError("响应不是合法 JSON") from exc
