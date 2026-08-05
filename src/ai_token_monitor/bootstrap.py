"""Composition root (spec §9). Wires all layers together."""

from __future__ import annotations

from PySide6.QtWidgets import QApplication

from ai_token_monitor.application.commands import AppCommands
from ai_token_monitor.application.provider_registry import ProviderRegistry
from ai_token_monitor.application.refresh_service import RefreshService
from ai_token_monitor.application.snapshot_service import SnapshotService
from ai_token_monitor.infrastructure.cache_store import CacheStore
from ai_token_monitor.infrastructure.http_client import HttpClient
from ai_token_monitor.infrastructure.logging_setup import configure_logging
from ai_token_monitor.infrastructure.paths import AppPaths, get_app_paths
from ai_token_monitor.infrastructure.secret_store import KeyringSecretStore
from ai_token_monitor.infrastructure.settings_store import SettingsStore
from ai_token_monitor.infrastructure.usage_history_store import UsageHistoryStore
from ai_token_monitor.presentation.app import App


def create_application(
    qt_app: QApplication,
    *,
    start_hidden: bool = False,
) -> App:
    paths: AppPaths = get_app_paths()
    logger = configure_logging(paths.log_file)
    logger.info("starting AI Token Monitor; config=%s", paths.settings_file)

    settings_store = SettingsStore(paths.settings_file)
    settings = settings_store.load()

    secret_store = KeyringSecretStore()
    if not KeyringSecretStore.is_available():
        logger.warning("系统凭据库不可用：密钥将无法保存，请检查 Windows 凭据管理器")

    http_client = HttpClient(
        timeout_seconds=settings.network_timeout_seconds,
        use_system_proxy=settings.use_system_proxy,
    )
    cache_store = CacheStore(paths.snapshots_file)
    snapshots = SnapshotService(cache_store)

    usage_history = UsageHistoryStore(
        paths.usage_history_file, settings.usage_history_retention_days
    )

    registry = ProviderRegistry(http_client, secret_store, settings.providers)
    refresh = RefreshService(registry, snapshots, logger, history=usage_history)
    commands = AppCommands(
        settings_store, secret_store, registry, refresh, snapshots, history=usage_history
    )

    return App(
        qt_app,
        commands,
        settings_store,
        snapshots,
        logger,
        paths,
        start_hidden=start_hidden,
    )
