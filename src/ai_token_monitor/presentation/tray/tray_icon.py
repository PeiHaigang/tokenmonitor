"""System tray integration (spec §11.5)."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon, QWidget


def _make_icon(text: str = "AI") -> QIcon:
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor("#4f8cff"))
    painter.drawEllipse(4, 4, 56, 56)
    painter.setPen(QColor("white"))
    painter.drawText(pix.rect(), Qt.AlignmentFlag.AlignCenter, text)
    painter.end()
    return QIcon(pix)


class TrayIcon:
    def __init__(
        self,
        parent: QWidget,
        *,
        on_toggle: Callable[[], object],
        on_refresh: Callable[[], object],
        on_settings: Callable[[], object],
        on_about: Callable[[], object],
        on_stats: Callable[[], object],
        on_quit: Callable[[], object],
    ) -> None:
        self._tray = QSystemTrayIcon(parent)
        self._tray.setIcon(_make_icon())
        self._tray.setToolTip("AI Token Monitor")

        menu = QMenu(parent)
        action_toggle = QAction("显示 / 隐藏", parent)
        action_toggle.triggered.connect(on_toggle)
        menu.addAction(action_toggle)
        action_refresh = QAction("立即刷新", parent)
        action_refresh.triggered.connect(on_refresh)
        menu.addAction(action_refresh)
        action_stats = QAction("使用统计", parent)
        action_stats.triggered.connect(on_stats)
        menu.addAction(action_stats)
        action_settings = QAction("设置", parent)
        action_settings.triggered.connect(on_settings)
        menu.addAction(action_settings)
        action_about = QAction("关于", parent)
        action_about.triggered.connect(on_about)
        menu.addAction(action_about)
        menu.addSeparator()
        action_quit = QAction("退出", parent)
        action_quit.triggered.connect(on_quit)
        menu.addAction(action_quit)
        self._tray.setContextMenu(menu)
        self._tray.activated.connect(self._on_activated)
        self._on_toggle = on_toggle

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._on_toggle()

    def show(self) -> None:
        self._tray.show()

    def set_tooltip(self, text: str) -> None:
        self._tray.setToolTip(text)

    def is_visible(self) -> bool:
        return self._tray.isVisible()
