"""Usage statistics: sample building, usage math, and history store."""

from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

from ai_token_monitor.domain.calculations import build_usage_sample, daily_usage, interval_usage, period_usage
from ai_token_monitor.domain.enums import MetricKind, ProviderState, SpendDirection
from ai_token_monitor.domain.models import ProviderSnapshot, UsageSample
from ai_token_monitor.infrastructure.usage_history_store import UsageHistoryStore


def _snap(**kwargs) -> ProviderSnapshot:
    base = dict(
        provider_id="p1",
        display_name="Test",
        state=ProviderState.AVAILABLE,
        metric_kind=MetricKind.BALANCE,
        updated_at=datetime.now(),
    )
    base.update(kwargs)
    return ProviderSnapshot(**base)


# -- build_usage_sample ----------------------------------------------------
def test_balance_sample_decrease():
    snap = _snap(metric_kind=MetricKind.BALANCE, balance=Decimal("86.42"), currency="CNY")
    s = build_usage_sample("p1", snap)
    assert s is not None
    assert s.value == Decimal("86.42")
    assert s.direction == SpendDirection.DECREASE
    assert s.currency == "CNY"


def test_budget_sample_increase():
    snap = _snap(metric_kind=MetricKind.BUDGET, period_cost=Decimal("12.50"), currency="USD")
    s = build_usage_sample("p1", snap)
    assert s is not None
    assert s.value == Decimal("12.50")
    assert s.direction == SpendDirection.INCREASE


def test_credits_sample_prefers_used_then_remaining():
    used = _snap(metric_kind=MetricKind.CREDITS, credits_used=Decimal("30"), credits_remaining=Decimal("70"))
    s = build_usage_sample("p1", used)
    assert s is not None and s.value == Decimal("30") and s.direction == SpendDirection.INCREASE

    remaining = _snap(metric_kind=MetricKind.CREDITS, credits_remaining=Decimal("70"))
    s2 = build_usage_sample("p1", remaining)
    assert s2 is not None and s2.value == Decimal("70") and s2.direction == SpendDirection.DECREASE


def test_usage_sample_tokens():
    snap = _snap(metric_kind=MetricKind.USAGE, total_tokens=1234)
    s = build_usage_sample("p1", snap)
    assert s is not None
    assert s.value == Decimal("1234")
    assert s.direction == SpendDirection.INCREASE


def test_sample_none_for_error_or_missing():
    assert build_usage_sample("p1", _snap(state=ProviderState.OFFLINE, balance=Decimal("1"))) is None
    assert build_usage_sample("p1", _snap(metric_kind=MetricKind.BALANCE, balance=None)) is None
    assert build_usage_sample("p1", _snap(metric_kind=MetricKind.UNAVAILABLE)) is None


# -- usage math ------------------------------------------------------------
def test_interval_usage_sign():
    bal = lambda v: UsageSample("p", datetime.now(), MetricKind.BALANCE, Decimal(str(v)), SpendDirection.DECREASE)
    bud = lambda v: UsageSample("p", datetime.now(), MetricKind.BUDGET, Decimal(str(v)), SpendDirection.INCREASE)

    assert interval_usage(bal(100), bal(80)) == Decimal("20")      # spend drops balance
    assert interval_usage(bal(80), bal(100)) == Decimal("-20")    # top-up
    assert interval_usage(bud(10), bud(25)) == Decimal("15")      # cost accumulates


def test_period_usage_net():
    bal = lambda v: UsageSample("p", datetime.now(), MetricKind.BALANCE, Decimal(str(v)), SpendDirection.DECREASE)
    samples = [bal(100), bal(80), bal(60)]
    assert period_usage(samples) == Decimal("40")
    assert period_usage([bal(100)]) is None


def test_interval_usage_credits_uses_percentage_points():
    def cr(value, pct=None):
        kwargs = {}
        if pct is not None:
            kwargs["usage_percent"] = Decimal(str(pct))
        return UsageSample(
            "p", datetime.now(), MetricKind.CREDITS, Decimal(str(value)),
            SpendDirection.DECREASE, **kwargs
        )

    # 80% remaining -> 70% remaining => usedPercent 20 -> 30 = 10pp consumed
    assert interval_usage(cr(100, 20), cr(90, 30)) == Decimal("10.0")
    # reset / top-up
    assert interval_usage(cr(90, 30), cr(100, 20)) == Decimal("-10.0")
    # falls back to raw credits when usage_percent is missing
    assert interval_usage(cr(100, None), cr(90, None)) == Decimal("10")


def test_period_usage_credits_uses_percentage_points():
    def cr(value, pct):
        return UsageSample(
            "p", datetime.now(), MetricKind.CREDITS, Decimal(str(value)),
            SpendDirection.DECREASE, usage_percent=Decimal(str(pct)),
        )

    samples = [cr(100, 20), cr(95, 25), cr(90, 30)]
    assert period_usage(samples) == Decimal("10.0")


# -- history store ---------------------------------------------------------
def _sample(value: str, when: datetime, kind=MetricKind.BALANCE) -> UsageSample:
    return UsageSample("p1", when, kind, Decimal(value), SpendDirection.DECREASE, "CNY")


def test_store_record_and_read(tmp_path):
    store = UsageHistoryStore(tmp_path / "usage.json", retention_days=90)
    now = datetime.now()
    store.record_samples([_sample("100", now - timedelta(hours=2)), _sample("80", now)])
    history = store.get_history("p1")
    assert len(history) == 2
    assert history[0].value == Decimal("100")
    assert store.list_providers() == ["p1"]


def test_store_since_filter(tmp_path):
    store = UsageHistoryStore(tmp_path / "usage.json", retention_days=90)
    now = datetime.now()
    store.record_samples([_sample("100", now - timedelta(hours=5)), _sample("80", now - timedelta(minutes=30))])
    recent = store.get_history("p1", since=now - timedelta(hours=1))
    assert [s.value for s in recent] == [Decimal("80")]


def test_store_persists_and_prunes(tmp_path):
    path = tmp_path / "usage.json"
    store = UsageHistoryStore(path, retention_days=1)
    now = datetime.now()
    store.record_samples([_sample("100", now - timedelta(days=10)), _sample("80", now)])
    # reload from disk (new instance, same file)
    reloaded = UsageHistoryStore(path, retention_days=1)
    assert [s.value for s in reloaded.get_history("p1")] == [Decimal("80")]


def test_store_clear(tmp_path):
    store = UsageHistoryStore(tmp_path / "usage.json", retention_days=90)
    store.record_samples([_sample("100", datetime.now())])
    store.clear("p1")
    assert store.get_history("p1") == []


# -- daily_usage ------------------------------------------------------------
def _day_sample(value: str, day: int, month: int = 8, year: int = 2026) -> UsageSample:
    return UsageSample(
        "p1", datetime(year, month, day, 12, 0), MetricKind.BALANCE,
        Decimal(value), SpendDirection.DECREASE, "CNY",
    )


def test_daily_usage_sums_by_day():
    samples = [
        _day_sample("100", 1), _day_sample("90", 1),   # day 1 spends 10
        _day_sample("80", 2), _day_sample("70", 2),    # day 2 spends 20 (10 + 10)
        _day_sample("60", 5),                          # day 5 spends 10 (vs day 2)
    ]
    daily = daily_usage(samples, year=2026, month=8)
    assert len(daily) == 31
    assert daily[0] == Decimal("10")
    assert daily[1] == Decimal("20")
    assert daily[4] == Decimal("10")
    assert daily[2] == Decimal("0")
    assert daily[3] == Decimal("0")
    assert sum(daily, Decimal("0")) == Decimal("40")


def test_daily_usage_ignores_other_months():
    samples = [_day_sample("100", 31, month=7), _day_sample("90", 1, month=8)]
    aug = daily_usage(samples, year=2026, month=8)
    assert aug[0] == Decimal("10")      # 100 -> 90 attributed to Aug 1
    jul = daily_usage(samples, year=2026, month=7)
    assert jul[30] == Decimal("0")      # only one sample in July -> no interval
    assert sum(jul, Decimal("0")) == Decimal("0")


def test_daily_usage_month_length():
    feb = daily_usage([_day_sample("10", 15, month=2, year=2024)], year=2024, month=2)
    assert len(feb) == 29           # 2024 is a leap year
    nov = daily_usage([_day_sample("10", 15, month=11)], year=2026, month=11)
    assert len(nov) == 30
