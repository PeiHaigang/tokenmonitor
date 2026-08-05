"""Settings view model (spec §11)."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from ai_token_monitor.application.commands import AppCommands
from ai_token_monitor.domain.config import AppSettings


class SettingsViewModel(QObject):
    applied = Signal(object)

    def __init__(self, commands: AppCommands) -> None:
        super().__init__()
        self._commands = commands
        self._draft = commands.settings.model_copy(deep=True)

    @property
    def draft(self) -> AppSettings:
        return self._draft

    def set(self, **changes: object) -> None:
        for key, value in changes.items():
            if hasattr(self._draft, key):
                setattr(self._draft, key, value)

    def get(self, key: str) -> object:
        return getattr(self._draft, key, None)

    def apply(self) -> AppSettings:
        updated = self._commands.update_settings(lambda s: _merge(s, self._draft))
        self._draft = updated.model_copy(deep=True)
        self.applied.emit(updated)
        return updated


def _merge(target: AppSettings, source: AppSettings) -> None:
    _skip = {"providers", "primary_metric"}
    for field_name in source.model_fields:
        if field_name in _skip:
            continue
        setattr(target, field_name, getattr(source, field_name))
