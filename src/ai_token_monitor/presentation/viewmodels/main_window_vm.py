"""Main window view model (spec §7)."""

from __future__ import annotations

import asyncio

from PySide6.QtCore import QObject, Signal

from ai_token_monitor.application.commands import AppCommands
from ai_token_monitor.application.snapshot_service import SnapshotService
from ai_token_monitor.domain.config import AppSettings
from ai_token_monitor.presentation.viewmodels.provider_card_vm import (
    ProviderCardViewModel,
)


class MainWindowViewModel(QObject):
    snapshots_changed = Signal()

    def __init__(
        self,
        commands: AppCommands,
        snapshots: SnapshotService,
        settings: AppSettings,
    ) -> None:
        super().__init__()
        self._commands = commands
        self._snapshots = snapshots
        self._settings = settings

    @property
    def settings(self) -> AppSettings:
        return self._settings

    def decimal_places(self) -> int:
        return self._settings.decimal_places

    def build_cards(self) -> list[ProviderCardViewModel]:
        cards: list[ProviderCardViewModel] = []
        for config in self._commands.list_providers():
            snap = self._snapshots.get(config.id)
            if snap is None:
                self._commands._logger.debug("build_cards: %s has no snapshot", config.id)
            cards.append(
                ProviderCardViewModel(config, snap, decimal_places=self.decimal_places())
            )
        return cards

    def refresh(self) -> None:
        asyncio.ensure_future(self._refresh())

    async def _refresh(self) -> None:
        await self._commands.refresh_now()
        self.snapshots_changed.emit()

    def refresh_one(self, provider_id: str) -> None:
        asyncio.ensure_future(self._refresh_one(provider_id))

    async def _refresh_one(self, provider_id: str) -> None:
        await self._commands.refresh_one(provider_id)
        self.snapshots_changed.emit()
