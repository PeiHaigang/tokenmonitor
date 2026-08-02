"""In-memory snapshot store with last-good-value merge (spec §9.4)."""

from __future__ import annotations

import logging
from datetime import datetime

from ai_token_monitor.domain.config import ProviderConfig
from ai_token_monitor.domain.enums import ProviderState
from ai_token_monitor.domain.models import ProviderSnapshot
from ai_token_monitor.infrastructure.cache_store import CacheStore

# Error-ish states that should keep the last good numeric values.
_KEEP_LAST_GOOD = {
    ProviderState.ERROR,
    ProviderState.OFFLINE,
    ProviderState.PARTIAL,
    ProviderState.RATE_LIMITED,
    ProviderState.UNAUTHORIZED,
}


class SnapshotService:
    def __init__(self, cache_store: CacheStore) -> None:
        self._cache = cache_store
        self._snapshots: dict[str, ProviderSnapshot] = cache_store.load()
        self._logger = logging.getLogger("ai_token_monitor.snapshots")

    def get(self, provider_id: str) -> ProviderSnapshot | None:
        return self._snapshots.get(provider_id)

    def all(self) -> dict[str, ProviderSnapshot]:
        return dict(self._snapshots)

    def placeholder(self, config: ProviderConfig) -> ProviderSnapshot:
        return ProviderSnapshot(
            provider_id=config.id,
            display_name=config.display_name,
            state=ProviderState.NOT_CONFIGURED,
            metric_kind=_placeholder_metric(config),
            error_message="尚未刷新" if config.enabled else "已禁用",
            updated_at=datetime.now(),
        )

    def update(self, snapshot: ProviderSnapshot) -> None:
        self._logger.debug(
            "update snapshot %s -> state=%s metric=%s",
            snapshot.provider_id,
            snapshot.state,
            snapshot.metric_kind,
        )
        last = self._snapshots.get(snapshot.provider_id)
        if (
            snapshot.state in _KEEP_LAST_GOOD
            and last is not None
            and last.state != ProviderState.NOT_CONFIGURED
        ):
            merged = last.with_error(snapshot.state, snapshot.error_message)
            self._snapshots[snapshot.provider_id] = merged
        else:
            self._snapshots[snapshot.provider_id] = snapshot
        self._cache.save(self._snapshots)

    def update_many(self, snapshots: list[ProviderSnapshot]) -> None:
        for snap in snapshots:
            self.update(snap)

    def reset(self) -> None:
        self._snapshots.clear()
        self._cache.clear()


def _placeholder_metric(config: ProviderConfig):
    from ai_token_monitor.domain.enums import MetricKind

    mapping = {
        "deepseek": MetricKind.BALANCE,
        "siliconflow": MetricKind.BALANCE,
        "openai": MetricKind.BUDGET,
        "anthropic": MetricKind.BUDGET,
        "qoder": MetricKind.CREDITS,
        "codex": MetricKind.CREDITS,
        "custom_http": MetricKind.BALANCE,
    }
    return mapping.get(config.provider_type, MetricKind.UNAVAILABLE)
