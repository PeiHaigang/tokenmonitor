"""Main floating window (spec §12)."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ai_token_monitor.application.commands import AppCommands
from ai_token_monitor.application.snapshot_service import SnapshotService
from ai_token_monitor.domain.config import AppSettings
from ai_token_monitor.presentation.behaviors.drag_behavior import WindowDragBehavior
from ai_token_monitor.presentation.dialogs.provider_editor import ProviderEditorDialog
from ai_token_monitor.presentation.viewmodels.main_window_vm import MainWindowViewModel
from ai_token_monitor.presentation.widgets.provider_card import ProviderCard


class MainWindow(QWidget):
    def __init__(
        self,
        vm: MainWindowViewModel,
        commands: AppCommands,
        snapshots: SnapshotService,
        settings: AppSettings,
        on_open_settings: Callable[[], None],
        on_open_about: Callable[[], None],
        on_open_stats: Callable[[], None],
        on_hide: Callable[[], None],
    ) -> None:
        super().__init__()
        self.vm = vm
        self._commands = commands
        self._snapshots = snapshots
        self._settings = settings
        self._on_open_settings = on_open_settings
        self._on_open_about = on_open_about
        self._on_open_stats = on_open_stats
        self._on_hide = on_hide

        self._cards: dict[str, ProviderCard] = {}

        self._init_window()
        self._build_ui()
        self._install_behaviors()

        vm.snapshots_changed.connect(self._rebuild)
        self._rebuild()

    # -- window setup ---------------------------------------------------
    def _init_window(self) -> None:
        flags = Qt.WindowType.FramelessWindowHint
        if self._settings.always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        else:
            flags |= Qt.WindowType.Widget
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMinimumWidth(280)
        self.resize(360, 520)
        self.setWindowOpacity(self._settings.opacity)

    def _install_behaviors(self) -> None:
        self._drag = WindowDragBehavior(self, lock_position=self._settings.lock_position)

    # -- ui -------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_header())

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._card_container = QWidget()
        self._card_layout = QVBoxLayout(self._card_container)
        self._card_layout.setContentsMargins(10, 10, 10, 10)
        self._card_layout.setSpacing(10)
        self._scroll.setWidget(self._card_container)

        root.addWidget(self._scroll, 1)
        root.addWidget(self._build_footer())

    def _build_header(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("Card")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(12, 6, 12, 6)
        title = QLabel("AI Token Monitor")
        title.setObjectName("Title")

        self._btn_settings = QPushButton("⚙")
        self._btn_settings.setObjectName("Icon")
        self._btn_settings.setFixedSize(26, 26)
        self._btn_settings.clicked.connect(self._on_open_settings)

        self._btn_refresh = QPushButton("↻")
        self._btn_refresh.setObjectName("Icon")
        self._btn_refresh.setFixedSize(26, 26)
        self._btn_refresh.clicked.connect(self._on_refresh)

        self._btn_hide = QPushButton("—")
        self._btn_hide.setObjectName("Icon")
        self._btn_hide.setFixedSize(26, 26)
        self._btn_hide.clicked.connect(self._on_hide)

        self._btn_stats = QPushButton("📊")
        self._btn_stats.setObjectName("Icon")
        self._btn_stats.setFixedSize(26, 26)
        self._btn_stats.setToolTip("使用统计")
        self._btn_stats.clicked.connect(self._on_open_stats)

        self._btn_close = QPushButton("✕")
        self._btn_close.setObjectName("Icon")
        self._btn_close.setFixedSize(26, 26)
        self._btn_close.clicked.connect(self._on_hide)

        layout.addWidget(title)
        layout.addStretch(1)
        layout.addWidget(self._btn_refresh)
        layout.addWidget(self._btn_stats)
        layout.addWidget(self._btn_settings)
        layout.addWidget(self._btn_hide)
        layout.addWidget(self._btn_close)
        return bar

    def _build_footer(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("Card")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(12, 6, 12, 6)
        self._footer_text = QLabel("")
        self._footer_text.setObjectName("Secondary")
        about = QPushButton("关于")
        about.setObjectName("Icon")
        about.setFixedSize(40, 22)
        about.clicked.connect(self._on_open_about)
        layout.addWidget(self._footer_text)
        layout.addStretch(1)
        layout.addWidget(about)
        self._update_footer()
        return bar

    # -- refresh / rebuild ---------------------------------------------
    def _on_refresh(self) -> None:
        self.vm.refresh()

    def _rebuild(self) -> None:
        cards = self.vm.build_cards()
        # clear
        while self._card_layout.count():
            item = self._card_layout.takeAt(0)
            if item.widget():  # type: ignore[union-attr]
                item.widget().deleteLater()  # type: ignore[union-attr]
        self._cards.clear()
        for card_vm in cards:
            card = ProviderCard(card_vm, self._card_container)
            card.refresh_requested.connect(lambda pid: self.vm.refresh_one(pid))
            card.edit_requested.connect(self._on_edit_provider)
            card.remove_requested.connect(self._on_remove_provider)
            self._cards[card_vm.provider_id] = card
            self._card_layout.addWidget(card, 1)
        self._card_layout.addStretch(1)
        self._update_footer()

    def _update_footer(self) -> None:
        last = self._commands.last_refresh()
        text = f"上次刷新: {last.strftime('%H:%M:%S') if last else '—'}"
        self._footer_text.setText(text)

    # -- provider actions ----------------------------------------------
    def _on_edit_provider(self, provider_id: str) -> None:
        target = next(
            (c for c in self._commands.list_providers() if c.id == provider_id), None
        )
        if target is None:
            return
        dialog = ProviderEditorDialog(self._commands, existing=target, parent=self)
        if dialog.exec():  # QDialog.Accepted
            self._rebuild()

    def _on_remove_provider(self, provider_id: str) -> None:
        self._commands.remove_provider(provider_id)
        self._rebuild()

    # -- settings application -------------------------------------------
    def apply_settings(self, settings: AppSettings) -> None:
        self._settings = settings
        self.setWindowOpacity(settings.opacity)
        flags = Qt.WindowType.FramelessWindowHint
        if settings.always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._drag.set_locked(settings.lock_position)
        self.show()
        self._rebuild()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        """Double-click the compact window to open the stats window."""
        self._on_open_stats()

    def set_visible(self, visible: bool) -> None:
        if visible:
            self.show()
            self.raise_()
            self.activateWindow()
        else:
            self.hide()
