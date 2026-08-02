"""Local cache of last successful snapshots (spec §9.4).

Rules:
- Never cache API keys, cookies, authorization, emails, org IDs or raw responses.
- Cache is just ``{provider_id: ProviderSnapshot}`` plus version + saved time.
"""

from __future__ import annotations

import json
from dataclasses import asdict, fields
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from ai_token_monitor.domain.enums import MetricKind, ProviderState
from ai_token_monitor.domain.models import ProviderSnapshot, QuotaWindow

CACHE_VERSION = 1


def _dt_to_str(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _str_to_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    return datetime.fromisoformat(value)


def _snapshot_to_dict(snap: ProviderSnapshot) -> dict[str, Any]:
    data = asdict(snap)
    data["state"] = snap.state.value if isinstance(snap.state, ProviderState) else snap.state
    data["metric_kind"] = (
        snap.metric_kind.value if isinstance(snap.metric_kind, MetricKind) else snap.metric_kind
    )
    for key in (
        "balance",
        "credits_limit",
        "credits_used",
        "credits_remaining",
        "period_cost",
        "budget",
        "remaining_budget",
    ):
        if data.get(key) is not None:
            data[key] = str(data[key])
    data["reset_at"] = _dt_to_str(snap.reset_at)
    data["updated_at"] = _dt_to_str(snap.updated_at)
    windows = []
    for w in snap.quota_windows:
        wd = asdict(w)
        for key in ("limit", "used", "remaining"):
            if wd.get(key) is not None:
                wd[key] = str(wd[key])
        wd["reset_at"] = _dt_to_str(w.reset_at)
        windows.append(wd)
    data["quota_windows"] = windows
    return data


def _dict_to_snapshot(data: dict[str, Any]) -> ProviderSnapshot:
    def dec(key: str) -> Decimal | None:
        value = data.get(key)
        return Decimal(str(value)) if value is not None else None

    windows = []
    for wd in data.get("quota_windows", []):
        windows.append(
            QuotaWindow(
                window_id=wd["window_id"],
                display_name=wd["display_name"],
                limit=dec(wd["limit"]),
                used=dec(wd["used"]),
                remaining=dec(wd["remaining"]),
                usage_percent=wd.get("usage_percent"),
                reset_at=_str_to_dt(wd.get("reset_at")),
            )
        )
    _state_raw = data.get("state")
    _state = ProviderState(_state_raw) if isinstance(_state_raw, str) else _state_raw
    _metric_raw = data.get("metric_kind")
    _metric = MetricKind(_metric_raw) if isinstance(_metric_raw, str) else _metric_raw
    kwargs = {
        "provider_id": data["provider_id"],
        "display_name": data["display_name"],
        "state": _state,
        "metric_kind": _metric,
        "balance": dec("balance"),
        "currency": data.get("currency"),
        "credits_limit": dec("credits_limit"),
        "credits_used": dec("credits_used"),
        "credits_remaining": dec("credits_remaining"),
        "quota_windows": tuple(windows),
        "input_tokens": data.get("input_tokens"),
        "output_tokens": data.get("output_tokens"),
        "total_tokens": data.get("total_tokens"),
        "period_cost": dec("period_cost"),
        "budget": dec("budget"),
        "remaining_budget": dec("remaining_budget"),
        "usage_percent": data.get("usage_percent"),
        "plan_name": data.get("plan_name"),
        "reset_at": _str_to_dt(data.get("reset_at")),
        "updated_at": _str_to_dt(data.get("updated_at")),
        "is_estimated": data.get("is_estimated", False),
        "summary": data.get("summary"),
        "error_message": data.get("error_message"),
    }
    # Drop any keys not present in the dataclass (forward compatibility).
    valid = {f.name for f in fields(ProviderSnapshot)}
    kwargs = {k: v for k, v in kwargs.items() if k in valid}
    return ProviderSnapshot(**kwargs)


class CacheStore:
    def __init__(self, snapshots_file: Path) -> None:
        self._file = snapshots_file

    def load(self) -> dict[str, ProviderSnapshot]:
        if not self._file.exists():
            return {}
        try:
            raw = json.loads(self._file.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}
        if raw.get("version") != CACHE_VERSION:
            return {}
        result: dict[str, ProviderSnapshot] = {}
        for pid, snap in raw.get("snapshots", {}).items():
            try:
                result[pid] = _dict_to_snapshot(snap)
            except (KeyError, ValueError):
                continue
        return result

    def save(self, snapshots: dict[str, ProviderSnapshot]) -> None:
        payload = {
            "version": CACHE_VERSION,
            "saved_at": _dt_to_str(datetime.now()),
            "snapshots": {
                pid: _snapshot_to_dict(snap) for pid, snap in snapshots.items()
            },
        }
        self._file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._file.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self._file)

    def clear(self) -> None:
        if self._file.exists():
            self._file.unlink()
