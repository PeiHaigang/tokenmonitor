"""Settings + secret store tests (spec §9.2, §9.3)."""

from __future__ import annotations

from ai_token_monitor.domain.config import AppSettings, ProviderConfig
from ai_token_monitor.infrastructure.secret_store import InMemorySecretStore
from ai_token_monitor.infrastructure.settings_store import SettingsStore


def test_settings_defaults(tmp_path):
    store = SettingsStore(tmp_path / "settings.json")
    settings = store.load()
    assert isinstance(settings, AppSettings)
    assert settings.refresh_interval_minutes == 5
    assert settings.theme.value == "system"


def test_settings_save_load_roundtrip(tmp_path):
    store = SettingsStore(tmp_path / "settings.json")
    cfg = ProviderConfig(id="p1", provider_type="deepseek", display_name="DeepSeek")
    store.update(lambda s: s.providers.append(cfg))
    reloaded = store.load()
    assert reloaded.providers[0].id == "p1"


def test_settings_corruption_falls_back(tmp_path):
    f = tmp_path / "settings.json"
    f.write_text("{ this is not valid json", encoding="utf-8")
    store = SettingsStore(f)
    settings = store.load()
    assert isinstance(settings, AppSettings)


def test_inmemory_secret_store():
    store = InMemorySecretStore()
    store.set_secret("r", "secret-value")
    assert store.get_secret("r") == "secret-value"
    store.delete_secret("r")
    assert store.get_secret("r") is None
