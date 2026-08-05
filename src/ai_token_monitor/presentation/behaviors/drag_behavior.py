"""Frameless window dragging (spec §12.1)."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, Qt
from PySide6.QtWidgets import QAbstractButton, QComboBox, QLineEdit, QSlider, QWidget


class WindowDragBehavior(QObject):
    """Install on a frameless window. Drag from any non-interactive area."""

    _INTERACTIVE = (QAbstractButton, QLineEdit, QSlider, QComboBox)

    def __init__(self, window: QWidget, lock_position: bool = False) -> None:
        super().__init__()
        self._window = window
        self._lock = lock_position
        self._dragging = False
        self._offset = QPoint()
        window.installEventFilter(self)

    def set_locked(self, locked: bool) -> None:
        self._lock = locked

    def eventFilter(self, obj: QWidget, event: QEvent) -> bool:  # type: ignore[override]  # noqa: N802
        if obj is not self._window:
            return False
        if self._lock:
            return False
        if event.type() == QEvent.Type.MouseButtonPress:
            if event.button() == Qt.MouseButton.LeftButton and not self._is_interactive(  # type: ignore[attr-defined]
                event.pos()  # type: ignore[attr-defined]
            ):
                self._dragging = True
                self._offset = event.globalPosition().toPoint() - self._window.pos()  # type: ignore[attr-defined]
            return False
        if event.type() == QEvent.Type.MouseMove and self._dragging:
            self._window.move(event.globalPosition().toPoint() - self._offset)  # type: ignore[attr-defined]
            return True
        if event.type() == QEvent.Type.MouseButtonRelease:
            self._dragging = False
            return False
        return False

    def _is_interactive(self, pos: QPoint) -> bool:
        child = self._window.childAt(pos)
        return isinstance(child, self._INTERACTIVE)
