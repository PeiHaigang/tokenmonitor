"""Refresh orchestration (spec §7, §10).

Runs all enabled providers concurrently, merges into the snapshot store, and
notifies listeners (the ViewModel). Application layer stays Qt-free: listeners
are plain callables.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Iterable
from datetime import datetime

from ai_token_monitor.application.provider_registry import ProviderRegistry
from ai_token_monitor.application.snapshot_service import SnapshotService
from ai_token_monitor.domain.calculations import build_usage_sample
from ai_token_monitor.domain.config import ProviderConfig
from ai_token_monitor.domain.enums import ProviderState
from ai_token_monitor.domain.models import ProviderSnapshot, UsageSample
from ai_token_monitor.domain.protocols import UsageHistoryRecorder

SnapshotListener = Callable[[dict[str, ProviderSnapshot]], None]


class RefreshService:
    def __init__(
        self,
        registry: ProviderRegistry,
        snapshots: SnapshotService,
        logger: logging.Logger | None = None,
        history: UsageHistoryRecorder | None = None,
    ) -> None:
        self._registry = registry
        self._snapshots = snapshots
        self._history = history
        self._logger = logger or logging.getLogger("ai_token_monitor.refresh")
        self._listeners: set[SnapshotListener] = set()
        self._refreshing = False
        self.last_refresh_at: datetime | None = None

    @staticmethod
    def _recordable(snapshot: ProviderSnapshot) -> UsageSample | None:
        """Build a usage sample when the snapshot carries fresh, usable data."""
        if snapshot.state not in (ProviderState.AVAILABLE, ProviderState.PARTIAL):
            return None
        return build_usage_sample(snapshot.provider_id, snapshot)

    # -- observation ----------------------------------------------------
    def add_listener(self, listener: SnapshotListener) -> None:
        self._listeners.add(listener)

    def remove_listener(self, listener: SnapshotListener) -> None:
        self._listeners.discard(listener)

    def _emit(self, snapshots: dict[str, ProviderSnapshot]) -> None:
        for listener in list(self._listeners):
            listener(snapshots)

    # -- refresh --------------------------------------------------------
    @staticmethod
    def _period() -> tuple[datetime, datetime]:
        now = datetime.now().astimezone()
        start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        return start, now

    async def refresh_all(self) -> dict[str, ProviderSnapshot]:
        if self._refreshing:
            self._logger.warning("Refresh already in progress; skipping")
            return {}
        self._refreshing = True
        try:
            configs = self._registry.enabled_configs()
            self._logger.info("refresh_all: %d enabled providers", len(configs))
            for c in configs:
                self._logger.debug("  - %s (%s)", c.id, c.provider_type)
            if not configs:
                self._emit({})
                self.last_refresh_at = datetime.now()
                return {}
            start, end = self._period()
            tasks = [self._fetch(c, start, end) for c in configs]
            gathered = await asyncio.gather(*tasks, return_exceptions=True)
            results: list[ProviderSnapshot] = []
            for idx, item in enumerate(gathered):
                config = configs[idx]
                if isinstance(item, asyncio.CancelledError):
                    raise item
                if isinstance(item, BaseException):
                    self._logger.error("fetch failed for %s: %s", config.id, item)
                    results.append(
                        self._snapshots.placeholder(config).with_error(
                            ProviderState.ERROR, f"刷新异常: {item}"
                        )
                    )
                    continue
                if item is None:
                    self._logger.warning("fetch returned None for %s", config.id)
                    continue
                results.append(item)
            if results:
                self._snapshots.update_many(results)
            mapping = {s.provider_id: s for s in results}
            self._record_usage(mapping.values())
            self.last_refresh_at = datetime.now()
            self._emit(mapping)
            return mapping
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            self._logger.exception("refresh_all failed: %s", exc)
            return {}
        finally:
            self._refreshing = False

    async def refresh_one(self, provider_id: str) -> ProviderSnapshot | None:
        config = self._registry.get_config(provider_id)
        if config is None or not config.enabled:
            return None
        start, end = self._period()
        snap = await self._fetch(config, start, end)
        self._snapshots.update(snap)
        self._record_usage([snap])
        self._emit({provider_id: snap})
        return snap

    def _record_usage(self, snapshots: Iterable[ProviderSnapshot]) -> None:
        if self._history is None:
            return
        samples = [
            s
            for snap in snapshots
            if snap is not None
            for s in [self._recordable(snap)]
            if s is not None
        ]
        if samples:
            self._history.record_samples(samples)

    async def _fetch(
        self, config: ProviderConfig, start: datetime, end: datetime
    ) -> ProviderSnapshot:
        try:
            provider = self._registry.get_provider(config)
            return await provider.get_snapshot(config, start, end)
        except asyncio.CancelledError:
            raise
        except BaseException as exc:  # noqa: BLE001
            self._logger.exception("provider %s failed: %s", config.id, exc)
            return self._snapshots.placeholder(config).with_error(
                ProviderState.ERROR, "刷新异常"
            )
