"""Codex provider — talks to the local codex app-server via JSON-RPC 2.0 over stdio.

Uses ``codex app-server`` to call:
- ``initialize``          — JSON-RPC 2.0 handshake
- ``account/read``       — account email, planType, login type
- ``account/rateLimits/read`` — quota windows, used %, credits
- ``account/usage/read`` — lifetime / daily token stats

Listens for ``account/rateLimits/updated`` server notifications.

No API key, no HTTPS calls — authentication is handled by the ``codex login``
session already present on the machine.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import queue
import shutil
import subprocess
import threading
from datetime import datetime
from decimal import Decimal
from typing import Any

from ai_token_monitor.domain.config import ProviderConfig
from ai_token_monitor.domain.enums import MetricKind, ProviderState
from ai_token_monitor.domain.errors import (
    NetworkUnavailableError,
    NotConfiguredError,
    ProviderError,
    ResponseFormatError,
    UnauthorizedError,
)
from ai_token_monitor.domain.models import ConnectionResult, ProviderSnapshot, QuotaWindow
from ai_token_monitor.domain.protocols import SecretResolver
from ai_token_monitor.infrastructure.http_client import HttpClient
from ai_token_monitor.infrastructure.providers.base import BaseProvider

_logger = logging.getLogger("ai_token_monitor.providers.codex")


# ---------------------------------------------------------------------------
# JSON-RPC 2.0 client over stdio (single long-lived process)
# ---------------------------------------------------------------------------

class CodexAppServer:
    """Manages a long-lived ``codex app-server`` subprocess and exposes
    typed JSON-RPC 2.0 calls for the methods we care about.

    Notifications (server pushes without an ``id``) are collected into a
    separate queue so callers can pick up ``account/rateLimits/updated``.
    """

    def __init__(self) -> None:
        codex_path = shutil.which("codex") or shutil.which("codex.cmd")
        if not codex_path:
            raise NotConfiguredError(
                "未找到 Codex CLI，请确认 codex 已安装并已加入 PATH。"
            )

        creation_flags = 0
        if hasattr(subprocess, "CREATE_NO_WINDOW"):
            creation_flags = subprocess.CREATE_NO_WINDOW

        self._process = subprocess.Popen(
            [codex_path, "app-server"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            bufsize=1,
            creationflags=creation_flags,
        )

        if self._process.stdin is None or self._process.stdout is None:
            raise ProviderError("无法启动 Codex App Server：stdio 管道不可用")

        self._responses: queue.Queue[dict[str, Any]] = queue.Queue()
        self._notifications: queue.Queue[dict[str, Any]] = queue.Queue()
        self._next_id: int = 1
        self._lock = threading.Lock()

        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()

        # JSON-RPC 2.0 初始化握手
        self._call(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {
                    "name": "ai_token_monitor",
                    "title": "AI Token Monitor",
                    "version": "1.0.0",
                },
            },
        )
        self._notify("notifications/initialized", {})

    # -- subprocess I/O ---------------------------------------------------

    def _read_loop(self) -> None:
        """Continuously read JSONL lines from stdout.

        Lines are parsed as JSON and routed to either the *response* queue
        (if they carry an ``id``) or the *notification* queue (no ``id``).
        """
        assert self._process.stdout is not None
        for line in self._process.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                message: dict[str, Any] = json.loads(line)
            except json.JSONDecodeError:
                _logger.debug("non-JSON line from codex: %s", line[:200])
                continue
            if "id" in message:
                self._responses.put(message)
            else:
                # server push / notification
                self._notifications.put(message)

    def _send(self, message: dict[str, Any]) -> None:
        if self._process.poll() is not None:
            raise NetworkUnavailableError("Codex App Server 已意外退出")
        assert self._process.stdin is not None
        line = json.dumps(message, ensure_ascii=False) + "\n"
        self._process.stdin.write(line)
        self._process.stdin.flush()

    def _notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        """Send a JSON-RPC 2.0 *notification* (no ``id``)."""
        msg: dict[str, Any] = {
            "jsonrpc": "2.0",
            "method": method,
        }
        if params is not None:
            msg["params"] = params
        self._send(msg)

    def _call(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        timeout: float = 20,
    ) -> dict[str, Any]:
        """Send a JSON-RPC 2.0 *request* and wait for the matching response."""
        with self._lock:
            request_id = self._next_id
            self._next_id += 1

        request: dict[str, Any] = {
            "jsonrpc": "2.0",
            "method": method,
            "id": request_id,
        }
        if params is not None:
            request["params"] = params

        with self._lock:
            self._send(request)

        while True:
            try:
                message: dict[str, Any] = self._responses.get(timeout=timeout)
            except queue.Empty as exc:
                raise NetworkUnavailableError(
                    f"调用 {method} 超时（{timeout}s），App Server 无响应"
                ) from exc

            if message.get("id") != request_id:
                # message is for a different request — put it back
                self._responses.put(message)
                continue

            if "error" in message:
                error = message["error"]
                msg = error.get("message", str(error))
                code = error.get("code", -1)
                raise self._map_jsonrpc_error(code, msg, method)

            result: dict[str, Any] = message.get("result", {})
            return result

    def drain_notifications(self) -> list[dict[str, Any]]:
        """Collect all pending server push notifications (non-blocking)."""
        notes: list[dict[str, Any]] = []
        while True:
            try:
                notes.append(self._notifications.get_nowait())
            except queue.Empty:
                break
        return notes

    @staticmethod
    def _map_jsonrpc_error(code: int, msg: str, method: str) -> ProviderError:
        lowered = msg.lower()
        if code == -32603 and ("not logged in" in lowered or "authentication" in lowered):
            return UnauthorizedError(
                "Codex 未登录，请在终端执行 codex login 后重试"
            )
        # codex 部分接口在 API Key 登录模式下返回特定错误
        if "api key" in lowered and (
            "cannot" in lowered or "unavailable" in lowered or "not available" in lowered
        ):
            return UnauthorizedError(
                "当前 Codex 使用 API Key 登录，无法读取 ChatGPT 套餐用量。\n"
                "请使用 ChatGPT 账号登录 Codex CLI。"
            )
        if code == -32601:  # Method not found
            return ResponseFormatError(f"Codex 不支持 {method}：{msg}")
        return ProviderError(f"{method} 失败 [{code}]：{msg}")

    # -- typed wrappers ---------------------------------------------------

    def get_account(self) -> dict[str, Any]:
        return self._call("account/read", {"refreshToken": False})

    def get_rate_limits(self) -> dict[str, Any]:
        return self._call("account/rateLimits/read")

    def get_token_usage(self) -> dict[str, Any]:
        return self._call("account/usage/read")

    # -- lifecycle --------------------------------------------------------

    def is_alive(self) -> bool:
        return self._process.poll() is None

    def close(self) -> None:
        if self._process.poll() is None:
            try:
                self._process.terminate()
                self._process.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                with contextlib.suppress(OSError):
                    self._process.kill()


# ---------------------------------------------------------------------------
# Provider
# ---------------------------------------------------------------------------

# 映射 planType 到中文名称
_PLAN_LABELS: dict[str, str] = {
    "free": "Free",
    "plus": "Plus",
    "pro": "Pro",
    "team": "Team",
    "enterprise": "Enterprise",
}


class CodexProvider(BaseProvider):
    """Codex (ChatGPT Plus / Pro) provider via local app-server.

    This provider does **not** use an API key or an HTTP client.  It talks
    directly to the local ``codex app-server`` process, which already
    carries the ChatGPT login session.
    """

    # Timeout for each JSON-RPC call (seconds)
    _CALL_TIMEOUT = 20

    def __init__(self, http_client: HttpClient, secret_store: SecretResolver) -> None:
        super().__init__(http_client, secret_store)
        self._server: CodexAppServer | None = None

    @property
    def provider_type(self) -> str:
        from ai_token_monitor.domain.enums import ProviderType
        return ProviderType.CODEX.value

    # ------------------------------------------------------------------
    # connection test
    # ------------------------------------------------------------------

    async def test_connection(self, config: ProviderConfig) -> ConnectionResult:
        """Try to start the app-server and call account/read."""
        from ai_token_monitor.domain.enums import ConnectionStatus

        try:
            server = await asyncio.to_thread(self._ensure_server)

            account_result = await asyncio.to_thread(server.get_account)
            account = account_result.get("account") or {}

            # 检查是否为 API Key 登录
            if self._is_api_key_login(account):
                return ConnectionResult(
                    status=ConnectionStatus.UNAUTHORIZED,
                    message=(
                        "当前 Codex 使用 API Key 登录，无法读取 ChatGPT 套餐用量。\n"
                        "请使用 ChatGPT 账号登录 Codex CLI。"
                    ),
                )

            email = account.get("email") or "未知"
            plan = _PLAN_LABELS.get(account.get("planType", ""), account.get("planType", "未知"))
            return ConnectionResult(
                status=ConnectionStatus.SUCCESS,
                message=f"Codex App Server 连接成功 ({plan}, {email})",
            )
        except UnauthorizedError as exc:
            return ConnectionResult(
                status=ConnectionStatus.UNAUTHORIZED,
                message=str(exc) or "请执行 codex login 登录",
            )
        except NotConfiguredError as exc:
            return ConnectionResult(
                status=ConnectionStatus.UNSUPPORTED,
                message=str(exc) or "未找到 Codex CLI",
            )
        except NetworkUnavailableError as exc:
            return ConnectionResult(
                status=ConnectionStatus.NETWORK_ERROR,
                message=str(exc) or "Codex App Server 通信失败",
            )
        except ProviderError as exc:
            return ConnectionResult(
                status=ConnectionStatus.UNKNOWN,
                message=str(exc) or "Codex App Server 未知错误",
            )

    # ------------------------------------------------------------------
    # snapshot
    # ------------------------------------------------------------------

    async def get_snapshot(
        self,
        config: ProviderConfig,
        period_start: datetime,
        period_end: datetime,  # noqa: ARG002
    ) -> ProviderSnapshot:
        """Aggregate Codex plan / quota / token stats into a ProviderSnapshot."""
        server = await asyncio.to_thread(self._ensure_server)

        # 并行获取 account + rateLimits
        account_result, limits_result = await asyncio.gather(
            asyncio.to_thread(server.get_account),
            asyncio.to_thread(server.get_rate_limits),
        )

        account = account_result.get("account") or {}

        # API Key 登录检测
        if self._is_api_key_login(account):
            email = account.get("email") or "未知"
            return ProviderSnapshot(
                provider_id=config.id,
                display_name=config.display_name,
                state=ProviderState.UNAUTHORIZED,
                metric_kind=MetricKind.UNAVAILABLE,
                plan_name=f"Codex (API Key: {email})",
                error_message=(
                    "当前 Codex 使用 API Key 登录，无法读取 ChatGPT 套餐用量。\n"
                    "请使用 ChatGPT 账号登录 Codex CLI。"
                ),
                updated_at=datetime.now(),
            )

        plan_type = account.get("planType", "unknown")
        email = account.get("email") or "未知"

        # 解析额度窗口
        buckets: dict[str, Any] = limits_result.get("rateLimitsByLimitId") or {}
        if not buckets:
            # 兼容旧格式：rateLimits 可能是单个对象
            default = limits_result.get("rateLimits")
            if isinstance(default, dict):
                buckets = {"codex": default}

        quota_windows: list[QuotaWindow] = []
        usage_percent: float | None = None
        credits_remaining: Decimal | None = None
        credits_limit: Decimal | None = None
        credits_used: Decimal | None = None

        for bucket_id, bucket in buckets.items():
            if not isinstance(bucket, dict):
                continue

            bucket_name = bucket.get("limitName") or bucket.get("name") or bucket_id
            primary = bucket.get("primary")
            secondary = bucket.get("secondary")

            if isinstance(primary, dict):
                pw = self._build_quota_window(
                    primary,
                    window_id=f"{bucket_id}_primary",
                    label=f"{bucket_name} (主要)" if bucket_name else "主要额度窗口",
                )
                quota_windows.append(pw)
                if usage_percent is None:
                    usage_percent = pw.usage_percent

            if isinstance(secondary, dict):
                sw = self._build_quota_window(
                    secondary,
                    window_id=f"{bucket_id}_secondary",
                    label=f"{bucket_name} (次要)" if bucket_name else "次要额度窗口",
                )
                quota_windows.append(sw)

            # credits from bucket
            creds = bucket.get("credits")
            if creds is not None and isinstance(creds, (int, float, str)):
                try:
                    remaining = Decimal(str(creds))
                    if credits_remaining is None or remaining < credits_remaining:
                        credits_remaining = remaining
                except (ValueError, TypeError):
                    pass

        # 尝试从顶层字段获取 credits
        if credits_remaining is None:
            raw = limits_result.get("rateLimitResetCredits")
            if isinstance(raw, dict):
                avail = raw.get("availableCount") or raw.get("available")
                used = raw.get("usedCount") or raw.get("used")
                total = raw.get("totalCount") or raw.get("total") or raw.get("limit")
                if avail is not None:
                    with contextlib.suppress(ValueError, TypeError):
                        credits_remaining = Decimal(str(avail))
                if used is not None:
                    with contextlib.suppress(ValueError, TypeError):
                        credits_used = Decimal(str(used))
                if total is not None:
                    with contextlib.suppress(ValueError, TypeError):
                        credits_limit = Decimal(str(total))

        # 可选：Token 活动统计（非关键路径）
        total_tokens: int | None = None
        daily_tokens: int | None = None
        daily_streak: int | None = None
        usage_summary_parts: list[str] = []

        try:
            usage_result = await asyncio.to_thread(server.get_token_usage)
            summary = usage_result.get("summary") or {}
            if isinstance(summary, dict):
                lt = summary.get("lifetimeTokens")
                if lt is not None:
                    with contextlib.suppress(ValueError, TypeError):
                        total_tokens = int(lt)

                # 解析 dailyUsageBuckets（每个 bucket 为一个时段统计）
                buckets_list = usage_result.get("dailyUsageBuckets")
                if isinstance(buckets_list, list) and buckets_list:
                    with contextlib.suppress(ValueError, TypeError, KeyError, IndexError):
                        latest = buckets_list[-1]
                        if isinstance(latest, dict):
                            dt = latest.get("tokens")
                            if dt is not None:
                                daily_tokens = int(dt)

                # 连续使用天数
                streak = summary.get("streakDays") or summary.get("activeDays")
                if streak is not None:
                    with contextlib.suppress(ValueError, TypeError):
                        daily_streak = int(streak)

            # 构建汇总文本
            if total_tokens is not None:
                usage_summary_parts.append(f"累计 Token: {total_tokens:,}")
            if daily_tokens is not None:
                usage_summary_parts.append(f"最近每日 Token: {daily_tokens:,}")
            if daily_streak is not None:
                usage_summary_parts.append(f"连续使用 {daily_streak} 天")

        except ProviderError:
            _logger.debug("account/usage/read 不可用", exc_info=True)

        # 确定状态
        state = ProviderState.AVAILABLE
        if usage_percent is not None and usage_percent >= 90:
            state = ProviderState.RATE_LIMITED
        elif usage_percent is not None and usage_percent >= 75:
            state = ProviderState.PARTIAL

        # 生成计划文本
        plan_label = _PLAN_LABELS.get(plan_type, plan_type.capitalize())
        plan_name = f"ChatGPT {plan_label}" if plan_type != "unknown" else "Codex"
        if email != "未知":
            plan_name = f"{plan_name} ({email})"

        summary_text = "\n".join(usage_summary_parts) if usage_summary_parts else None

        return ProviderSnapshot(
            provider_id=config.id,
            display_name=config.display_name,
            state=state,
            metric_kind=MetricKind.CREDITS,
            usage_percent=usage_percent,
            credits_remaining=credits_remaining,
            credits_limit=credits_limit,
            credits_used=credits_used,
            total_tokens=total_tokens,
            quota_windows=tuple(quota_windows),
            updated_at=datetime.now(),
            plan_name=plan_name,
            summary=summary_text,
        )

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _is_api_key_login(account: dict[str, Any]) -> bool:
        """检测是否为 API Key 登录（非 ChatGPT 账号登录）。

        可能的方式：
        1. account 中 authType / loginType / loginMethod 字段包含 "api_key"
        2. account 中缺少 email 或 planType
        3. account/usage/read 等接口返回不可用错误
        """
        auth_type = (
            account.get("authType")
            or account.get("loginType")
            or account.get("loginMethod")
            or account.get("authenticationType")
            or ""
        )
        if "api_key" in str(auth_type).lower() or "apikey" in str(auth_type).lower():
            return True

        # 有 email 且 planType 不是 "unknown" 通常意味着是账号登录
        email = account.get("email")
        plan = account.get("planType")
        return not email and (not plan or plan == "unknown")

    @staticmethod
    def _build_quota_window(
        raw: dict[str, Any], window_id: str, label: str
    ) -> QuotaWindow:
        """Build a QuotaWindow from a rate-limit entry dict.

        ``raw`` is expected to have:
        - ``usedPercent`` (float)  — 已使用百分比
        - ``windowDurationMins`` (int) — 窗口时长（分钟）
        - ``resetsAt`` (float/int) — Unix 秒级时间戳
        - ``limit`` (int/float, optional) — 额度上限
        - ``remaining`` (int/float, optional) — 剩余额度
        """
        used_pct = raw.get("usedPercent")
        duration = raw.get("windowDurationMins")
        resets = raw.get("resetsAt")

        usage_percent: float | None = None
        if used_pct is not None:
            with contextlib.suppress(ValueError, TypeError):
                usage_percent = float(used_pct)

        remaining_percent: Decimal | None = None
        if usage_percent is not None:
            remaining_percent = Decimal(str(round(100.0 - usage_percent, 1)))

        reset_dt: datetime | None = None
        if resets is not None:
            with contextlib.suppress(ValueError, OSError, OverflowError):
                reset_dt = datetime.fromtimestamp(float(resets))

        # 构建显示名称（含窗口时长）
        display = label
        if duration is not None:
            try:
                mins = int(duration)
                if mins >= 1440 * 7:
                    display = f"{label} ({mins // 1440 // 7}周)"
                elif mins >= 1440:
                    display = f"{label} ({mins // 1440}天)"
                elif mins >= 60:
                    display = f"{label} ({mins // 60}小时)"
                else:
                    display = f"{label} ({mins}分钟)"
            except (ValueError, TypeError):
                pass

        # 额度上限（可选字段）
        limit: Decimal | None = None
        raw_limit = raw.get("limit")
        if raw_limit is not None:
            with contextlib.suppress(ValueError, TypeError):
                limit = Decimal(str(raw_limit))

        return QuotaWindow(
            window_id=window_id,
            display_name=display,
            limit=limit,
            used=Decimal(str(usage_percent)) if usage_percent is not None else None,
            remaining=remaining_percent,
            usage_percent=usage_percent,
            reset_at=reset_dt,
        )

    def _ensure_server(self) -> CodexAppServer:
        """Ensure a running app-server instance; restart if dead."""
        if self._server is None or not self._server.is_alive():
            self._close_server()
            self._server = CodexAppServer()
        return self._server

    def _close_server(self) -> None:
        if self._server is not None:
            self._server.close()
            self._server = None

    def drain_notifications(self) -> list[dict[str, Any]]:
        """Collect pending rate-limit update notifications from the server."""
        if self._server is not None:
            return self._server.drain_notifications()
        return []

    def __del__(self) -> None:
        with contextlib.suppress(Exception):  # noqa: BLE001
            self._close_server()
