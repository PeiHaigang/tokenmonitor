"""Use-case commands coordinating settings, secrets, registry and refresh.

The presentation layer calls these instead of touching infrastructure directly.
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Callable
from datetime import datetime
from typing import Any

from ai_token_monitor.application.provider_registry import ProviderRegistry
from ai_token_monitor.application.refresh_service import RefreshService, SnapshotListener
from ai_token_monitor.application.snapshot_service import SnapshotService
from ai_token_monitor.domain.config import AppSettings, ProviderConfig
from ai_token_monitor.domain.enums import ConnectionStatus, ProviderType
from ai_token_monitor.domain.models import ConnectionResult, UsageSample
from ai_token_monitor.domain.protocols import SecretResolver, UsageHistoryRecorder
from ai_token_monitor.infrastructure.http_client import HttpClient
from ai_token_monitor.infrastructure.providers import create_provider
from ai_token_monitor.infrastructure.settings_store import SettingsStore


class AppCommands:
    def __init__(
        self,
        settings_store: SettingsStore,
        secret_store: SecretResolver,
        registry: ProviderRegistry,
        refresh: RefreshService,
        snapshots: SnapshotService,
        history: UsageHistoryRecorder | None = None,
    ) -> None:
        self._settings_store = settings_store
        self._secrets = secret_store
        self._registry = registry
        self._refresh = refresh
        self._snapshots = snapshots
        self._history = history
        self._logger = logging.getLogger("ai_token_monitor.commands")
        self._settings = settings_store.load()
        self._registry.set_configs(self._settings.providers)
        if self._history is not None:
            self._history.set_retention_days(self._settings.usage_history_retention_days)

    @property
    def http_client(self) -> HttpClient:
        return self._registry.http_client

    # -- queries --------------------------------------------------------
    @property
    def settings(self) -> AppSettings:
        return self._settings

    def list_providers(self) -> list[ProviderConfig]:
        return self._registry.configs

    # -- settings -------------------------------------------------------
    def update_settings(self, mutator: Callable[[AppSettings], None]) -> AppSettings:
        mutator(self._settings)
        self._settings_store.save(self._settings)
        self._registry.set_configs(self._settings.providers)
        if self._history is not None:
            self._history.set_retention_days(self._settings.usage_history_retention_days)
        return self._settings

    # -- providers ------------------------------------------------------
    def upsert_provider(self, config: ProviderConfig, secret: str | None = None) -> ProviderConfig:
        if not config.secret_reference:
            config.secret_reference = f"prov.{config.id}"
        if secret is not None:
            self._secrets.set_secret(config.secret_reference, secret)

        providers = [p for p in self._settings.providers if p.id != config.id]
        providers.append(config)
        self._settings.providers = providers
        self._settings_store.save(self._settings)
        self._registry.set_configs(self._settings.providers)
        return config

    def remove_provider(self, provider_id: str) -> None:
        config = self._registry.get_config(provider_id)
        if config and config.secret_reference:
            try:
                self._secrets.delete_secret(config.secret_reference)
            except Exception as exc:  # noqa: BLE001
                self._logger.warning("delete secret failed: %s", exc)
        self._settings.providers = [
            p for p in self._settings.providers if p.id != provider_id
        ]
        self._settings_store.save(self._settings)
        self._registry.set_configs(self._settings.providers)

    async def test_provider(self, config: ProviderConfig) -> ConnectionResult:
        provider = create_provider(
            ProviderType(config.provider_type), self.http_client, self._secrets
        )
        try:
            return await provider.test_connection(config)
        except Exception as exc:  # noqa: BLE001
            self._logger.exception("test failed: %s", exc)
            return ConnectionResult(
                status=ConnectionStatus.UNKNOWN,
                message=str(exc) or "测试失败",
            )
        finally:
            # Clean up subprocess resources held by the throwaway provider
            # (e.g., Codex app-server) so they don't leak or interfere with
            # the registry's long-lived provider instance.
            close = getattr(provider, "close", None)
            if callable(close):
                with contextlib.suppress(Exception):
                    close()

    # -- refresh --------------------------------------------------------
    async def refresh_now(self) -> dict[str, Any]:
        return await self._refresh.refresh_all()

    async def refresh_one(self, provider_id: str) -> None:
        await self._refresh.refresh_one(provider_id)

    def last_refresh(self) -> datetime | None:
        return self._refresh.last_refresh_at

    def add_refresh_listener(self, listener: SnapshotListener) -> None:
        self._refresh.add_listener(listener)

    def remove_refresh_listener(self, listener: SnapshotListener) -> None:
        self._refresh.remove_listener(listener)

    # -- usage history (statistics) --------------------------------------
    def get_usage_history(
        self, provider_id: str, since: datetime | None = None
    ) -> list[UsageSample]:
        if self._history is None:
            return []
        return self._history.get_history(provider_id, since)

    def list_usage_providers(self) -> list[str]:
        if self._history is None:
            return []
        return self._history.list_providers()

    def clear_usage_history(self, provider_id: str | None) -> None:
        if self._history is not None:
            self._history.clear(provider_id)
