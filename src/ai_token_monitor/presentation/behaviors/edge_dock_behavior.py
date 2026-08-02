"""Edge / corner docking behaviour for a frameless compact window.

When the window is released near a screen edge (< DOCK_THRESHOLD px), it
docks to that edge, centered along the edge. When it is released near a
screen *corner* (close to two edges at once), it docks into that corner.

Once docked, dragging along an edge slides the window; dragging
perpendicular (or dragging from a corner) releases it back to a free-floating
rect.
"""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QPoint, QPropertyAnimation, QRect, Qt
from PySide6.QtGui import QScreen
from PySide6.QtWidgets import QApplication, QWidget

from ai_token_monitor.domain.enums import DockPosition, StatusBarEdge

DOCK_THRESHOLD = 40  # px from edge to trigger snap
BAR_THICKNESS = 42   # px height (top/bottom) or width (left/right)
# 进度条目标长度 = 上一版(250)的 1/2。
PROGRESS_BAR_LENGTH = 125
# 文字区(圆点 + 名称 + 数值 + 边距 + 间距)预留宽度，较 110 略增以容纳边距余量。
WINDOW_TEXT_AREA = 114
# 窗口总宽 = 进度条长度 + 文字区；进度条减半后窗口随其减小量收窄(非整体1/2)。
BAR_MIN_LENGTH = PROGRESS_BAR_LENGTH + WINDOW_TEXT_AREA  # = 239
EDGE_MARGIN = 0        # px gap from edge when docked to an edge
CORNER_MARGIN = 0      # px gap from edges when docked in a corner


class EdgeDockBehavior(QObject):
    """Dock a small window to any screen edge or corner; drag along the edge."""

    def __init__(self, window: QWidget) -> None:
        super().__init__()
        self._window = window
        self._docked: StatusBarEdge | None = None
        self._corner: DockPosition | None = None
        self._dragging = False
        self._drag_start_pos: QPoint | None = None
        self._drag_start_geom: QRect | None = None
        self._mouse_down = False
        window.installEventFilter(self)

    @property
    def docked_edge(self) -> StatusBarEdge | None:
        return self._docked

    @property
    def docked_corner(self) -> DockPosition | None:
        return self._corner

    def undock(self) -> None:
        """Release from the current edge/corner into a small floating rect."""
        if self._docked is None and self._corner is None:
            return
        self._docked = None
        self._corner = None
        geo = self._window.geometry()
        cx, cy = geo.center().x(), geo.center().y()
        w, h = BAR_MIN_LENGTH, BAR_THICKNESS
        self._window.setGeometry(cx - w // 2, cy - h // 2, w, h)
        self._window.show()

    def set_docked(self, edge: StatusBarEdge) -> None:
        """Programmatically dock to an edge (clears any corner dock)."""
        self._docked = edge
        self._corner = None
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
            if self._dragging and self._docked is None and self._corner is None:
                self._snap()
            self._dragging = False
            self._drag_start_pos = None
            self._drag_start_geom = None
            return False

        return False

    # ------------------------------------------------------------------
    def _on_drag_move(self, delta: QPoint) -> None:
        if self._corner is not None:
            self._on_corner_drag(delta)
        elif self._docked is not None:
            self._on_edge_drag(delta)
        else:
            new_geo = QRect(self._drag_start_geom)  # type: ignore[arg-type]
            new_geo.translate(delta)
            self._window.setGeometry(new_geo)

    def _on_corner_drag(self, delta: QPoint) -> None:
        """Dragging from a corner releases it into a free-floating rect."""
        self._corner = None
        self._docked = None
        cursor = self._drag_start_pos + delta  # type: ignore[operator]
        self._window.setGeometry(
            cursor.x() - BAR_MIN_LENGTH // 2,
            cursor.y() - BAR_THICKNESS // 2,
            BAR_MIN_LENGTH,
            BAR_THICKNESS,
        )
        self._drag_start_pos = self._drag_start_pos + delta  # type: ignore[operator]
        self._drag_start_geom = self._window.geometry()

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
                cursor = self._drag_start_pos + delta  # type: ignore[operator]
                self._window.setGeometry(
                    cursor.x() - BAR_MIN_LENGTH // 2,
                    cursor.y() - BAR_THICKNESS // 2,
                    BAR_MIN_LENGTH,
                    BAR_THICKNESS,
                )
                self._drag_start_pos = self._drag_start_pos + delta  # type: ignore[operator]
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
                    cursor.x() - BAR_MIN_LENGTH // 2,
                    cursor.y() - BAR_THICKNESS // 2,
                    BAR_MIN_LENGTH,
                    BAR_THICKNESS,
                )
                self._drag_start_pos = self._drag_start_pos + delta  # type: ignore[operator]
                self._drag_start_geom = self._window.geometry()
                return
            start_geom = self._drag_start_geom
            if start_geom is None:
                return
            new_y = start_geom.y() + delta.y()
            new_y = max(rect.y(), min(new_y, rect.y() + rect.height() - start_geom.height()))
            self._window.move(start_geom.x(), new_y)

    # ------------------------------------------------------------------
    def _snap(self) -> None:
        geo = self._window.geometry()
        screen = self._screen_for_window()
        if screen is None:
            return
        rect = screen.availableGeometry()
        cx, cy = geo.center().x(), geo.center().y()

        left = cx - rect.x()
        right = rect.x() + rect.width() - cx
        top = cy - rect.y()
        bottom = rect.y() + rect.height() - cy

        # Corner wins when the window is close to two edges at once.
        if (left < DOCK_THRESHOLD or right < DOCK_THRESHOLD) and (
            top < DOCK_THRESHOLD or bottom < DOCK_THRESHOLD
        ):
            corner = self._pick_corner(left, right, top, bottom)
            if corner is not None:
                self._corner = corner
                self._docked = None
                self._apply_dock_geometry(rect)
                return

        # Otherwise snap to the nearest single edge, centered along it.
        dists = {
            StatusBarEdge.TOP: top,
            StatusBarEdge.BOTTOM: bottom,
            StatusBarEdge.LEFT: left,
            StatusBarEdge.RIGHT: right,
        }
        nearest = min(dists, key=lambda k: dists[k])
        if dists[nearest] < DOCK_THRESHOLD:
            self._docked = nearest
            self._corner = None
            self._apply_dock_geometry(rect)

    @staticmethod
    def _pick_corner(left: float, right: float, top: float, bottom: float) -> DockPosition | None:
        if top < DOCK_THRESHOLD and left < DOCK_THRESHOLD:
            return DockPosition.TOP_LEFT
        if top < DOCK_THRESHOLD and right < DOCK_THRESHOLD:
            return DockPosition.TOP_RIGHT
        if bottom < DOCK_THRESHOLD and left < DOCK_THRESHOLD:
            return DockPosition.BOTTOM_LEFT
        if bottom < DOCK_THRESHOLD and right < DOCK_THRESHOLD:
            return DockPosition.BOTTOM_RIGHT
        return None

    def _apply_dock_geometry(self, rect: QRect) -> None:
        if self._corner is not None:
            w, h = BAR_MIN_LENGTH, BAR_THICKNESS
            x = (
                rect.x() + CORNER_MARGIN
                if self._corner in (DockPosition.TOP_LEFT, DockPosition.BOTTOM_LEFT)
                else rect.x() + rect.width() - w - CORNER_MARGIN
            )
            y = (
                rect.y() + CORNER_MARGIN
                if self._corner in (DockPosition.TOP_LEFT, DockPosition.TOP_RIGHT)
                else rect.y() + rect.height() - h - CORNER_MARGIN
            )
            self._animate_geometry(QRect(x, y, w, h))
            return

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

    def _screen_for_window(self) -> QScreen | None:
        screen = QApplication.screenAt(self._window.geometry().center())
        if screen is None:
            screens = QApplication.screens()
            if screens:
                screen = screens[0]
        return screen
