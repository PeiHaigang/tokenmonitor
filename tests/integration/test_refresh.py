"""Refresh orchestration integration test (spec §7, §10)."""

from __future__ import annotations

import asyncio
import httpx
import respx

from ai_token_monitor.application.commands import AppCommands
from ai_token_monitor.application.provider_registry import ProviderRegistry
from ai_token_monitor.application.refresh_service import RefreshService
from ai_token_monitor.application.snapshot_service import SnapshotService
from ai_token_monitor.domain.config import AppSettings, ProviderConfig
from ai_token_monitor.domain.enums import ProviderState
from ai_token_monitor.infrastructure.cache_store import CacheStore
from ai_token_monitor.infrastructure.http_client import HttpClient
from ai_token_monitor.infrastructure.secret_store import InMemorySecretStore
from ai_token_monitor.infrastructure.settings_store import SettingsStore


def _build(tmp_path, providers):
    settings = AppSettings(providers=providers)
    settings_store = SettingsStore(tmp_path / "settings.json")
    settings_store.save(settings)
    secrets = InMemorySecretStore()
    for p in providers:
        secrets.set_secret(p.secret_reference, "key")
    http = HttpClient(use_system_proxy=False)
    snapshots = SnapshotService(CacheStore(tmp_path / "snap.json"))
    registry = ProviderRegistry(http, secrets, settings.providers)
    refresh = RefreshService(registry, snapshots)
    commands = AppCommands(settings_store, secrets, registry, refresh, snapshots)
    return commands


@respx.mock
def test_refresh_all(tmp_path):
    cfg = ProviderConfig(id="d1", provider_type="deepseek", display_name="DS", secret_reference="r")
    commands = _build(tmp_path, [cfg])
    respx.get("https://api.deepseek.com/user/balance").mock(
        return_value=httpx.Response(
            200,
            json={"is_available": True, "balance_infos": [{"currency": "CNY", "total_balance": "5.00", "granted_balance": "1", "topped_up_balance": "4"}]},
        )
    )
    result = asyncio.run(commands.refresh_now())
    assert result["d1"].state == ProviderState.AVAILABLE
    # snapshot persisted to cache and reloadable
    reloaded = commands.list_providers()
    assert reloaded[0].id == "d1"


@respx.mock
def test_refresh_error_keeps_last_good(tmp_path):
    cfg = ProviderConfig(id="d1", provider_type="deepseek", display_name="DS", secret_reference="r")
    commands = _build(tmp_path, [cfg])
    respx.get("https://api.deepseek.com/user/balance").mock(
        return_value=httpx.Response(200, json={"is_available": True, "balance_infos": [{"currency": "CNY", "total_balance": "5.00", "granted_balance": "0", "topped_up_balance": "5"}]})
    )
    asyncio.run(commands.refresh_now())
    # now simulate offline
    respx.get("https://api.deepseek.com/user/balance").mock(
        return_value=httpx.Response(200, json={"is_available": True, "balance_infos": [{"currency": "CNY", "total_balance": "5.00", "granted_balance": "0", "topped_up_balance": "5"}]})
    )
    respx.get("https://api.deepseek.com/user/balance").mock(side_effect=httpx.ConnectError("boom"))
    result = asyncio.run(commands.refresh_now())
    assert result["d1"].state == ProviderState.OFFLINE
    # last good numeric value is preserved in the snapshot store
    persisted = commands._snapshots.get("d1")
    assert persisted.balance == 5.00
