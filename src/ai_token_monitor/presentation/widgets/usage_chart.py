"""Custom, dependency-free chart widget for usage statistics (spec §new).

Draws either a value trend (line) or per-refresh usage (bars) using QPainter so
no matplotlib/plotting dependency is required. Theme colours come from the
widget palette so the chart follows light/dark/LCD themes automatically.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from decimal import Decimal

from PySide6.QtCore import QEvent, QRect, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPalette,
    QPen,
)
from PySide6.QtWidgets import QToolTip, QWidget

from ai_token_monitor.presentation.formatting import short_datetime


def _fmt_default(value: Decimal) -> str:
    return f"{value:.2f}"


class UsageChart(QWidget):
    MODE_VALUE = "value"
    MODE_USAGE = "usage"
    MODE_COMPARISON = "comparison"
    MODE_DAILY = "daily"

    hover_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._points: list[tuple[datetime, Decimal]] = []
        self._comparison_items: list[tuple[str, Decimal, str]] = []
        self._daily_points: list[tuple[int, Decimal]] = []
        self._month_title = ""
        self._format_value: Callable[[Decimal], str] = _fmt_default
        self._unit = ""
        self._mode = self.MODE_VALUE
        self._hover_index = -1
        self.setMinimumHeight(240)
        self.setMouseTracking(True)

    def set_data(
        self,
        points: list[tuple[datetime, Decimal]],
        format_value: Callable[[Decimal], str] | None = None,
        *,
        mode: str = MODE_VALUE,
        unit: str = "",
    ) -> None:
        self._points = list(points)
        self._daily_points = []
        self._month_title = ""
        if format_value is not None:
            self._format_value = format_value
        self._mode = mode
        self._unit = unit
        self._hover_index = -1
        self.update()

    def set_daily_data(
        self,
        points: list[tuple[int, Decimal]],
        format_value: Callable[[Decimal], str] | None = None,
        *,
        unit: str = "",
        month_title: str = "",
    ) -> None:
        """Show a per-day bar chart for one month.

        ``points`` is ``(day, value)`` with ``day`` being a 1-based day-of-month.
        """
        self._daily_points = list(points)
        self._points = []
        self._comparison_items = []
        self._month_title = month_title
        if format_value is not None:
            self._format_value = format_value
        self._mode = self.MODE_DAILY
        self._unit = unit
        self._hover_index = -1
        self.update()

    def set_comparison_data(self, items: list[tuple[str, Decimal, str]]) -> None:
        """Show a labelled bar chart comparing per-model usage in the most recent interval.

        Each item is ``(display_name, value, formatted_with_unit)`` — e.g.
        ``("Codex", Decimal("1234"), "1,234 积分")``.
        """
        self._comparison_items = list(items)
        self._mode = self.MODE_COMPARISON
        self._hover_index = -1
        self.update()

    def clear(self) -> None:
        self._points = []
        self._comparison_items = []
        self._daily_points = []
        self._month_title = ""
        self._hover_index = -1
        self.update()

    # -- painting --------------------------------------------------------
    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        palette = self.palette()
        cr = QPalette.ColorRole
        text = palette.color(cr.WindowText)
        grid = palette.color(cr.Mid)
        grid.setAlpha(70)
        baseline = palette.color(cr.Dark)
        accent = palette.color(cr.Highlight)

        painter.fillRect(self.rect(), palette.color(cr.Base))

        if self._mode == self.MODE_COMPARISON:
            self._draw_comparison(painter, palette)
            return

        if self._mode == self.MODE_DAILY:
            self._draw_daily(painter, palette)
            return

        if len(self._points) < 1:
            painter.setPen(text)
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "暂无数据")
            return

        margins = {"left": 60, "right": 14, "top": 14, "bottom": 30}
        plot = self.rect().adjusted(
            margins["left"], margins["top"], -margins["right"], -margins["bottom"],
        )
        if plot.width() <= 0 or plot.height() <= 0:
            return

        values = [float(p[1]) for p in self._points]
        if self._mode == self.MODE_USAGE:
            lo = min(0.0, min(values))
            hi = max(0.0, max(values))
        else:
            lo, hi = min(values), max(values)
        if hi - lo < 1e-9:
            hi += 1.0
            lo -= 1.0
        pad = (hi - lo) * 0.12
        y_min, y_max = lo - pad, hi + pad

        t0 = self._points[0][0].timestamp()
        t1 = self._points[-1][0].timestamp()
        span = max(t1 - t0, 1e-6)

        def x_at(idx: int) -> float:
            if len(self._points) == 1:
                return plot.x() + plot.width() / 2
            return plot.x() + (self._points[idx][0].timestamp() - t0) / span * plot.width()

        def y_at(v: float) -> float:
            return plot.y() + (y_max - v) / (y_max - y_min) * plot.height()

        # Y grid + labels
        painter.setPen(grid)
        painter.setFont(self.font())
        fm = QFontMetrics(self.font())
        y_ticks = 4
        for i in range(y_ticks + 1):
            v = y_min + (y_max - y_min) * i / y_ticks
            y = y_at(v)
            painter.drawLine(plot.x(), int(y), plot.x() + plot.width(), int(y))
            label = self._format_value(Decimal(str(v)))
            painter.setPen(text)
            painter.drawText(4, int(y) + fm.ascent() // 2, label)
            painter.setPen(grid)

        # X axis baseline
        painter.setPen(baseline)
        painter.drawLine(
            plot.x(), plot.y() + plot.height(),
            plot.x() + plot.width(), plot.y() + plot.height(),
        )

        # X ticks
        painter.setPen(text)
        self._draw_x_labels(painter, plot, x_at)

        if self._mode == self.MODE_USAGE:
            self._draw_bars(painter, plot, y_at, accent)
        else:
            self._draw_line(painter, x_at, y_at, accent)

        self._draw_hover(painter, plot, x_at, y_at, accent, text)

    def _draw_line(
        self,
        painter: QPainter,
        x_at: Callable[[int], float],
        y_at: Callable[[float], float],
        accent: QColor,
    ) -> None:
        pen = QPen(accent)
        pen.setWidth(2)
        painter.setPen(pen)
        for i in range(1, len(self._points)):
            x1, y1 = x_at(i - 1), y_at(float(self._points[i - 1][1]))
            x2, y2 = x_at(i), y_at(float(self._points[i][1]))
            painter.drawLine(int(x1), int(y1), int(x2), int(y2))
        painter.setBrush(accent)
        for i in range(len(self._points)):
            x, y = x_at(i), y_at(float(self._points[i][1]))
            painter.drawEllipse(int(x) - 3, int(y) - 3, 6, 6)

    def _draw_x_labels(
        self,
        painter: QPainter,
        plot: QRect,
        x_at: Callable[[int], float],
    ) -> None:
        fm = QFontMetrics(self.font())
        if self._mode == self.MODE_USAGE:
            n = len(self._points)
            min_gap = 10
            occupied_right = -min_gap
            for i in range(n):
                cx = plot.x() + (i + 0.5) * plot.width() / n
                label = short_datetime(self._points[i][0])
                label_w = fm.horizontalAdvance(label)
                x = int(cx) - label_w // 2
                if x < occupied_right + min_gap:
                    continue
                painter.drawText(x, plot.y() + plot.height() + 18, label)
                occupied_right = x + label_w
            return

        x_ticks = min(5, len(self._points))
        for i in range(x_ticks):
            idx = int(round(i * (len(self._points) - 1) / max(x_ticks - 1, 1)))
            tick_x = x_at(idx)
            label = short_datetime(self._points[idx][0])
            painter.drawText(
                int(tick_x) - 24, plot.y() + plot.height() + 18, label,
            )

    def _draw_bars(
        self,
        painter: QPainter,
        plot: QRect,
        y_at: Callable[[float], float],
        accent: QColor,
    ) -> None:
        n = len(self._points)
        slot_w = plot.width() / n
        bar_w = max(4.0, slot_w * 0.65)
        zero_y = y_at(0.0)
        brush = QColor(accent)
        for i in range(n):
            cx = plot.x() + (i + 0.5) * slot_w
            y = y_at(float(self._points[i][1]))
            top = min(y, zero_y)
            height = abs(y - zero_y)
            painter.fillRect(int(cx - bar_w / 2), int(top), int(bar_w), max(int(height), 1), brush)

    def _draw_comparison(
        self,
        painter: QPainter,
        palette: QPalette,
    ) -> None:
        """Draw a multi-model comparison bar chart."""
        items = self._comparison_items
        if not items:
            painter.setPen(palette.color(QPalette.ColorRole.WindowText))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "暂无对比数据")
            return

        n = len(items)
        values = [float(it[1]) for it in items]
        max_val = max(values)
        if max_val <= 0:
            max_val = 1.0
        y_max = max_val * 1.15

        mrg = {"left": 60, "right": 14, "top": 14, "bottom": 50}
        plot = self.rect().adjusted(mrg["left"], mrg["top"], -mrg["right"], -mrg["bottom"])
        if plot.width() <= 0 or plot.height() <= 0:
            return

        text_color = palette.color(QPalette.ColorRole.WindowText)
        grid_color = palette.color(QPalette.ColorRole.Mid)
        grid_color.setAlpha(70)
        baseline_color = palette.color(QPalette.ColorRole.Dark)
        accent = palette.color(QPalette.ColorRole.Highlight)

        # Y grid + labels
        fm = QFontMetrics(self.font())
        y_ticks = 4
        for i in range(y_ticks + 1):
            v = y_max * i / y_ticks
            raw_y = plot.y() + (y_max - v) / y_max * plot.height()
            row_y = int(raw_y)
            painter.setPen(grid_color)
            painter.drawLine(plot.x(), row_y, plot.x() + plot.width(), row_y)
            label = self._format_value(Decimal(str(v)))
            painter.setPen(text_color)
            painter.setFont(self.font())
            painter.drawText(4, row_y + fm.ascent() // 2, label)

        # X baseline
        zero_y = int(plot.y() + plot.height())
        painter.setPen(baseline_color)
        painter.drawLine(plot.x(), zero_y, plot.x() + plot.width(), zero_y)

        # Bars
        slot_w = plot.width() / n
        bar_w = slot_w * 0.6

        for i, (label, val, formatted) in enumerate(items):
            h = max(float(val) / y_max * plot.height(), 1)
            bx = int(plot.x() + i * slot_w + (slot_w - bar_w) / 2)
            by = int(zero_y - h)

            bar_color = QColor(accent)
            if self._hover_index == i:
                bar_color = bar_color.lighter(120)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(bar_color)
            painter.drawRoundedRect(bx, by, int(bar_w), int(h), 4, 4)

            # value label above bar
            val_font = QFont(self.font())
            val_font.setBold(True)
            val_font.setPointSize(max(self.font().pointSize() - 1, 7))
            painter.setFont(val_font)
            painter.setPen(text_color)
            val_rect = bx - int(slot_w * 0.2)
            val_height = 18
            painter.drawText(
                val_rect, by - val_height, int(bar_w + slot_w * 0.4), val_height,
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom,
                formatted,
            )

            # provider label below bar
            painter.setFont(self.font())
            painter.setPen(text_color)
            label_rect_x = int(plot.x() + i * slot_w)
            painter.drawText(
                label_rect_x, zero_y + 4, int(slot_w), 40,
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                label,
            )

        # hover highlight overlay
        if 0 <= self._hover_index < n:
            _, hv, _ = items[self._hover_index]
            h = max(float(items[self._hover_index][1]) / y_max * plot.height(), 1)
            bx = int(plot.x() + self._hover_index * slot_w + (slot_w - bar_w) / 2)
            by = int(zero_y - h)
            painter.setPen(QPen(accent.lighter(150), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(bx, by, int(bar_w), int(h), 4, 4)

    def _draw_hover(
        self,
        painter: QPainter,
        plot: QRect,
        x_at: Callable[[int], float],
        y_at: Callable[[float], float],
        accent: QColor,
        text: QColor,
    ) -> None:
        if self._hover_index < 0 or self._hover_index >= len(self._points):
            return
        if self._mode == self.MODE_USAGE:
            n = len(self._points)
            cx = plot.x() + (self._hover_index + 0.5) * plot.width() / n
            y = y_at(float(self._points[self._hover_index][1]))
            painter.setPen(QPen(accent, 1, Qt.PenStyle.DashLine))
            painter.drawLine(int(cx), plot.y(), int(cx), plot.y() + plot.height())
            painter.setBrush(accent)
            painter.drawEllipse(int(cx) - 4, int(y) - 4, 8, 8)
            return
        x = x_at(self._hover_index)
        y = y_at(float(self._points[self._hover_index][1]))
        painter.setPen(QPen(accent, 1, Qt.PenStyle.DashLine))
        painter.drawLine(int(x), self.rect().top(), int(x), self.rect().bottom())
        painter.setBrush(accent)
        painter.drawEllipse(int(x) - 4, int(y) - 4, 8, 8)

    def _draw_daily(
        self,
        painter: QPainter,
        palette: QPalette,
    ) -> None:
        """Draw a per-day bar chart for the selected month."""
        points = self._daily_points
        cr = QPalette.ColorRole
        text = palette.color(cr.WindowText)
        grid = palette.color(cr.Mid)
        grid.setAlpha(70)
        baseline = palette.color(cr.Dark)
        accent = palette.color(cr.Highlight)

        if not points:
            painter.setPen(text)
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "暂无数据")
            return

        margins = {"left": 60, "right": 14, "top": 14, "bottom": 30}
        plot = self.rect().adjusted(
            margins["left"], margins["top"], -margins["right"], -margins["bottom"],
        )
        if plot.width() <= 0 or plot.height() <= 0:
            return

        painter.setPen(grid)
        painter.setFont(self.font())
        fm = QFontMetrics(self.font())

        values = [float(p[1]) for p in points]
        lo = min(0.0, min(values))
        hi = max(0.0, max(values))
        if hi - lo < 1e-9:
            hi += 1.0
            lo -= 1.0
        pad = (hi - lo) * 0.12
        y_min, y_max = lo - pad, hi + pad

        def y_at(v: float) -> float:
            return plot.y() + (y_max - v) / (y_max - y_min) * plot.height()

        # Y grid + labels
        for i in range(5):
            v = y_min + (y_max - y_min) * i / 4
            y = y_at(v)
            painter.drawLine(plot.x(), int(y), plot.x() + plot.width(), int(y))
            painter.setPen(text)
            painter.drawText(4, int(y) + fm.ascent() // 2, self._format_value(Decimal(str(v))))
            painter.setPen(grid)

        # X axis baseline
        painter.setPen(baseline)
        painter.drawLine(
            plot.x(), plot.y() + plot.height(), plot.x() + plot.width(), plot.y() + plot.height()
        )

        # X ticks: day-of-month labels, thinned to avoid overlap
        n = len(points)
        painter.setPen(text)
        min_gap = 10
        occupied_right = -min_gap
        for i in range(n):
            cx = plot.x() + (i + 0.5) * plot.width() / n
            label = str(points[i][0])
            label_w = fm.horizontalAdvance(label)
            x = int(cx) - label_w // 2
            if x < occupied_right + min_gap:
                continue
            painter.drawText(x, plot.y() + plot.height() + 18, label)
            occupied_right = x + label_w

        # Bars
        slot_w = plot.width() / n
        bar_w = max(4.0, slot_w * 0.7)
        zero_y = y_at(0.0)
        brush = QColor(accent)
        for i in range(n):
            cx = plot.x() + (i + 0.5) * slot_w
            y = y_at(float(points[i][1]))
            top = min(y, zero_y)
            height = abs(y - zero_y)
            painter.fillRect(int(cx - bar_w / 2), int(top), int(bar_w), max(int(height), 1), brush)

        # Hover marker
        if 0 <= self._hover_index < n:
            cx = plot.x() + (self._hover_index + 0.5) * slot_w
            y = y_at(float(points[self._hover_index][1]))
            painter.setPen(QPen(accent, 1, Qt.PenStyle.DashLine))
            painter.drawLine(int(cx), plot.y(), int(cx), plot.y() + plot.height())
            painter.setBrush(accent)
            painter.drawEllipse(int(cx) - 4, int(y) - 4, 8, 8)

    # -- interaction -----------------------------------------------------
    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._mode == self.MODE_DAILY:
            points = self._daily_points
            if not points:
                return
            margins = {"left": 60, "right": 14}
            plot = self.rect().adjusted(margins["left"], 14, -margins["right"], -30)
            if plot.width() <= 0:
                return
            n = len(points)
            rel_x = event.position().x() - plot.x()
            idx = int(rel_x / (plot.width() / n))
            idx = max(0, min(idx, n - 1))
            if idx != self._hover_index:
                self._hover_index = idx
                self.update()
            day, val = points[idx]
            label = f"{self._month_title}-{day:02d}　用量 {self._format_value(val)}"
            self.hover_changed.emit(label)
            QToolTip.showText(event.globalPosition().toPoint(), label, self)
            return

        if self._mode == self.MODE_COMPARISON:
            n = len(self._comparison_items)
            if n == 0:
                return
            mrg = {"left": 60, "right": 14, "top": 14, "bottom": 50}
            plot = self.rect().adjusted(mrg["left"], mrg["top"], -mrg["right"], -mrg["bottom"])
            if plot.width() <= 0:
                return
            rel_x = event.position().x() - plot.x()
            idx = int(rel_x / (plot.width() / n))
            idx = max(0, min(idx, n - 1))
            if idx != self._hover_index:
                self._hover_index = idx
                self.update()
            _, _, formatted = self._comparison_items[idx]
            self.hover_changed.emit(formatted)
            QToolTip.showText(event.globalPosition().toPoint(), formatted, self)
            return

        if not self._points:
            return
        if len(self._points) == 1:
            idx = 0
        else:
            margins = {"left": 60, "right": 14}
            plot = self.rect().adjusted(margins["left"], 14, -margins["right"], -30)
            if self._mode == self.MODE_USAGE:
                n = len(self._points)
                rel_x = event.position().x() - plot.x()
                idx = int(rel_x / (plot.width() / n))
                idx = max(0, min(idx, n - 1))
            else:
                t0 = self._points[0][0].timestamp()
                t1 = self._points[-1][0].timestamp()
                span = max(t1 - t0, 1e-6)
                ratio = (event.position().x() - plot.x()) / max(plot.width(), 1)
                target = t0 + ratio * span
                idx = min(
                    range(len(self._points)),
                    key=lambda i: abs(self._points[i][0].timestamp() - target),
                )
        if idx != self._hover_index:
            self._hover_index = idx
            self.update()
        ts, val = self._points[idx]
        if self._mode == self.MODE_USAGE:
            label = f"{short_datetime(ts)}　区间用量 {self._format_value(val)}"
        else:
            label = f"{short_datetime(ts)}　数值 {self._format_value(val)}"
        self.hover_changed.emit(label)
        QToolTip.showText(event.globalPosition().toPoint(), label, self)

    def leaveEvent(self, event: QEvent) -> None:
        if self._hover_index != -1:
            self._hover_index = -1
            self.update()
        self.hover_changed.emit("")
