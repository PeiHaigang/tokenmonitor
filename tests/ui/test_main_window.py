"""UI smoke tests (spec §7). Requires PySide6 + pytest-qt; run with
QT_QPA_PLATFORM=offscreen."""

from __future__ import annotations

import asyncio
import httpx
import respx

from ai_token_monitor.application.commands import AppCommands
from ai_token_monitor.application.provider_registry import ProviderRegistry
from ai_token_monitor.application.refresh_service import RefreshService
from ai_token_monitor.application.snapshot_service import SnapshotService
from ai_token_monitor.domain.config import AppSettings, ProviderConfig
from ai_token_monitor.infrastructure.cache_store import CacheStore
from ai_token_monitor.infrastructure.http_client import HttpClient
from ai_token_monitor.infrastructure.secret_store import InMemorySecretStore
from ai_token_monitor.infrastructure.settings_store import SettingsStore
from ai_token_monitor.presentation.viewmodels.main_window_vm import MainWindowViewModel
from ai_token_monitor.presentation.widgets.provider_card import ProviderCard


def _build(tmp_path):
    cfg = ProviderConfig(id="d1", provider_type="deepseek", display_name="DeepSeek", secret_reference="r")
    settings = AppSettings(providers=[cfg])
    settings_store = SettingsStore(tmp_path / "settings.json")
    settings_store.save(settings)
    secrets = InMemorySecretStore()
    secrets.set_secret("r", "key")
    http = HttpClient(use_system_proxy=False)
    snapshots = SnapshotService(CacheStore(tmp_path / "snap.json"))
    registry = ProviderRegistry(http, secrets, settings.providers)
    refresh = RefreshService(registry, snapshots)
    commands = AppCommands(settings_store, secrets, registry, refresh, snapshots)
    return commands


@respx.mock
def test_main_window_builds_cards(qtbot, tmp_path):
    commands = _build(tmp_path)
    respx.get("https://api.deepseek.com/user/balance").mock(
        return_value=httpx.Response(
            200,
            json={"is_available": True, "balance_infos": [{"currency": "CNY", "total_balance": "88.00", "granted_balance": "8", "topped_up_balance": "80"}]},
        )
    )
    vm = MainWindowViewModel(commands, commands._snapshots, commands.settings)
    asyncio.run(commands.refresh_now())
    cards = vm.build_cards()
    assert len(cards) == 1
    assert cards[0].primary_text() == "¥88.00"

    card = ProviderCard(cards[0])
    qtbot.add_widget(card)
    card.update()
    assert card.vm.config.display_name == "DeepSeek"
