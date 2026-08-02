"""Settings persistence (spec §9.2).

Rules:
- UTF-8 JSON, Pydantic-validated, atomic write (temp + replace).
- On corruption: back up the broken file and continue with defaults.
- Config must never contain secrets.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from ai_token_monitor.domain.config import AppSettings

DEFAULT_SETTINGS = AppSettings()


class SettingsStore:
    def __init__(
        self,
        settings_file: Path,
        defaults: AppSettings | None = None,
    ) -> None:
        self._file = settings_file
        self._defaults = defaults or DEFAULT_SETTINGS

    def load(self) -> AppSettings:
        if not self._file.exists():
            return self._defaults.model_copy(deep=True)
        try:
            raw = json.loads(self._file.read_text(encoding="utf-8"))
            return AppSettings.model_validate(raw)
        except (json.JSONDecodeError, ValueError) as exc:
            self._backup_corrupt(exc)
            return self._defaults.model_copy(deep=True)

    def save(self, settings: AppSettings) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        payload = settings.model_dump(mode="json")
        tmp = self._file.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self._file)

    def update(self, mutator: Callable[[AppSettings], None]) -> AppSettings:
        current = self.load()
        mutator(current)
        self.save(current)
        return current

    def _backup_corrupt(self, exc: Exception) -> None:
        import contextlib

        try:
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            backup = self._file.with_name(f"settings.corrupt.{stamp}.json")
            shutil.copy2(self._file, backup)
        except OSError:
            pass
        with contextlib.suppress(OSError):
            self._file.unlink()
