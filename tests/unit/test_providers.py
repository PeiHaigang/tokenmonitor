"""Provider unit tests with respx mocking (spec §3, §7)."""

from __future__ import annotations

import shutil
from datetime import datetime
from decimal import Decimal

import httpx
import pytest
import respx

from ai_token_monitor.domain.config import ProviderConfig
from ai_token_monitor.domain.enums import MetricKind, ProviderState
from ai_token_monitor.domain.errors import NetworkUnavailableError, UnsupportedOperationError
from ai_token_monitor.infrastructure.providers import (
    AnthropicProvider,
    CodexProvider,
    CustomHttpProvider,
    DeepSeekProvider,
    OpenAIProvider,
    QoderCreditsProvider,
    SiliconFlowProvider,
)
from ai_token_monitor.infrastructure.providers.codex import CodexAppServer
from ai_token_monitor.infrastructure.secret_store import InMemorySecretStore

START = datetime(2026, 7, 1, 0, 0, 0)
END = datetime(2026, 7, 31, 23, 59, 59)


def _cfg(provider_type: str, **kw) -> ProviderConfig:
    base = dict(id="p1", provider_type=provider_type, display_name=provider_type, secret_reference="r")
    base.update(kw)
    return ProviderConfig(**base)


# -- DeepSeek ---------------------------------------------------------
@respx.mock
async def test_deepseek_balance(http_client, secret_store):
    secret_store.set_secret("r", "key")
    respx.get("https://api.deepseek.com/user/balance").mock(
        return_value=httpx.Response(
            200,
            json={
                "is_available": True,
                "balance_infos": [
                    {"currency": "CNY", "total_balance": "86.42", "granted_balance": "6.42", "topped_up_balance": "80.00"}
                ],
            },
        )
    )
    snap = await DeepSeekProvider(http_client, secret_store).get_snapshot(_cfg("deepseek"), START, END)
    assert snap.state == ProviderState.AVAILABLE
    assert snap.metric_kind == MetricKind.BALANCE
    assert snap.balance == Decimal("86.42")
    assert "充值" in snap.summary




@respx.mock
async def test_deepseek_401(http_client, secret_store):
    secret_store.set_secret("r", "key")
    respx.get("https://api.deepseek.com/user/balance").mock(
        return_value=httpx.Response(401, json={"error": "unauthorized"})
    )
    snap = await DeepSeekProvider(http_client, secret_store).get_snapshot(_cfg("deepseek"), START, END)
    assert snap.state == ProviderState.UNAUTHORIZED


# -- SiliconFlow -------------------------------------------------------
@respx.mock
async def test_siliconflow_balance(http_client, secret_store):
    secret_store.set_secret("r", "key")
    respx.get("https://api.siliconflow.cn/v1/user/info").mock(
        return_value=httpx.Response(200, json={"username": "u", "balance": "12.50"})
    )
    snap = await SiliconFlowProvider(http_client, secret_store).get_snapshot(_cfg("siliconflow"), START, END)
    assert snap.state == ProviderState.AVAILABLE
    assert snap.balance == 12.50


@respx.mock
async def test_siliconflow_unknown_balance(http_client, secret_store):
    secret_store.set_secret("r", "key")
    respx.get("https://api.siliconflow.cn/v1/user/info").mock(
        return_value=httpx.Response(200, json={"username": "u"})
    )
    snap = await SiliconFlowProvider(http_client, secret_store).get_snapshot(_cfg("siliconflow"), START, END)
    assert snap.state == ProviderState.PARTIAL
    assert snap.error_message == "已连接，暂无法解析余额"


# -- OpenAI ------------------------------------------------------------
@respx.mock
async def test_openai_usage_and_cost(http_client, secret_store):
    secret_store.set_secret("r", "key")
    respx.get("https://api.openai.com/v1/organization/usage/completions").mock(
        return_value=httpx.Response(
            200, json={"data": [{"results": [{"input_tokens": 100, "output_tokens": 50}]}]}
        )
    )
    respx.get("https://api.openai.com/v1/organization/costs").mock(
        return_value=httpx.Response(200, json={"data": [{"amount": {"value": "3.5", "currency": "USD"}}]})
    )
    cfg = _cfg("openai", monthly_budget=10)
    snap = await OpenAIProvider(http_client, secret_store).get_snapshot(cfg, START, END)
    assert snap.total_tokens == 150
    assert snap.period_cost == 3.5
    assert snap.remaining_budget == 6.5
    assert snap.usage_percent == 35.0
    assert snap.metric_kind == MetricKind.BUDGET


# -- Anthropic ---------------------------------------------------------
@respx.mock
async def test_anthropic_usage(http_client, secret_store):
    secret_store.set_secret("r", "key")
    respx.get("https://api.anthropic.com/v1/organizations/usage_report/messages").mock(
        return_value=httpx.Response(200, json={"data": [{"input_tokens": 20, "output_tokens": 10}]})
    )
    respx.get("https://api.anthropic.com/v1/organizations/cost_report").mock(
        return_value=httpx.Response(200, json={"data": [{"amount": {"value": "1.25", "currency": "USD"}}]})
    )
    snap = await AnthropicProvider(http_client, secret_store).get_snapshot(_cfg("anthropic"), START, END)
    assert snap.total_tokens == 30
    assert snap.period_cost == 1.25


# -- Qoder (Teams) -----------------------------------------------------
@respx.mock
async def test_qoder_teams_quota(http_client, secret_store):
    secret_store.set_secret("r", "key")
    respx.get("https://api.qoder.com/v1/organizations/org1/members/m1/quota").mock(
        return_value=httpx.Response(
            200,
            json={
                "planQuota": {"quotaSummary": {"usedValue": "1000", "limitValue": "2000", "unit": "credits"}},
                "totalQuota": {"quotaSummary": {"usedValue": "1000", "limitValue": "3000", "unit": "credits"}},
                "status": "active",
                "nextResetAt": "2026-08-01T00:00:00Z",
            },
        )
    )
    cfg = _cfg("qoder", organization_id="org1", member_id="m1")
    snap = await QoderCreditsProvider(http_client, secret_store).get_snapshot(cfg, START, END)
    assert snap.state == ProviderState.AVAILABLE
    assert snap.metric_kind == MetricKind.CREDITS
    assert snap.credits_limit == 3000
    assert snap.credits_used == 1000
    assert snap.credits_remaining == 2000
    assert snap.usage_percent == pytest.approx(33.333, abs=0.1)


@respx.mock
async def test_qoder_teams_restricted(http_client, secret_store):
    secret_store.set_secret("r", "key")
    respx.get("https://api.qoder.com/v1/organizations/org1/members/m1/quota").mock(
        return_value=httpx.Response(
            200,
            json={
                "totalQuota": {"quotaSummary": {"usedValue": "3000", "limitValue": "3000", "unit": "credits"}},
                "status": "restricted",
            },
        )
    )
    cfg = _cfg("qoder", organization_id="org1", member_id="m1")
    snap = await QoderCreditsProvider(http_client, secret_store).get_snapshot(cfg, START, END)
    assert snap.state == ProviderState.ERROR
    assert snap.error_message == "额度受限"


async def test_qoder_personal_manual(http_client, secret_store):
    cfg = _cfg(
        "qoder",
        options={"account_mode": "personal", "manual_credits_remaining": "420", "manual_updated_at": "2026-07-31T10:00:00"},
    )
    snap = await QoderCreditsProvider(http_client, secret_store).get_snapshot(cfg, START, END)
    assert snap.state == ProviderState.AVAILABLE
    assert snap.credits_remaining == 420


async def test_qoder_personal_no_data(http_client, secret_store):
    cfg = _cfg("qoder", options={"account_mode": "personal"})
    snap = await QoderCreditsProvider(http_client, secret_store).get_snapshot(cfg, START, END)
    assert snap.state == ProviderState.PARTIAL
    assert snap.error_message == "官方个人用量 API 暂未开放"


# -- Custom HTTP -------------------------------------------------------
@respx.mock
async def test_custom_http(http_client, secret_store):
    secret_store.set_secret("r", "key")
    respx.get("https://my.llm/api/me").mock(
        return_value=httpx.Response(200, json={"data": {"balance": "9.99", "total_tokens": 1234}})
    )
    cfg = _cfg(
        "custom_http",
        base_url="https://my.llm",
        options={"path": "api/me", "paths": {"balance": "data.balance", "total_tokens": "data.total_tokens"}, "currency": "USD"},
    )
    snap = await CustomHttpProvider(http_client, secret_store).get_snapshot(cfg, START, END)
    assert snap.state == ProviderState.AVAILABLE
    assert snap.balance == Decimal("9.99")
    assert snap.total_tokens == 1234


@respx.mock
async def test_custom_http_rejects_http(http_client, secret_store):
    secret_store.set_secret("r", "key")
    cfg = _cfg("custom_http", base_url="http://insecure.local", options={"paths": {"balance": "x"}})
    snap = await CustomHttpProvider(http_client, secret_store).get_snapshot(cfg, START, END)
    assert snap.state == ProviderState.PARTIAL
    assert "HTTPS" in snap.error_message


# -- Codex (local app-server JSON-RPC) -----------------------------------
_MOCK_CODEX_ACCOUNT = {
    "account": {"type": "personal", "email": "user@example.com", "planType": "plus"}
}

_MOCK_CODEX_LIMITS = {
    "rateLimitsByLimitId": {
        "codex": {
            "limitName": "Codex",
            "primary": {"usedPercent": 25, "windowDurationMins": 300, "resetsAt": 1785571200},
            "secondary": {"usedPercent": 40, "windowDurationMins": 10080, "resetsAt": 1786003200},
            "credits": 750,
        },
        "gpt5": {
            "limitName": "GPT-5",
            "primary": {"usedPercent": 60, "windowDurationMins": 360, "resetsAt": 1785574800},
            "secondary": {"usedPercent": 20, "windowDurationMins": 1440, "resetsAt": 1785657600},
        },
    },
    "rateLimitResetCredits": {"availableCount": 2, "credits": None},
}

_MOCK_CODEX_USAGE = {
    "summary": {
        "lifetimeTokens": 1234567,
        "peakDailyTokens": 50000,
        "currentStreakDays": 7,
        "longestStreakDays": 30,
    },
    "dailyUsageBuckets": [
        {"startDate": "2026-07-30", "tokens": 12000},
        {"startDate": "2026-07-31", "tokens": 15000},
    ],
}


def _mock_codex_server(
    monkeypatch, *, account=None, limits=None, usage=None, usage_error=None,
    usage_failures=0, limits_error=None,
):
    """Patch CodexAppServer so tests don't need an actual codex binary.

    ``usage_failures`` makes the first N ``get_token_usage`` calls raise a
    timeout NetworkUnavailableError (to exercise retry recovery).
    ``limits_error`` makes ``get_rate_limits`` always raise (to exercise the
    graceful-degradation path that keeps usage data when rate limits are flaky).
    """
    _failures_left = {"n": usage_failures}

    class _StubServer:
        def get_account(self):
            return account or _MOCK_CODEX_ACCOUNT

        def get_rate_limits(self):
            if limits_error is not None:
                raise limits_error
            return limits or _MOCK_CODEX_LIMITS

        def get_token_usage(self):
            if usage_error is not None:
                raise usage_error
            if _failures_left["n"] > 0:
                _failures_left["n"] -= 1
                raise NetworkUnavailableError(
                    "Codex 用量接口响应超时，Token 用量将在下次刷新时重试"
                )
            return usage or _MOCK_CODEX_USAGE

        def is_alive(self):
            return True

        def close(self):
            pass

    monkeypatch.setattr(
        "ai_token_monitor.infrastructure.providers.codex.CodexAppServer",
        lambda: _StubServer(),
    )


async def test_codex_snapshot_basic(http_client, secret_store, monkeypatch):
    _mock_codex_server(monkeypatch)
    cfg = _cfg("codex")
    snap = await CodexProvider(http_client, secret_store).get_snapshot(cfg, START, END)

    assert snap.provider_id == "p1"
    assert snap.metric_kind == MetricKind.USAGE
    # usage_percent is the worst (max) rate-limit window across all limit ids
    assert snap.usage_percent == 60
    # Codex exposes no plan credit balance; the reset-voucher count is NOT a
    # credits balance and must never surface as credits_remaining.
    assert snap.credits_remaining is None
    assert snap.total_tokens == 1234567
    assert snap.plan_name == "ChatGPT Plus (user@example.com)"
    assert "可重置 2 次" in (snap.summary or "")
    assert len(snap.quota_windows) == 4  # 2 buckets × 2 windows each


async def test_codex_snapshot_fallback_limits(http_client, secret_store, monkeypatch):
    """Old-style single-bucket rateLimits should still work."""
    limits = {
        "rateLimits": {
            "limitId": "codex",
            "primary": {"usedPercent": 50, "windowDurationMins": 300, "resetsAt": 1785571200},
            "secondary": None,
        }
    }
    _mock_codex_server(monkeypatch, limits=limits)
    cfg = _cfg("codex")
    snap = await CodexProvider(http_client, secret_store).get_snapshot(cfg, START, END)
    assert snap.usage_percent == 50
    assert len(snap.quota_windows) == 1


async def test_codex_snapshot_high_usage_warning(http_client, secret_store, monkeypatch):
    limits = {
        "rateLimitsByLimitId": {
            "codex": {
                "primary": {"usedPercent": 80, "windowDurationMins": 300, "resetsAt": 1785571200},
            }
        }
    }
    _mock_codex_server(monkeypatch, limits=limits)
    cfg = _cfg("codex")
    snap = await CodexProvider(http_client, secret_store).get_snapshot(cfg, START, END)
    assert snap.state == ProviderState.PARTIAL


async def test_codex_snapshot_alert(http_client, secret_store, monkeypatch):
    limits = {
        "rateLimitsByLimitId": {
            "codex": {
                "primary": {"usedPercent": 95, "windowDurationMins": 300, "resetsAt": 1785571200},
            }
        }
    }
    _mock_codex_server(monkeypatch, limits=limits)
    cfg = _cfg("codex")
    snap = await CodexProvider(http_client, secret_store).get_snapshot(cfg, START, END)
    assert snap.state == ProviderState.RATE_LIMITED


async def test_codex_cli_not_found(http_client, secret_store, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    from ai_token_monitor.domain.enums import ConnectionStatus

    cfg = _cfg("codex")
    result = await CodexProvider(http_client, secret_store).test_connection(cfg)
    assert result.status == ConnectionStatus.UNSUPPORTED
    assert "未找到 Codex CLI" in result.message


async def test_codex_usage_alternate_token_fields(http_client, secret_store, monkeypatch):
    """某些 codex 版本/账号使用 totalTokens/tokens 而非 lifetimeTokens。"""
    usage = {
        "summary": {
            "totalTokens": 9876543,
            "currentStreakDays": 3,
        },
        "dailyUsageBuckets": [],
    }
    _mock_codex_server(monkeypatch, usage=usage)
    cfg = _cfg("codex")
    snap = await CodexProvider(http_client, secret_store).get_snapshot(cfg, START, END)
    assert snap.total_tokens == 9876543
    assert "累计 Token: 9,876,543" in (snap.summary or "")


async def test_codex_usage_missing_tokens(http_client, secret_store, monkeypatch):
    """account/usage/read 未返回任何 Token 字段时应在 summary 给出提示。"""
    usage = {"summary": {"peakDailyTokens": 1000}}
    _mock_codex_server(monkeypatch, usage=usage)
    cfg = _cfg("codex")
    snap = await CodexProvider(http_client, secret_store).get_snapshot(cfg, START, END)
    assert snap.total_tokens is None
    assert "未返回累计 Tokens" in (snap.summary or "")


async def test_codex_usage_unavailable(http_client, secret_store, monkeypatch):
    """account/usage/read 返回 -32603 token usage 不可用时应在 summary 友好提示。"""
    err = UnsupportedOperationError(
        "当前 Codex 账号/登录方式暂不支持读取 Token 用量。\n"
        "若使用 API Key 登录，请改用 ChatGPT 账号登录 Codex CLI。"
    )
    _mock_codex_server(monkeypatch, usage_error=err)
    cfg = _cfg("codex")
    snap = await CodexProvider(http_client, secret_store).get_snapshot(cfg, START, END)
    assert snap.state == ProviderState.AVAILABLE
    assert "暂不支持读取 Token 用量" in (snap.summary or "")


async def test_codex_usage_timeout(http_client, secret_store, monkeypatch):
    """account/usage/read 返回 -32603 timed out 时应提示超时而非账号不支持。"""
    err = NetworkUnavailableError(
        "Codex 用量接口响应超时，Token 用量将在下次刷新时重试"
    )
    _mock_codex_server(monkeypatch, usage_error=err)
    cfg = _cfg("codex")
    snap = await CodexProvider(http_client, secret_store).get_snapshot(cfg, START, END)
    assert snap.state == ProviderState.AVAILABLE
    assert "响应超时" in (snap.summary or "")
    assert "下次刷新时重试" in (snap.summary or "")


async def test_codex_usage_timeout_retry_recovers(http_client, secret_store, monkeypatch):
    """account/usage/read 间歇性超时后应重试成功，而不是丢数据。"""
    _mock_codex_server(monkeypatch, usage_failures=2)
    cfg = _cfg("codex")
    snap = await CodexProvider(http_client, secret_store).get_snapshot(cfg, START, END)
    assert snap.total_tokens == 1234567
    assert "累计 Token: 1,234,567" in (snap.summary or "")


async def test_codex_usage_cache_on_failure(http_client, secret_store, monkeypatch):
    """account/usage/read 持续失败时应降级使用上次缓存的 total_tokens。

    场景：第一次刷新成功（缓存 total_tokens），第二次刷新 usage 接口
    持续超时——快照应保留缓存的 token 数，UI 和统计图表不丢失数据。
    """
    call_count = {"n": 0}

    class _StubServer:
        def get_account(self):
            return _MOCK_CODEX_ACCOUNT

        def get_rate_limits(self):
            return _MOCK_CODEX_LIMITS

        def get_token_usage(self):
            call_count["n"] += 1
            if call_count["n"] == 1:
                return _MOCK_CODEX_USAGE
            raise NetworkUnavailableError("Codex 用量接口响应超时，Token 用量将在下次刷新时重试")

        def is_alive(self):
            return True

        def close(self):
            pass

    monkeypatch.setattr(
        "ai_token_monitor.infrastructure.providers.codex.CodexAppServer",
        lambda: _StubServer(),
    )

    provider = CodexProvider(http_client, secret_store)
    cfg = _cfg("codex")

    # 第一次刷新：usage 读取成功，缓存 total_tokens=1234567
    snap1 = await provider.get_snapshot(cfg, START, END)
    assert snap1.total_tokens == 1234567
    assert snap1.state == ProviderState.AVAILABLE

    # 第二次刷新：usage 持续超时——应降级使用缓存的 total_tokens
    snap2 = await provider.get_snapshot(cfg, START, END)
    assert snap2.state == ProviderState.AVAILABLE
    assert snap2.total_tokens == 1234567  # from cache
    assert "累计 Token: 1,234,567" in (snap2.summary or "")
    assert "响应超时" in (snap2.summary or "")


async def test_codex_snapshot_rate_limits_degraded(http_client, secret_store, monkeypatch):
    """rateLimits 重试后仍失败时应降级：保留用量数据，不把整个快照打成 ERROR。"""
    err = NetworkUnavailableError(
        "Codex 后端接口临时不可用（已自动重试）: failed to fetch codex rate limits"
    )
    _mock_codex_server(monkeypatch, limits_error=err)
    cfg = _cfg("codex")
    snap = await CodexProvider(http_client, secret_store).get_snapshot(cfg, START, END)
    assert snap.state == ProviderState.AVAILABLE
    assert snap.total_tokens == 1234567
    assert snap.usage_percent is None
    assert snap.quota_windows == ()
    assert "临时不可用" in (snap.summary or "")
    assert "累计 Token: 1,234,567" in (snap.summary or "")


def test_codex_map_jsonrpc_token_usage_unavailable():
    """-32603 token usage 不可用应映射为 UnsupportedOperationError。"""
    exc = CodexAppServer._map_jsonrpc_error(
        -32603, "token usage unavailable for your account", "account/usage/read"
    )
    assert isinstance(exc, UnsupportedOperationError)
    assert "暂不支持读取 Token 用量" in str(exc)


def test_codex_map_jsonrpc_token_usage_timed_out():
    """-32603 token usage timed out 应映射为 NetworkUnavailableError。"""
    exc = CodexAppServer._map_jsonrpc_error(
        -32603, "token usage profile fetch timed out", "account/usage/read"
    )
    assert isinstance(exc, NetworkUnavailableError)
    assert "响应超时" in str(exc)
    assert "下次刷新时重试" in str(exc)


def test_codex_map_jsonrpc_upstream_fetch_failure():
    """-32603 failed to fetch ... error sending request 应为瞬时错误以便重试。"""
    exc = CodexAppServer._map_jsonrpc_error(
        -32603,
        "failed to fetch codex rate limits:\n error sending request for url "
        "(https://chatgpt.com/backend-api/wham/usage)",
        "account/rateLimits/read",
    )
    assert isinstance(exc, NetworkUnavailableError)
    assert "临时不可用" in str(exc)
