"""Edge docking behaviour: snap to any screen edge and drag along it.

When the window is released near a screen edge (< DOCK_THRESHOLD px), it
docks to that edge. Once docked, dragging along the edge slides the window;
dragging perpendicular releases it.

Supports TOP / BOTTOM / LEFT / RIGHT edges.
"""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QPoint, QPropertyAnimation, QRect, Qt
from PySide6.QtWidgets import QApplication, QWidget

from ai_token_monitor.domain.enums import StatusBarEdge

DOCK_THRESHOLD = 40  # px from edge to trigger snap
BAR_THICKNESS = 42   # px height (top/bottom) or width (left/right)
BAR_MIN_LENGTH = 340  # minimum length along the edge
BAR_MARGIN = 0        # px gap from edge


class EdgeDockBehavior(QObject):
    """Dock a small window to any screen edge; drag along the edge."""

    def __init__(self, window: QWidget) -> None:
        super().__init__()
        self._window = window
        self._docked: StatusBarEdge | None = None
        self._dragging = False
        self._drag_start_pos: QPoint | None = None
        self._drag_start_geom: QRect | None = None
        self._mouse_down = False
        window.installEventFilter(self)

    @property
    def docked_edge(self) -> StatusBarEdge | None:
        return self._docked

    def undock(self) -> None:
        """Release from the current edge and return to a small floating rect."""
        if self._docked is None:
            return
        prev = self._docked
        self._docked = None
        geo = self._window.geometry()
        cx, cy = geo.center().x(), geo.center().y()
        w = (
            BAR_MIN_LENGTH
            if prev in (StatusBarEdge.TOP, StatusBarEdge.BOTTOM)
            else BAR_THICKNESS
        )
        h = BAR_THICKNESS
        self._window.setGeometry(cx - w // 2, cy - h // 2, w, h)
        self._window.show()

    def set_docked(self, edge: StatusBarEdge) -> None:
        """Programmatically dock to an edge."""
        self._docked = edge
        screen = self._screen_for_window()
        if screen is None:
            return
        rect = screen.availableGeometry()
        self._apply_dock_geometry(rect)

    # ------------------------------------------------------------------
    def eventFilter(self, obj: QWidget, event: QEvent) -> bool:  # noqa: N802
        if obj is not self._window:
            return False

        if event.type() == QEvent.Type.MouseButtonPress:
            if event.button() == Qt.MouseButton.LeftButton:
                self._mouse_down = True
                self._drag_start_pos = event.globalPosition().toPoint()
                self._drag_start_geom = self._window.geometry()
                self._dragging = False
            return False

        if event.type() == QEvent.Type.MouseMove and self._mouse_down:
            if self._drag_start_pos is None:
                return False
            delta = event.globalPosition().toPoint() - self._drag_start_pos
            if not self._dragging and (abs(delta.x()) > 3 or abs(delta.y()) > 3):
                self._dragging = True
            if self._dragging and self._drag_start_geom is not None:
                self._on_drag_move(delta)
            return True

        if event.type() == QEvent.Type.MouseButtonRelease:
            self._mouse_down = False
            if self._dragging and self._docked is None:
                self._snap_to_nearest_edge()
            self._dragging = False
            self._drag_start_pos = None
            self._drag_start_geom = None
            return False

        return False

    # ------------------------------------------------------------------
    def _on_drag_move(self, delta: QPoint) -> None:
        if self._docked is not None:
            self._on_edge_drag(delta)
        else:
            new_geo = QRect(self._drag_start_geom)  # type: ignore[arg-type]
            new_geo.translate(delta)
            self._window.setGeometry(new_geo)

    def _on_edge_drag(self, delta: QPoint) -> None:
        """Dragging while docked: along-edge moves; perpendicular undocks."""
        screen = self._screen_for_window()
        if screen is None:
            return
        rect = screen.availableGeometry()

        if self._docked in (StatusBarEdge.TOP, StatusBarEdge.BOTTOM):
            # Check perpendicular drag
            perp = abs(delta.y())
            if perp > 30:
                # Undock
                self._docked = None
                cursor = self._window.mapFromGlobal(
                    self._drag_start_pos + delta  # type: ignore[operator]
                )
                self._window.setGeometry(
                    (self._drag_start_pos + delta).x() - BAR_MIN_LENGTH // 2,  # type: ignore[operator]
                    (self._drag_start_pos + delta).y() - BAR_THICKNESS // 2,  # type: ignore[operator]
                    BAR_MIN_LENGTH,
                    BAR_THICKNESS,
                )
                self._drag_start_pos = self._drag_start_pos + delta  # type: ignore[arg-type,operator]
                self._drag_start_geom = self._window.geometry()
                return
            # Along-edge slide
            start_geom = self._drag_start_geom
            if start_geom is None:
                return
            new_x = start_geom.x() + delta.x()
            new_x = max(rect.x(), min(new_x, rect.x() + rect.width() - start_geom.width()))
            self._window.move(new_x, start_geom.y())
        else:  # LEFT / RIGHT
            perp = abs(delta.x())
            if perp > 30:
                self._docked = None
                cursor = self._drag_start_pos + delta  # type: ignore[operator]
                self._window.setGeometry(
                    cursor.x() - BAR_THICKNESS // 2,
                    cursor.y() - BAR_MIN_LENGTH // 2,
                    BAR_THICKNESS,
                    BAR_MIN_LENGTH,
                )
                self._drag_start_pos = self._drag_start_pos + delta  # type: ignore[arg-type,operator]
                self._drag_start_geom = self._window.geometry()
                return
            start_geom = self._drag_start_geom
            if start_geom is None:
                return
            new_y = start_geom.y() + delta.y()
            new_y = max(rect.y(), min(new_y, rect.y() + rect.height() - start_geom.height()))
            self._window.move(start_geom.x(), new_y)

    # ------------------------------------------------------------------
    def _snap_to_nearest_edge(self) -> None:
        geo = self._window.geometry()
        screen = self._screen_for_window()
        if screen is None:
            return
        rect = screen.availableGeometry()
        cx, cy = geo.center().x(), geo.center().y()

        dists = {
            StatusBarEdge.TOP: cy - rect.y(),
            StatusBarEdge.BOTTOM: rect.y() + rect.height() - cy,
            StatusBarEdge.LEFT: cx - rect.x(),
            StatusBarEdge.RIGHT: rect.x() + rect.width() - cx,
        }
        nearest = min(dists, key=lambda k: dists[k])  # type: ignore[arg-type,return-value]
        if dists[nearest] < DOCK_THRESHOLD:
            self._docked = nearest
            self._apply_dock_geometry(rect)

    def _apply_dock_geometry(self, rect: QRect) -> None:
        if self._docked in (StatusBarEdge.TOP, StatusBarEdge.BOTTOM):
            # 紧凑版：dock 长度 = 浮动长度，绝不拉长进度条
            w = BAR_MIN_LENGTH
            x = rect.x() + (rect.width() - w) // 2
            y = (
                rect.y()
                if self._docked == StatusBarEdge.TOP
                else rect.y() + rect.height() - BAR_THICKNESS
            )
            geo = QRect(x, y, w, BAR_THICKNESS)
        else:
            h = max(BAR_MIN_LENGTH, rect.height() // 3)
            x = (
                rect.x()
                if self._docked == StatusBarEdge.LEFT
                else rect.x() + rect.width() - BAR_THICKNESS
            )
            y = rect.y() + (rect.height() - h) // 2
            geo = QRect(x, y, BAR_THICKNESS, h)
        self._animate_geometry(geo)

    def _animate_geometry(self, target: QRect) -> None:
        anim = QPropertyAnimation(self._window, b"geometry", self._window)
        anim.setDuration(160)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.setEndValue(target)
        anim.start()

    def _screen_for_window(self):
        screen = QApplication.screenAt(self._window.geometry().center())
        if screen is None:
            screens = QApplication.screens()
            if screens:
                screen = screens[0]
        return screen
