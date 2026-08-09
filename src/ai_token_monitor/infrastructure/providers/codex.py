"""Codex provider — talks to the local codex app-server via JSON-RPC 2.0 over stdio.

Uses ``codex app-server`` to call:
- ``initialize``          — JSON-RPC 2.0 handshake
- ``account/read``       — account email, planType, login type
- ``account/rateLimits/read`` — quota windows, used %, reset-credit count
- ``account/usage/read`` — lifetime / daily token stats

Listens for ``account/rateLimits/updated`` server notifications.

No API key, no HTTPS calls — authentication is handled by the ``codex login``
session already present on the machine.

IMPORTANT (spec §2 and the real Codex API shape): the Codex API does **not**
expose a plan credit/balance figure. ``rateLimitResetCredits.availableCount``
is the count of *rate-limit reset vouchers* (how many times you may lift a
temporary throttle), **not** a remaining-credits balance. We therefore surface
it as informational text and never as ``credits_remaining``. The tracked
primary metric for Codex is token usage (``USAGE``), which lets the
usage-history chart record real consumption.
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
    UnsupportedOperationError,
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
        self._closed: bool = False

        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()

        # JSON-RPC 2.0 初始化握手（Codex app-server 协议：仅支持 initialize，
        # 不存在 MCP 的 notifications/initialized 通知，发送反而会在响应队列里
        # 留下一份 -32600 的杂散响应，故不再发送）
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

    # -- subprocess I/O ---------------------------------------------------

    def _read_loop(self) -> None:
        """Continuously read JSONL lines from stdout.

        Lines are parsed as JSON and routed to either the *response* queue
        (if they carry an ``id``) or the *notification* queue (no ``id``).
        """
        assert self._process.stdout is not None
        try:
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
        except Exception:
            _logger.exception("codex _read_loop 异常退出（stdout 读取失败）")
            # 通知等待者进程已不可用，避免永久阻塞在 _call 的 queue.get()
            self._closed = True
            self._responses.put(
                {
                    "jsonrpc": "2.0",
                    "id": -1,
                    "error": {"code": -32000, "message": "reader thread terminated"},
                }
            )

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
        if self._closed:
            raise NetworkUnavailableError(
                f"调用 {method} 失败：Codex App Server 进程已退出"
            )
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
                # Reader-thread termination sentinel (id == -1) means the
                # subprocess died — fail fast instead of busy-looping.
                if message.get("id") == -1 and "error" in message:
                    raise NetworkUnavailableError(
                        f"调用 {method} 失败：Codex App Server 进程已退出"
                    )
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
        # account/usage/read 偶发服务端超时（非账号不支持）
        if code == -32603 and ("timed out" in lowered or "timeout" in lowered):
            return NetworkUnavailableError(
                "Codex 用量接口响应超时，Token 用量将在下次刷新时重试"
            )
        # account/usage/read 在部分账号/API Key 登录下会报内部错误
        if code == -32603 and "token" in lowered and (
            "usage" in lowered or "unavailable" in lowered or "not available" in lowered
        ):
            return UnsupportedOperationError(
                "当前 Codex 账号/登录方式暂不支持读取 Token 用量。\n"
                "若使用 API Key 登录，请改用 ChatGPT 账号登录 Codex CLI。"
            )
        # Codex 后端依赖 chatgpt.com 上游，读取时会间歇性报上游连接失败
        # （"failed to fetch ... error sending request"），属瞬时抖动，应重试
        if code == -32603 and (
            "error sending request" in lowered
            or "failed to fetch" in lowered
            or "upstream" in lowered
            or "connection reset" in lowered
        ):
            return NetworkUnavailableError(
                f"Codex 后端接口临时不可用（已自动重试）: {msg}"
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

    # Codex 后端驱动的接口（account/read、account/rateLimits/read、
    # account/usage/read）会间歇性超时/上游失败（实测同一进程内偶发丢读）。
    # 这是瞬时抖动而非账号不支持，需重试以自愈。
    _MAX_TRANSIENT_RETRIES = 3
    _TRANSIENT_RETRY_BACKOFF = 1.0

    def __init__(self, http_client: HttpClient, secret_store: SecretResolver) -> None:
        super().__init__(http_client, secret_store)
        self._server: CodexAppServer | None = None
        self._lock = threading.Lock()
        self._server_unhealthy: bool = False
        # Last-good usage data cache (spec §9.4): when account/usage/read
        # fails, reuse the previous values so the UI and stats chart keep
        # working instead of going blank.
        self._last_total_tokens: int | None = None
        self._last_daily_tokens: int | None = None
        self._last_daily_streak: int | None = None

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
            account_result = await self._read_with_retry("get_account", "account/read")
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
        # account 是登录/套餐判定的关键数据，失败则整体失败
        account_result = await self._read_with_retry("get_account", "account/read")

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

        # 解析额度窗口（rateLimits 依赖 Codex 后端上游接口，会间歇性超时/失败；
        # 重试后仍失败则降级——保留用量数据，仅跳过额度窗口与百分比判定）
        limits_result: dict[str, Any] | None = None
        limits_error: str | None = None
        try:
            limits_result = await self._read_with_retry(
                "get_rate_limits", "account/rateLimits/read"
            )
        except NetworkUnavailableError as exc:
            limits_error = str(exc)
            _logger.warning(
                "account/rateLimits/read 重试后仍失败，本次跳过额度窗口: %s", exc
            )

        buckets: dict[str, Any] = {}
        if limits_result is not None:
            buckets = limits_result.get("rateLimitsByLimitId") or {}
            if not buckets:
                # 兼容旧格式：rateLimits 可能是单个对象
                default = limits_result.get("rateLimits")
                if isinstance(default, dict):
                    buckets = {"codex": default}

        quota_windows: list[QuotaWindow] = []
        usage_percent: float | None = None  # 仪表盘：所有窗口中最高的使用率
        long_usage_percent: float | None = None  # 状态判定：仅长周期窗口（>=60 分钟）
        rate_limited = False
        reset_credits: int | None = None

        for bucket_id, bucket in buckets.items():
            if not isinstance(bucket, dict):
                continue

            # 真实 Codex API 在 bucket 级别给出 rateLimitReachedType
            if bucket.get("rateLimitReachedType"):
                rate_limited = True

            bucket_name = bucket.get("limitName") or bucket.get("name") or bucket_id
            primary = bucket.get("primary")
            secondary = bucket.get("secondary")

            for slot, raw in (("primary", primary), ("secondary", secondary)):
                if not isinstance(raw, dict):
                    continue
                slot_label = "主要" if slot == "primary" else "次要"
                pw = self._build_quota_window(
                    raw,
                    window_id=f"{bucket_id}_{slot}",
                    label=f"{bucket_name} ({slot_label})",
                )
                quota_windows.append(pw)
                pct = pw.usage_percent
                if pct is not None:
                    if usage_percent is None or pct > usage_percent:
                        usage_percent = pct
                    # 短窗口（如 5~15 分钟）使用率会频繁抖动，不应据此判定
                    # "部分可用"；只有长周期窗口才参与阈值判定。
                    dur = raw.get("windowDurationMins")
                    is_long = isinstance(dur, (int, float)) and dur >= 60
                    if is_long and (
                        long_usage_percent is None or pct > long_usage_percent
                    ):
                        long_usage_percent = pct

        # rate-limit 重置券数量（NOT 套餐剩余积分）
        if limits_result is not None:
            rlc = limits_result.get("rateLimitResetCredits")
            if isinstance(rlc, dict):
                avail = rlc.get("availableCount")
                if isinstance(avail, (int, float)) and avail is not None:
                    reset_credits = int(avail)

        # 可选：Token 活动统计（非关键路径）
        total_tokens: int | None = None
        daily_tokens: int | None = None
        daily_streak: int | None = None
        usage_summary_parts: list[str] = []

        usage_error: str | None = None
        try:
            usage_result = await self._read_with_retry(
                "get_token_usage", "account/usage/read"
            )
            summary = usage_result.get("summary") or {}
            _logger.info(
                "account/usage/read 返回: top_keys=%s summary_keys=%s",
                sorted(usage_result.keys()) if isinstance(usage_result, dict) else None,
                sorted(summary.keys()) if isinstance(summary, dict) else None,
            )
            if isinstance(summary, dict):
                # 优先取 lifetimeTokens；不同版本/账号可能用别的字段名
                for key in (
                    "lifetimeTokens",
                    "totalTokens",
                    "tokens",
                    "total",
                ):
                    value = summary.get(key)
                    if value is not None:
                        with contextlib.suppress(ValueError, TypeError):
                            total_tokens = int(value)
                            break

                # 解析 dailyUsageBuckets（每个 bucket 为一个时段统计）
                buckets_list = usage_result.get("dailyUsageBuckets")
                if isinstance(buckets_list, list) and buckets_list:
                    with contextlib.suppress(ValueError, TypeError, KeyError, IndexError):
                        latest = buckets_list[-1]
                        if isinstance(latest, dict):
                            dt = latest.get("tokens")
                            if dt is not None:
                                daily_tokens = int(dt)

                # 连续使用天数（真实字段为 currentStreakDays / longestStreakDays）
                streak = (
                    summary.get("currentStreakDays")
                    or summary.get("streakDays")
                    or summary.get("activeDays")
                    or summary.get("longestStreakDays")
                )
                if streak is not None:
                    with contextlib.suppress(ValueError, TypeError):
                        daily_streak = int(streak)

            if total_tokens is None:
                keys = sorted(summary.keys()) if isinstance(summary, dict) else None
                usage_error = f"用量接口未返回累计 Tokens（summary 字段：{keys}）"

        except NetworkUnavailableError as exc:
            usage_error = str(exc)
            _logger.warning("account/usage/read 超时: %s", exc)
        except UnsupportedOperationError as exc:
            usage_error = str(exc)
            _logger.warning("account/usage/read 不支持当前账号: %s", exc)
        except ProviderError as exc:
            usage_error = f"用量接口不可用: {exc}"
            _logger.warning("account/usage/read 失败: %s", exc)

        # Last-good-value merge (spec §9.4): when account/usage/read fails,
        # reuse the previous total_tokens / daily_tokens / daily_streak so
        # the UI card and the statistics chart keep showing data instead of
        # going blank. Without this, a single flaky usage read would zero
        # out total_tokens, and since the state is still AVAILABLE the new
        # snapshot would overwrite the cached good one.
        if total_tokens is not None:
            self._last_total_tokens = total_tokens
        if daily_tokens is not None:
            self._last_daily_tokens = daily_tokens
        if daily_streak is not None:
            self._last_daily_streak = daily_streak
        if total_tokens is None and self._last_total_tokens is not None:
            total_tokens = self._last_total_tokens
            _logger.info(
                "account/usage/read 降级使用缓存 total_tokens=%d", total_tokens
            )
        if daily_tokens is None and self._last_daily_tokens is not None:
            daily_tokens = self._last_daily_tokens
        if daily_streak is None and self._last_daily_streak is not None:
            daily_streak = self._last_daily_streak

        # 构建汇总文本
        if limits_error:
            usage_summary_parts.append(limits_error)
        if total_tokens is not None:
            usage_summary_parts.append(f"累计 Token: {total_tokens:,}")
        if daily_tokens is not None:
            usage_summary_parts.append(f"最近每日 Token: {daily_tokens:,}")
        if reset_credits is not None:
            usage_summary_parts.append(f"可重置 {reset_credits} 次")
        if daily_streak is not None:
            usage_summary_parts.append(f"连续使用 {daily_streak} 天")
        if usage_error:
            usage_summary_parts.append(usage_error)

        # 确定状态（基于长周期窗口或 rateLimitReachedType，避免短窗口抖动误判）
        state_pct = long_usage_percent if long_usage_percent is not None else usage_percent
        if rate_limited or (state_pct is not None and state_pct >= 90):
            state = ProviderState.RATE_LIMITED
        elif state_pct is not None and state_pct >= 75:
            state = ProviderState.PARTIAL
        else:
            state = ProviderState.AVAILABLE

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
            # Codex 不暴露套餐积分余额，主指标改为配额窗口使用率，
            # 统计图表追踪百分比变化（而非 token 数）。
            metric_kind=MetricKind.USAGE,
            usage_percent=usage_percent,
            credits_remaining=None,
            credits_limit=None,
            # usage_percent 存入 credits_used，供 build_usage_sample 作为
            # 统计图表的跟踪指标（配额窗口使用率百分比）。
            # 若无配额窗口数据，则回退到 daily_tokens。
            credits_used=(
                Decimal(str(usage_percent)) if usage_percent is not None
                else Decimal(daily_tokens) if daily_tokens is not None
                else None
            ),
            total_tokens=total_tokens,
            quota_windows=tuple(quota_windows),
            updated_at=datetime.now(),
            plan_name=plan_name,
            summary=summary_text,
        )

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------

    async def _read_with_retry(self, method_name: str, method_label: str) -> dict[str, Any]:
        """读取只读接口，对瞬时错误（NetworkUnavailableError）做退避重试。

        Codex 的只读接口由后端聚合（依赖 chatgpt.com 上游），实测会间歇性
        报超时 / "failed to fetch ... error sending request"（同一次会话内
        可能连续成功/失败）。若仅读一次，瞬时抖动会浪费整个刷新周期的数据，
        故重试；未登录 / API Key 登录 / 账号不支持等永久性错误不重试。

        每次重试前标记服务端为不健康并经 ``_ensure_server`` 重新获取（可能
        重启子进程），避免在同一个卡死的进程上反复超时。
        """
        delay = 0.0
        last_exc: NetworkUnavailableError | None = None
        for attempt in range(1, self._MAX_TRANSIENT_RETRIES + 1):
            server = await asyncio.to_thread(self._ensure_server)
            func = getattr(server, method_name)
            try:
                return await asyncio.to_thread(func)
            except NetworkUnavailableError as exc:
                last_exc = exc
                _logger.warning(
                    "%s 第 %d/%d 次瞬态失败，%0.1fs 后重试: %s",
                    method_label,
                    attempt,
                    self._MAX_TRANSIENT_RETRIES,
                    delay,
                    exc,
                )
                # Mark the server unhealthy so the next _ensure_server
                # restarts the subprocess instead of reusing a hung one.
                await asyncio.to_thread(self._mark_server_unhealthy)
                if attempt < self._MAX_TRANSIENT_RETRIES:
                    delay += self._TRANSIENT_RETRY_BACKOFF
                    await asyncio.sleep(delay)
        assert last_exc is not None
        raise last_exc

    @staticmethod
    def _is_api_key_login(account: dict[str, Any]) -> bool:
        """检测是否为 API Key 登录（非 ChatGPT 账号登录）。

        可能的方式：
        1. account 中 authType / authMethod / loginType 字段包含 "api_key"
        2. account 中缺少 email 或 planType
        3. account/usage/read 等接口返回不可用错误
        """
        auth_type = (
            account.get("authType")
            or account.get("authMethod")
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
        """Ensure a running app-server instance; restart if dead or unhealthy.

        Reuses the long-lived process when it is alive and responsive. If a
        previous call timed out (``_server_unhealthy``), the old process is
        closed and a fresh one is started so the next call doesn't block on a
        hung subprocess.
        """
        with self._lock:
            if (
                self._server is not None
                and self._server.is_alive()
                and not self._server_unhealthy
            ):
                return self._server
            self._close_server_locked()
            self._server = CodexAppServer()
            self._server_unhealthy = False
            return self._server

    def _mark_server_unhealthy(self) -> None:
        """Flag the current server for restart on the next ``_ensure_server``."""
        with self._lock:
            self._server_unhealthy = True

    def close(self) -> None:
        """Close the app-server subprocess (public, for cleanup)."""
        self._close_server()

    def _close_server(self) -> None:
        with self._lock:
            self._close_server_locked()

    def _close_server_locked(self) -> None:
        """Close the current server (caller must hold ``self._lock``)."""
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
