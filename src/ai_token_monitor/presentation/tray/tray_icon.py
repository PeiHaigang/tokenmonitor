"""System tray integration (spec §11.5)."""

from __future__ import annotations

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
        on_toggle: callable,
        on_refresh: callable,
        on_settings: callable,
        on_about: callable,
        on_quit: callable,
    ) -> None:
        self._tray = QSystemTrayIcon(parent)
        self._tray.setIcon(_make_icon())
        self._tray.setToolTip("AI Token Monitor")

        menu = QMenu(parent)
        menu.addAction(QAction("显示 / 隐藏", parent, triggered=on_toggle))
        menu.addAction(QAction("立即刷新", parent, triggered=on_refresh))
        menu.addAction(QAction("设置", parent, triggered=on_settings))
        menu.addAction(QAction("关于", parent, triggered=on_about))
        menu.addSeparator()
        menu.addAction(QAction("退出", parent, triggered=on_quit))
        self._tray.setContextMenu(menu)
        self._tray.activated.connect(self._on_activated)
        self._on_toggle = on_toggle

    def _on_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._on_toggle()

    def show(self) -> None:
        self._tray.show()

    def set_tooltip(self, text: str) -> None:
        self._tray.setToolTip(text)

    def is_visible(self) -> bool:
        return self._tray.isVisible()
