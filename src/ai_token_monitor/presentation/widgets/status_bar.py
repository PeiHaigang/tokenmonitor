"""Compact status-bar window – LCD-style edge-dockable data strip.

Displays a single provider at a time with a phosphor-glow progress bar and
remaining percent, cycling through all configured providers via a carousel
timer. Renders as an authentic LCD panel with unified substrate, scan lines,
and multi-pass glow on text and chunks.

The compact format is intentionally minimal:

    ●  codex  86%  ||||||||

The window keeps a fixed size — docked and floating both use the same
geometry, so the progress bar never stretches with screen width.
"""

from __future__ import annotations

from PySide6.QtCore import QMargins, QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLayout,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ai_token_monitor.domain.enums import StatusBarEdge
from ai_token_monitor.presentation.behaviors.edge_dock_behavior import (
    BAR_MIN_LENGTH,
    BAR_THICKNESS,
    EdgeDockBehavior,
)
from ai_token_monitor.presentation.viewmodels.provider_card_vm import (
    ProviderCardViewModel,
)

# Layout constants -----------------------------------------------------------
_H_MARGINS = QMargins(12, 4, 12, 4)
_H_SPACING = 6
_V_MARGINS = QMargins(8, 12, 8, 12)
_V_SPACING = 6

# Bar — expands to fill remaining space.
_BAR_H = 12

# Palette sets keyed by theme name. LCD theme uses phosphor-green pixel
# matrix style; the default palette is the original cyan/teal bead.
_PALETTES: dict[str, dict[str, str]] = {
    "default": {
        "bg_top": "#050a14",
        "bg_bottom": "#0a101c",
        "bezel_outer": "#1a3a5a",
        "bezel_inner": "#2a5a8a",
        "text_name": "#5cb8d6",
        "text_value": "#00ffaa",
        "bar_bg": "#080c14",
        "bar_border": "#1a2840",
        "bar_chunk_a": "#00cc88",
        "bar_chunk_b": "#5cffd0",
    },
    "lcd": {
        "bg_top": "#05080a",
        "bg_bottom": "#0a0f0c",
        "bezel_outer": "#1c3a22",
        "bezel_inner": "#2c5a32",
        "text_name": "#9dffb0",
        "text_value": "#39ff14",
        "bar_bg": "#0a140d",
        "bar_border": "#1c3a22",
        "bar_chunk_a": "#39ff14",
        "bar_chunk_b": "#39ff14",
    },
}


def _monospace_font(pixel_size: int, bold: bool) -> QFont:
    f = QFont("Consolas")
    f.setStyleHint(QFont.StyleHint.Monospace)
    f.setPixelSize(pixel_size)
    f.setBold(bold)
    return f


_LCD_FONT = "Courier New"


class StatusBarWindow(QWidget):
    """Compact LCD window with unified substrate and phosphor-glow content."""

    open_stats_requested = Signal()

    def __init__(
        self,
        edge: StatusBarEdge = StatusBarEdge.TOP,
        carousel_seconds: int = 4,
    ) -> None:
        super().__init__()
        self._edge = edge
        self._carousel_seconds = carousel_seconds
        self._cards: list[ProviderCardViewModel] = []
        self._index = 0
        self._theme_key: str = "default"
        self._palettes: dict[str, dict[str, str]] = _PALETTES
        self._pal: dict[str, str] = _PALETTES["default"]
        self._name_size: int = 11
        self._value_size: int = 14
        self._bar_height: int = _BAR_H
        self._segmented: bool = False

        self._init_window()
        self._build_ui()
        self._dock_behavior = EdgeDockBehavior(self)

        if self._edge == StatusBarEdge.TOP:
            self._dock_behavior.set_docked(StatusBarEdge.TOP)

        self._carousel_timer = QTimer(self)
        self._carousel_timer.timeout.connect(self._advance)
        self._carousel_timer.setInterval(carousel_seconds * 1000)

    def apply_theme(self, theme_key: str) -> None:
        """Switch palette, font size, and bar style to match the main app theme.

        Updates existing child widgets in place — the layout is never rebuilt,
        so the single docked window stays put (no duplicate/blank windows).
        """
        key = theme_key if theme_key in self._palettes else "default"
        self._theme_key = key
        self._pal = self._palettes[key]
        if key == "lcd":
            name_size, value_size, bar_height, segmented = 12, 16, 16, True
            font_family = "Courier New"
        else:
            name_size, value_size, bar_height, segmented = 11, 14, _BAR_H, False
            font_family = "Consolas"
        self._name_size = name_size
        self._value_size = value_size
        self._bar_height = bar_height
        self._segmented = segmented

        # Update sub-widgets in place.
        self._dot._pal = self._pal
        self._name.set_font(pixel_size=name_size, font_family=font_family)
        self._name.set_color(QColor(self._pal["text_name"]))
        self._value.set_font(pixel_size=value_size, font_family=font_family)
        self._value.set_color(QColor(self._pal["text_value"]))
        self._bar.apply_palette(
            palette=self._pal, segmented=segmented, bar_height=bar_height
        )
        self._show_current()
        self.update()


    # -- window setup ---------------------------------------------------
    def _init_window(self) -> None:
        self.setObjectName("StatusBarRoot")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        # Fixed size — docked and floating use the same geometry.
        self.setFixedSize(BAR_MIN_LENGTH, BAR_THICKNESS)

    # -- ui -------------------------------------------------------------
    def _build_ui(self) -> None:
        if self._edge in (StatusBarEdge.TOP, StatusBarEdge.BOTTOM):
            self._build_horizontal()
        else:
            self._build_vertical()

    def _build_horizontal(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(_H_MARGINS)
        layout.setSpacing(_H_SPACING)

        self._dot = _DotIndicator(palette=self._pal)
        self._name = _LCDText(
            text="—",
            color=QColor(self._pal["text_name"]),
            pixel_size=self._name_size,
            bold=True,
            font_family=(
                "Courier New" if self._theme_key == "lcd" else "Consolas"
            ),
        )
        self._value = _LCDText(
            text="—",
            color=QColor(self._pal["text_value"]),
            pixel_size=self._value_size,
            bold=True,
            font_family=(
                "Courier New" if self._theme_key == "lcd" else "Consolas"
            ),
        )
        self._bar = _LCDBar(
            palette=self._pal,
            segmented=self._segmented,
            bar_height=self._bar_height,
        )
        # 进度条不再固定宽度，由 Expanding 策略占满左侧剩余空间。

        # 水平布局：圆点 + 名称(按内容) + 数值(按内容) + 间距 + 进度条(占满剩余)
        layout.addWidget(self._dot)
        layout.addWidget(self._name)
        layout.addWidget(self._value)
        layout.addSpacing(6)
        layout.addWidget(self._bar)

    def _build_vertical(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(_V_MARGINS)
        layout.setSpacing(_V_SPACING)

        self._dot = _DotIndicator(palette=self._pal)
        self._name = _LCDText(
            text="—",
            color=QColor(self._pal["text_name"]),
            pixel_size=self._name_size,
            bold=True,
        )
        self._value = _LCDText(
            text="—",
            color=QColor(self._pal["text_value"]),
            pixel_size=self._value_size,
            bold=True,
        )
        self._bar = _LCDBar(
            palette=self._pal,
            segmented=self._segmented,
            bar_height=self._bar_height,
        )

        hdr = QHBoxLayout()
        hdr.setSpacing(_H_SPACING)
        hdr.addWidget(self._dot)
        hdr.addWidget(self._name)
        hdr.addWidget(self._value)
        hdr.addStretch(1)
        layout.addLayout(hdr)
        layout.addWidget(self._bar, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(1)

    # -- unified LCD background -----------------------------------------
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        """Draw the unified LCD substrate (gradient + scan lines + bezel).

        All children paint on top of this — the panel never fragments.
        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = self.rect()
        # Vertical gradient (deep navy → near-black)
        grad = QLinearGradient(0, 0, 0, rect.height())
        grad.setColorAt(0.0, QColor(self._pal["bg_top"]))
        grad.setColorAt(1.0, QColor(self._pal["bg_bottom"]))
        p.fillRect(rect, grad)
        # Subtle horizontal scan lines
        p.setPen(QPen(QColor(255, 255, 255, 8), 1))
        step = 3
        for y in range(rect.y(), rect.bottom() + 1, step):
            p.drawLine(rect.x(), y, rect.right(), y)
        # Outer bezel
        p.setPen(QPen(QColor(self._pal["bezel_outer"]), 1))
        p.drawRect(rect.adjusted(0, 0, -1, -1))
        # Inner bezel highlight (1px inset)
        p.setPen(QPen(QColor(self._pal["bezel_inner"]), 1))
        p.drawRect(rect.adjusted(1, 1, -2, -2))

    # -- public API -----------------------------------------------------
    def set_cards(self, cards: list[ProviderCardViewModel]) -> None:
        self._cards = cards
        self._index = 0
        self._show_current()
        if cards:
            self._carousel_timer.start()
        else:
            self._carousel_timer.stop()

    def set_carousel_interval(self, seconds: int) -> None:
        self._carousel_seconds = seconds
        self._carousel_timer.setInterval(seconds * 1000)

    def set_edge(self, edge: StatusBarEdge) -> None:
        if edge == self._edge:
            self._dock_behavior.set_docked(edge)
            return
        self._edge = edge
        self._clear_layout()
        self._build_ui()
        self._dock_behavior.set_docked(edge)
        self._show_current()

    def docked_edge(self) -> StatusBarEdge | None:
        return self._dock_behavior.docked_edge

    def mouseDoubleClickEvent(self, event: object) -> None:  # noqa: N802
        """Double-click the compact window to open the usage stats window."""
        self.open_stats_requested.emit()

    # -- internals ------------------------------------------------------
    def _clear_layout(self) -> None:
        layout = self.layout()
        if layout is None:
            return
        while layout.count():
            item = layout.takeAt(0)
            if item is None:
                continue
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
            else:
                sub = item.layout()
                if sub is not None:
                    self._clear_sub(sub)

    @staticmethod
    def _clear_sub(layout: QLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            if item is None:
                continue
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
            else:
                sub = item.layout()
                if sub is not None:
                    StatusBarWindow._clear_sub(sub)

    def _advance(self) -> None:
        if not self._cards:
            return
        self._index = (self._index + 1) % len(self._cards)
        self._show_current()

    def _show_current(self) -> None:
        if not self._cards:
            self._name.setText("—")
            self._value.setText("—")
            self._bar.set_value(0)
            self._dot.set_color(QColor("#444"))
            return

        vm = self._cards[self._index]
        self._dot.set_color(QColor(vm.status_color()))

        # 仅显示 provider_type（如 "deepseek"），不再带 "账户" 等用户自定义后缀
        self._name.setText(vm.config.provider_type)
        # 用 ViewModel 提供的紧凑文本（余额型会显示 "¥15.00  60%"）
        self._value.setText(vm.compact_value_text())

        pct = vm.progress()
        if pct >= 0:
            self._bar.set_value(pct)
            self._bar.show()
        else:
            self._bar.hide()

    @staticmethod
    def _format_percent(pct: int) -> str:
        if pct < 0:
            return "—"
        return f"{pct:.0f}%"


# -- helpers ----------------------------------------------------------------
class _DotIndicator(QWidget):
    """Tiny status dot — painted as a filled circle with phosphor halo."""

    def __init__(
        self,
        parent: QWidget | None = None,
        palette: dict[str, str] | None = None,
    ) -> None:
        super().__init__(parent)
        self._pal = palette or _PALETTES["default"]
        self._color = QColor(self._pal["text_value"])
        self.setFixedSize(10, 14)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def set_color(self, color: QColor) -> None:
        self._color = color
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx = self.width() // 2
        cy = self.height() // 2
        # Halo
        halo = QColor(self._color)
        halo.setAlpha(70)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(halo)
        p.drawEllipse(QPoint(cx, cy), 5, 5)
        # Core dot
        p.setBrush(self._color)
        p.drawEllipse(QPoint(cx, cy), 3, 3)


class _LCDText(QWidget):
    """Text label with multi-pass phosphor glow."""

    def __init__(
        self,
        text: str,
        color: QColor,
        pixel_size: int,
        bold: bool = True,
        parent: QWidget | None = None,
        font_family: str = "Consolas",
    ) -> None:
        super().__init__(parent)
        self._text = text
        self._color = color
        self._pixel_size = pixel_size
        self._bold = bold
        self._font_family = font_family
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        # 水平 Preferred：按内容宽度显示，布局不会把它压缩到 0 导致文字裁切
        self.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
        )
        self.setMinimumWidth(20)

    def setText(self, text: str) -> None:  # noqa: N802
        self._text = text
        # 文字变化后按新内容宽度刷新最小宽度，确保完整显示（含 % 等后缀）
        self.setMinimumWidth(self.sizeHint().width())
        self.update()

    def text(self) -> str:
        return self._text

    def set_color(self, color: QColor) -> None:
        self._color = color
        self.update()

    def set_font(
        self,
        pixel_size: int | None = None,
        font_family: str | None = None,
    ) -> None:
        if pixel_size is not None:
            self._pixel_size = pixel_size
        if font_family is not None:
            self._font_family = font_family
        # 字体尺寸变化后刷新最小宽度，确保完整显示
        self.setMinimumWidth(self.sizeHint().width())
        self.update()

    def _font(self) -> QFont:
        f = QFont(self._font_family)
        f.setStyleHint(QFont.StyleHint.Monospace)
        f.setPixelSize(self._pixel_size)
        f.setBold(self._bold)
        return f

    def sizeHint(self) -> QSize:  # noqa: N802
        # 用文本本身的宽度，避免固定 "0" 样本导致裁剪/叠压
        fm = QFontMetrics(self._font())
        text = self._text or ""
        w = fm.horizontalAdvance(text) + 4
        h = fm.height() + 4
        return QSize(w, h)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        if not self._text:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setFont(self._font())
        # Clip to widget rect so overflow never paints into adjacent widgets.
        p.setClipRect(self.rect())
        # 右侧预留 2px 缓冲，避免发光偏移绘制被裁切
        rect = self.rect().adjusted(0, 0, -2, 0)
        align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        # Multi-pass phosphor glow (decreasing alpha, slight offsets).
        for alpha, dx, dy in ((90, 0, 0), (60, 1, 0), (45, -1, 0), (30, 0, 1)):
            c = QColor(self._color)
            c.setAlpha(alpha)
            p.setPen(c)
            p.drawText(
                rect.adjusted(dx, dy, dx, dy),
                align,
                self._text,
            )
        # Bright foreground pass
        p.setPen(self._color)
        p.drawText(rect, align, self._text)


class _LCDBar(QWidget):
    """Fixed-size LCD progress bar.

    In default (cyan) theme it draws a rounded gradient chunk with a top
    highlight. In LCD (pixel-matrix) theme it draws discrete square segments
    with visible gaps to evoke a 7-segment / LED bar.
    """

    def __init__(
        self,
        parent: QWidget | None = None,
        palette: dict[str, str] | None = None,
        segmented: bool = False,
        bar_height: int = _BAR_H,
    ) -> None:
        super().__init__(parent)
        self._value = 0
        self._pal = palette or _PALETTES["default"]
        self._segmented = segmented
        self._bar_height = bar_height
        self.setFixedHeight(self._bar_height)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def set_value(self, value: int) -> None:
        self._value = max(0, min(100, int(value)))
        self.update()

    def apply_palette(
        self,
        palette: dict[str, str],
        segmented: bool,
        bar_height: int,
    ) -> None:
        self._pal = palette
        self._segmented = segmented
        self._bar_height = bar_height
        self.setFixedHeight(bar_height)
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        p = QPainter(self)
        rect = self.rect()
        if self._segmented:
            # Pixel-matrix style: outline + discrete square segments.
            p.setPen(QPen(QColor(self._pal["bar_border"]), 1))
            p.setBrush(QColor(self._pal["bar_bg"]))
            p.drawRect(rect.adjusted(0, 0, -1, -1))
            if self._value <= 0:
                return
            inner = rect.adjusted(2, 2, -2, -2)
            if inner.width() <= 0 or inner.height() <= 0:
                return
            seg_w = 6
            gap = 3
            total = seg_w + gap
            seg_count = min(
                inner.width() // total, max(1, self._value * 10 // 100)
            )
            seg_h = inner.height()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(self._pal["bar_chunk_a"]))
            for i in range(seg_count):
                x = inner.x() + i * total
                p.drawRect(x, inner.y(), seg_w, seg_h)
            return
        # Default rounded gradient style.
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        # Background bezel
        p.setPen(QPen(QColor(self._pal["bar_border"]), 1))
        p.setBrush(QColor(self._pal["bar_bg"]))
        p.drawRoundedRect(rect.adjusted(0, 0, -1, -1), 3, 3)
        # Filled chunk
        if self._value > 0:
            inner = rect.adjusted(2, 2, -2, -2)
            w = int(inner.width() * self._value / 100)
            chunk = QRect(inner.x(), inner.y(), w, inner.height())
            if chunk.width() <= 0:
                return
            grad = QLinearGradient(chunk.x(), 0, chunk.right(), 0)
            grad.setColorAt(0.0, QColor(self._pal["bar_chunk_a"]))
            grad.setColorAt(0.5, QColor(self._pal["bar_chunk_b"]))
            grad.setColorAt(1.0, QColor(self._pal["bar_chunk_a"]))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(grad)
            p.drawRoundedRect(chunk, 1, 1)
            # Top highlight stripe — gives the chunk a glassy LCD sheen
            if chunk.height() >= 3:
                hl = QColor(255, 255, 255, 50)
                p.setPen(QPen(hl, 1))
                p.drawLine(
                    chunk.x() + 2, chunk.y() + 1,
                    chunk.right() - 2, chunk.y() + 1,
                )