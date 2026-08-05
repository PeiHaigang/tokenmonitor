"""Edge docking / corner snapping for a frameless window (spec §12.1)."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QPoint, QPropertyAnimation
from PySide6.QtWidgets import QApplication, QWidget


class DockingBehavior(QObject):
    """On mouse release, snap the window to the nearest screen corner."""

    MARGIN = 12

    def __init__(self, window: QWidget, lock_position: bool = False) -> None:
        super().__init__()
        self._window = window
        self._lock = lock_position
        self._dragging = False
        self._press_pos = None
        window.installEventFilter(self)

    def set_locked(self, locked: bool) -> None:
        self._lock = locked

    def eventFilter(self, obj: QWidget, event: QEvent) -> bool:  # type: ignore[override]  # noqa: N802
        if obj is not self._window or self._lock:
            return False
        if event.type() == QEvent.Type.MouseButtonPress:
            self._press_pos = event.globalPosition().toPoint()  # type: ignore[attr-defined]
            self._dragging = True
            return False
        if event.type() == QEvent.Type.MouseButtonRelease and self._dragging:
            self._dragging = False
            self._snap()
            return False
        return False

    def _snap(self) -> None:
        screen = QApplication.screenAt(self._window.geometry().center())
        if screen is None:
            screens = QApplication.screens()
            if not screens:
                return
            screen = screens[0]
        rect = screen.availableGeometry()
        w, h = self._window.width(), self._window.height()
        cx = self._window.x() + w / 2
        cy = self._window.y() + h / 2
        left = cx < rect.x() + rect.width() / 2
        top = cy < rect.y() + rect.height() / 2
        x = rect.x() + self.MARGIN if left else rect.x() + rect.width() - w - self.MARGIN
        y = rect.y() + self.MARGIN if top else rect.y() + rect.height() - h - self.MARGIN
        self._animate_to(int(x), int(y))

    def _animate_to(self, x: int, y: int) -> None:
        anim = QPropertyAnimation(self._window, b"pos", self._window)
        anim.setDuration(180)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.setEndValue(QPoint(x, y))
        anim.start()
