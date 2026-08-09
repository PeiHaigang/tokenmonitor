"""Persistent store of per-refresh usage samples (statistics feature).

Records the primary metric value of every provider at each refresh time so the
UI can plot usage trends over a configurable time window. Data lives in
``usage_history.json`` (one object keyed by provider id -> list of samples).

Pure local JSON persistence; no network, no secrets.
"""

from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from ai_token_monitor.domain.enums import MetricKind, SpendDirection
from ai_token_monitor.domain.models import UsageSample

logger = logging.getLogger("ai_token_monitor.usage_history")


def _serialize(sample: UsageSample) -> dict[str, Any]:
    result: dict[str, Any] = {
        "provider_id": sample.provider_id,
        "timestamp": sample.timestamp.isoformat(),
        "metric_kind": sample.metric_kind.value,
        "value": str(sample.value),
        "direction": sample.direction.value,
        "currency": sample.currency,
    }
    if sample.usage_percent is not None:
        result["usage_percent"] = sample.usage_percent
    if sample.is_percentage:
        result["is_percentage"] = True
    return result


def _deserialize(data: dict[str, Any]) -> UsageSample:
    return UsageSample(
        provider_id=data["provider_id"],
        timestamp=datetime.fromisoformat(data["timestamp"]),
        metric_kind=MetricKind(data["metric_kind"]),
        value=Decimal(data["value"]),
        direction=SpendDirection(data["direction"]),
        currency=data.get("currency"),
        usage_percent=data.get("usage_percent"),
        is_percentage=data.get("is_percentage", False),
    )


class UsageHistoryStore:
    """Append-only history of :class:`UsageSample` per provider, pruned by age."""

    def __init__(self, path: Path, retention_days: int = 90) -> None:
        self._path = path
        self._retention_days = max(1, int(retention_days))
        self._cache: dict[str, list[UsageSample]] | None = None
        self._lock = threading.Lock()

    # -- public API -------------------------------------------------------

    def record_samples(self, samples: list[UsageSample]) -> None:
        if not samples:
            return
        with self._lock:
            data = self._load_locked()
            for sample in samples:
                data.setdefault(sample.provider_id, []).append(sample)
            self._prune_locked(data)
            self._save_locked(data)

    def get_history(self, provider_id: str, since: datetime | None = None) -> list[UsageSample]:
        with self._lock:
            data = self._load_locked()
            items = list(data.get(provider_id, []))
        if since is not None:
            items = [s for s in items if s.timestamp >= since]
        return sorted(items, key=lambda s: s.timestamp)

    def list_providers(self) -> list[str]:
        with self._lock:
            data = self._load_locked()
            return [pid for pid, items in data.items() if items]

    def clear(self, provider_id: str | None) -> None:
        with self._lock:
            data = self._load_locked()
            if provider_id is None:
                data.clear()
            else:
                data.pop(provider_id, None)
            self._save_locked(data)

    def set_retention_days(self, days: int) -> None:
        with self._lock:
            self._retention_days = max(1, int(days))
            data = self._load_locked()
            self._prune_locked(data)
            self._save_locked(data)

    # -- internals --------------------------------------------------------

    def _load_locked(self) -> dict[str, list[UsageSample]]:
        if self._cache is not None:
            return self._cache
        data: dict[str, list[UsageSample]] = {}
        if self._path.exists():
            try:
                raw = json.loads(self._path.read_text(encoding="utf-8"))
                for pid, items in raw.items():
                    data[pid] = [_deserialize(item) for item in items]
            except Exception:  # noqa: BLE001 - corrupt file -> start fresh
                logger.warning("usage_history.json 损坏，已重置")
        self._cache = data
        return data

    def _prune_locked(self, data: dict[str, list[UsageSample]]) -> None:
        cutoff = datetime.now() - timedelta(days=self._retention_days)
        for pid in list(data.keys()):
            kept = [s for s in data[pid] if s.timestamp >= cutoff]
            if kept:
                data[pid] = kept
            else:
                data.pop(pid, None)

    def _save_locked(self, data: dict[str, list[UsageSample]]) -> None:
        out = {pid: [_serialize(s) for s in samples] for pid, samples in data.items()}
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_name(self._path.name + ".tmp")
        tmp.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        self._path.unlink(missing_ok=True)
        tmp.replace(self._path)
