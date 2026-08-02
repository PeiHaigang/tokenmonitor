"""Calculations + snapshot merge tests."""

from __future__ import annotations

import pytest
from decimal import Decimal

from ai_token_monitor.application.snapshot_service import SnapshotService
from ai_token_monitor.domain.calculations import calculate_quota_remaining, calculate_remaining_budget, is_over_budget
from ai_token_monitor.domain.config import ProviderConfig
from ai_token_monitor.domain.enums import MetricKind, ProviderState
from ai_token_monitor.domain.models import ProviderSnapshot
from ai_token_monitor.infrastructure.cache_store import CacheStore


def test_remaining_budget_basic():
    rem, pct = calculate_remaining_budget(Decimal("10"), Decimal("3"))
    assert rem == 7
    assert pct == 30.0


def test_remaining_budget_over():
    rem, pct = calculate_remaining_budget(Decimal("10"), Decimal("13"))
    assert rem == 0
    assert pct == 130.0
    assert is_over_budget(Decimal("10"), Decimal("13"))


def test_remaining_budget_no_budget():
    rem, pct = calculate_remaining_budget(None, Decimal("3"))
    assert rem is None
    assert pct is None


def test_quota_remaining():
    rem, pct = calculate_quota_remaining(Decimal("3000"), Decimal("1000"))
    assert rem == 2000
    assert pct == pytest.approx(33.333, abs=0.1)


def test_cache_roundtrip(tmp_path):
    store = CacheStore(tmp_path / "snap.json")
    snap = ProviderSnapshot(
        provider_id="p1", display_name="DeepSeek", state=ProviderState.AVAILABLE,
        metric_kind=MetricKind.BALANCE, balance=Decimal("86.42"), currency="CNY",
        updated_at=None,
    )
    store.save({"p1": snap})
    loaded = store.load()
    assert "p1" in loaded
    assert loaded["p1"].balance == snap.balance
    assert loaded["p1"].currency == "CNY"


def test_snapshot_merge_keeps_last_good(tmp_path):
    store = CacheStore(tmp_path / "snap.json")
    service = SnapshotService(store)
    good = ProviderSnapshot(
        provider_id="p1", display_name="DeepSeek", state=ProviderState.AVAILABLE,
        metric_kind=MetricKind.BALANCE, balance=Decimal("86.42"), currency="CNY",
    )
    service.update(good)
    # error arrives -> keeps last good numbers, shows error
    err = good.with_error(ProviderState.OFFLINE, "网络不可达")
    service.update(err)
    merged = service.get("p1")
    assert merged.balance == Decimal("86.42")
    assert merged.state == ProviderState.OFFLINE
    assert merged.error_message == "网络不可达"
