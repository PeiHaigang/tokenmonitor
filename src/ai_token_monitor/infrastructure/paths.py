"""Resolved application directories via platformdirs (spec §9.1)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from platformdirs import PlatformDirs


@dataclass(frozen=True, slots=True)
class AppPaths:
    config_dir: Path
    cache_dir: Path
    log_dir: Path
    data_dir: Path

    @property
    def settings_file(self) -> Path:
        return self.config_dir / "settings.json"

    @property
    def snapshots_file(self) -> Path:
        return self.cache_dir / "snapshots.json"

    @property
    def usage_history_file(self) -> Path:
        return self.data_dir / "usage_history.json"

    @property
    def log_file(self) -> Path:
        return self.log_dir / "ai-token-monitor.log"


def get_app_paths(
    appname: str = "AiTokenMonitor",
    appauthor: str = "Haiyue",
) -> AppPaths:
    dirs = PlatformDirs(
        appname=appname,
        appauthor=appauthor,
        roaming=False,
        ensure_exists=True,
    )
    return AppPaths(
        config_dir=Path(dirs.user_config_path),
        cache_dir=Path(dirs.user_cache_path),
        log_dir=Path(dirs.user_log_path),
        data_dir=Path(dirs.user_data_path),
    )
