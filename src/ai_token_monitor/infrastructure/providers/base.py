"""Base provider with shared HTTP/secret/error handling (spec §7, §14)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

import httpx

from ai_token_monitor.domain.config import ProviderConfig
from ai_token_monitor.domain.enums import ConnectionStatus, MetricKind, ProviderState
from ai_token_monitor.domain.errors import (
    NetworkUnavailableError,
    NotConfiguredError,
    PermissionDeniedError,
    ProviderError,
    QuotaExhaustedError,
    RateLimitedError,
    ResponseFormatError,
    UnauthorizedError,
    UnsupportedOperationError,
)
from ai_token_monitor.domain.models import ConnectionResult, ProviderSnapshot
from ai_token_monitor.domain.protocols import SecretResolver
from ai_token_monitor.infrastructure.http_client import HttpClient


class BaseProvider:
    provider_type: Any  # overridden by subclasses

    def __init__(self, http_client: HttpClient, secret_store: SecretResolver) -> None:
        self._http = http_client
        self._secrets = secret_store

    # -- secrets ---------------------------------------------------------
    def _require_secret(self, config: ProviderConfig) -> str:
        reference = config.secret_reference
        if not reference:
            raise NotConfiguredError(f"{config.display_name}: 未配置凭据")
        secret = self._secrets.get_secret(reference)
        if not secret:
            raise NotConfiguredError(f"{config.display_name}: 凭据缺失或已被删除")
        return secret

    # -- error mapping ---------------------------------------------------
    def _map_http_status(self, exc: httpx.HTTPStatusError) -> ProviderError:
        status = exc.response.status_code
        if status == 401:
            return UnauthorizedError("认证失败")
        if status == 403:
            return PermissionDeniedError("权限不足")
        if status == 404:
            return ResponseFormatError("接口不存在 (404)")
        if status == 429:
            raw = exc.response.headers.get("Retry-After")
            secs = float(raw) if raw and raw.isdigit() else None
            return RateLimitedError("请求过于频繁", retry_after_seconds=secs)
        if status >= 500:
            return NetworkUnavailableError(f"服务端错误 ({status})")
        return ResponseFormatError(f"HTTP {status}")

    def _map_transport(self, exc: httpx.HTTPError) -> ProviderError:
        if isinstance(exc, httpx.TimeoutException):
            return NetworkUnavailableError("请求超时")
        if isinstance(exc, (httpx.ConnectError, httpx.CloseError)):
            return NetworkUnavailableError("无法连接服务器")
        return NetworkUnavailableError(f"网络错误: {type(exc).__name__}")

    def _to_error(self, exc: Exception) -> ProviderError:
        if isinstance(exc, httpx.HTTPStatusError):
            return self._map_http_status(exc)
        if isinstance(exc, httpx.HTTPError):
            return self._map_transport(exc)
        if isinstance(exc, ProviderError):
            return exc
        return ProviderError(str(exc))

    def _error_to_state(self, exc: Exception) -> tuple[ProviderState, str]:
        err = self._to_error(exc)
        msg = str(err) or ""
        if isinstance(err, NotConfiguredError):
            return ProviderState.NOT_CONFIGURED, msg or "未配置凭据"
        if isinstance(err, UnauthorizedError):
            return ProviderState.UNAUTHORIZED, msg or "认证失败"
        if isinstance(err, PermissionDeniedError):
            return ProviderState.UNAUTHORIZED, msg or "权限不足"
        if isinstance(err, QuotaExhaustedError):
            return ProviderState.ERROR, msg or "额度受限"
        if isinstance(err, RateLimitedError):
            return ProviderState.RATE_LIMITED, msg or "请求过于频繁"
        if isinstance(err, NetworkUnavailableError):
            return ProviderState.OFFLINE, msg or "网络不可达"
        if isinstance(err, ResponseFormatError):
            return ProviderState.PARTIAL, msg or "数据格式已变化"
        if isinstance(err, UnsupportedOperationError):
            return ProviderState.PARTIAL, msg or "平台未提供可用查询接口"
        return ProviderState.ERROR, msg or "未知错误"

    def _error_snapshot(
        self,
        config: ProviderConfig,
        metric_kind: MetricKind,
        exc: Exception,
        *,
        keep: ProviderSnapshot | None = None,
    ) -> ProviderSnapshot:
        state, message = self._error_to_state(exc)
        if keep is not None and keep.state not in (
            ProviderState.NOT_CONFIGURED,
        ):
            return keep.with_error(state, message)
        return ProviderSnapshot(
            provider_id=config.id,
            display_name=config.display_name,
            state=state,
            metric_kind=metric_kind,
            error_message=message,
            updated_at=datetime.now(),
        )

    def _connection_result(self, exc: Exception | None) -> ConnectionResult:
        if exc is None:
            return ConnectionResult(ConnectionStatus.SUCCESS, "连接成功")
        err = self._to_error(exc)
        if isinstance(err, NotConfiguredError):
            return ConnectionResult(ConnectionStatus.UNKNOWN, "未配置凭据")
        if isinstance(err, UnauthorizedError):
            return ConnectionResult(ConnectionStatus.UNAUTHORIZED, "认证失败")
        if isinstance(err, PermissionDeniedError):
            return ConnectionResult(ConnectionStatus.PERMISSION_DENIED, "权限不足")
        if isinstance(err, QuotaExhaustedError):
            return ConnectionResult(ConnectionStatus.QUOTA_EXHAUSTED, "额度不足")
        if isinstance(err, RateLimitedError):
            return ConnectionResult(ConnectionStatus.RATE_LIMITED, "请求过于频繁")
        if isinstance(err, NetworkUnavailableError):
            return ConnectionResult(ConnectionStatus.NETWORK_ERROR, "网络不可达")
        if isinstance(err, ResponseFormatError):
            return ConnectionResult(ConnectionStatus.FORMAT_ERROR, "响应格式无法识别")
        return ConnectionResult(ConnectionStatus.UNKNOWN, str(err) or "未知错误")

    @staticmethod
    def _decimal(value: Any) -> Decimal:
        if value is None:
            return None  # type: ignore[return-value]
        return Decimal(str(value))

    @staticmethod
    def _base_url(config: ProviderConfig, default: str) -> str:
        if config.base_url:
            return str(config.base_url).rstrip("/")
        return default
