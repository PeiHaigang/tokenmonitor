"""Application coordinator: wires window, tray, timer, status-bar and dialogs (spec §7, §10)."""

from __future__ import annotations

import logging

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from ai_token_monitor.application.commands import AppCommands
from ai_token_monitor.application.snapshot_service import SnapshotService
from ai_token_monitor.domain.config import AppSettings
from ai_token_monitor.infrastructure.settings_store import SettingsStore
from ai_token_monitor.presentation.dialogs.about_dialog import AboutDialog
from ai_token_monitor.presentation.themes.theme import apply_theme
from ai_token_monitor.presentation.tray.tray_icon import TrayIcon
from ai_token_monitor.presentation.viewmodels.main_window_vm import MainWindowViewModel
from ai_token_monitor.presentation.widgets.status_bar import StatusBarWindow
from ai_token_monitor.presentation.windows.main_window import MainWindow
from ai_token_monitor.presentation.windows.settings_window import SettingsWindow
from ai_token_monitor.presentation.windows.stats_window import StatsWindow


class App:
    def __init__(
        self,
        qt_app: QApplication,
        commands: AppCommands,
        settings_store: SettingsStore,
        snapshots: SnapshotService,
        logger: logging.Logger,
        paths: object,
        start_hidden: bool = False,
    ) -> None:
        self.qt_app = qt_app
        self.commands = commands
        self.settings_store = settings_store
        self.snapshots = snapshots
        self.logger = logger
        self.paths = paths
        self._settings = commands.settings
        self._settings_window: SettingsWindow | None = None
        self._stats_window: StatsWindow | None = None

        qt_app.setQuitOnLastWindowClosed(False)
        self._resolved_theme = apply_theme(qt_app, self._settings.theme)

        self.vm = MainWindowViewModel(commands, snapshots, self._settings)
        self.window = MainWindow(
            vm=self.vm,
            commands=commands,
            snapshots=snapshots,
            settings=self._settings,
            on_open_settings=self._open_settings,
            on_open_about=self._open_about,
            on_open_stats=self._open_stats,
            on_hide=self._hide,
        )
        self.tray = TrayIcon(
            parent=self.window,
            on_toggle=self._toggle,
            on_refresh=self._refresh_now,
            on_settings=self._open_settings,
            on_about=self._open_about,
            on_stats=self._open_stats,
            on_quit=self._quit,
        )

        # Status-bar window (compact LCD dockable strip)
        self.status_bar = StatusBarWindow(
            edge=self._settings.status_bar_edge,
            carousel_seconds=self._settings.status_bar_carousel_seconds,
        )
        self.status_bar.apply_theme(self._resolved_theme)
        self.status_bar.open_stats_requested.connect(self._open_stats)

        commands.add_refresh_listener(self._on_refresh_emitted)  # type: ignore[arg-type]

        self._timer = QTimer()
        self._timer.timeout.connect(self._refresh_now)
        self._start_timer()

        self.tray.show()
        if start_hidden or self._settings.start_hidden:
            self.window.set_visible(False)
        else:
            self.window.set_visible(True)

        # Show status bar if enabled
        if self._settings.status_bar_enabled:
            self.status_bar.show()
        else:
            self.status_bar.hide()

        self._refresh_now()

    # -- refresh loop ---------------------------------------------------
    def _start_timer(self) -> None:
        ms = int(self._settings.refresh_interval_minutes * 60 * 1000)
        self._timer.start(ms)

    def _refresh_now(self) -> None:
        self.vm.refresh()

    def _on_refresh_emitted(self, _snapshots: dict[str, object]) -> None:
        self.window._update_footer()
        self._update_tray_tooltip()
        self._update_status_bar()

    def _update_tray_tooltip(self) -> None:
        last = self.commands.last_refresh()
        text = f"AI Token Monitor\n上次刷新: {last.strftime('%H:%M:%S') if last else '—'}"
        self.tray.set_tooltip(text)

    # -- window visibility ---------------------------------------------
    def _toggle(self) -> None:
        if self.window.isVisible():
            self.window.set_visible(False)
        else:
            self.window.set_visible(True)

    def _hide(self) -> None:
        self.window.set_visible(False)

    # -- dialogs --------------------------------------------------------
    def _open_settings(self, _provider_id: str | None = None) -> None:
        self._settings_window = SettingsWindow(self.commands, parent=self.window)
        self._settings_window.applied.connect(self._on_settings_applied)
        self._settings_window.exec()

    def _on_settings_applied(self, settings: AppSettings) -> None:
        self._settings = settings
        self.vm._settings = settings
        self.window.apply_settings(settings)
        self._resolved_theme = apply_theme(self.qt_app, settings.theme)
        self.status_bar.apply_theme(self._resolved_theme)
        self._apply_status_bar_settings(settings)
        self._start_timer()

    def _apply_status_bar_settings(self, settings: AppSettings) -> None:
        if settings.status_bar_enabled:
            self.status_bar.set_edge(settings.status_bar_edge)
            self.status_bar.set_carousel_interval(settings.status_bar_carousel_seconds)
            self.status_bar.show()
        else:
            self.status_bar.hide()
        self._update_status_bar()

    def _update_status_bar(self) -> None:
        cards = self.vm.build_cards()
        self.status_bar.set_cards(cards)

    def _open_about(self) -> None:
        AboutDialog(self.window).exec()

    def _open_stats(self) -> None:
        if self._stats_window is not None and self._stats_window.isVisible():
            self._stats_window.raise_()
            self._stats_window.activateWindow()
            return
        # Window was closed or never created — create a fresh instance
        # to avoid stale-state crashes (e.g. deleted summary widgets,
        # removed refresh listeners, invalid platform-window state).
        self._stats_window = StatsWindow(self.commands, parent=self.window)
        self._stats_window.show()
        self._stats_window.raise_()
        self._stats_window.activateWindow()

    def _quit(self) -> None:
        self.logger.info("quit requested")
        self.qt_app.quit()
