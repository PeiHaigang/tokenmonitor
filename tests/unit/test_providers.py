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
from ai_token_monitor.infrastructure.providers import (
    AnthropicProvider,
    CodexProvider,
    CustomHttpProvider,
    DeepSeekProvider,
    OpenAIProvider,
    QoderCreditsProvider,
    SiliconFlowProvider,
)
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
    }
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


def _mock_codex_server(monkeypatch, *, account=None, limits=None, usage=None):
    """Patch CodexAppServer so tests don't need an actual codex binary."""

    class _StubServer:
        def get_account(self):
            return account or _MOCK_CODEX_ACCOUNT

        def get_rate_limits(self):
            return limits or _MOCK_CODEX_LIMITS

        def get_token_usage(self):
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
    assert snap.metric_kind == MetricKind.CREDITS
    assert snap.usage_percent == 25  # primary window
    assert snap.credits_remaining == Decimal(750)
    assert snap.total_tokens == 1234567
    assert snap.plan_name == "ChatGPT Plus (user@example.com)"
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
