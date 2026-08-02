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

from PySide6.QtCore import QMargins, QPoint, QRect, QSize, Qt, QTimer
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
    PROGRESS_BAR_LENGTH,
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
_BAR_W = 96
_BAR_H = 8

# LCD palette ----------------------------------------------------------------
_BG_TOP = "#050a14"
_BG_BOTTOM = "#0a101c"
_BEZEL_OUTER = "#1a3a5a"
_BEZEL_INNER = "#2a5a8a"
_TEXT_NAME = "#5cb8d6"   # phosphor cyan (provider label)
_TEXT_VALUE = "#00ffaa"  # phosphor green (digit readout)
_BAR_BG = "#080c14"
_BAR_BORDER = "#1a2840"
_BAR_CHUNK_A = "#00cc88"
_BAR_CHUNK_B = "#5cffd0"


def _monospace_font(pixel_size: int, bold: bool) -> QFont:
    f = QFont("Consolas")
    f.setStyleHint(QFont.StyleHint.Monospace)
    f.setPixelSize(pixel_size)
    f.setBold(bold)
    return f


class StatusBarWindow(QWidget):
    """Compact LCD window with unified substrate and phosphor-glow content."""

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

        self._init_window()
        self._build_ui()
        self._dock_behavior = EdgeDockBehavior(self)

        if self._edge == StatusBarEdge.TOP:
            self._dock_behavior.set_docked(StatusBarEdge.TOP)

        self._carousel_timer = QTimer(self)
        self._carousel_timer.timeout.connect(self._advance)
        self._carousel_timer.setInterval(carousel_seconds * 1000)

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

        self._dot = _DotIndicator()
        self._name = _LCDText(
            text="—",
            color=QColor(_TEXT_NAME),
            pixel_size=11,
            bold=True,
        )
        self._value = _LCDText(
            text="—",
            color=QColor(_TEXT_VALUE),
            pixel_size=14,
            bold=True,
        )
        self._bar = _LCDBar()
        self._bar.setFixedWidth(PROGRESS_BAR_LENGTH)  # 进度条固定为当前约5倍长，不随文字挤压

        # 左半：圆点 + 名称(吃掉剩余) + 百分比(按内容宽度，不被压缩)
        left = QHBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(_H_SPACING)
        left.addWidget(self._dot)
        left.addWidget(self._name, 1)   # 名称 Expanding，吃掉左侧剩余宽度
        left.addWidget(self._value)     # 百分比按内容宽度，不拉伸也不压缩
        layout.addLayout(left)           # 左半：文字区按真实所需宽度分配
        layout.addSpacing(10)
        layout.addWidget(self._bar)      # 右半：进度条固定宽度(PROGRESS_BAR_LENGTH)

    def _build_vertical(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(_V_MARGINS)
        layout.setSpacing(_V_SPACING)

        self._dot = _DotIndicator()
        self._name = _LCDText(
            text="—",
            color=QColor(_TEXT_NAME),
            pixel_size=11,
            bold=True,
        )
        self._value = _LCDText(
            text="—",
            color=QColor(_TEXT_VALUE),
            pixel_size=14,
            bold=True,
        )
        self._bar = _LCDBar()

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
        grad.setColorAt(0.0, QColor(_BG_TOP))
        grad.setColorAt(1.0, QColor(_BG_BOTTOM))
        p.fillRect(rect, grad)
        # Subtle horizontal scan lines
        p.setPen(QPen(QColor(255, 255, 255, 8), 1))
        step = 3
        for y in range(rect.y(), rect.bottom() + 1, step):
            p.drawLine(rect.x(), y, rect.right(), y)
        # Outer bezel
        p.setPen(QPen(QColor(_BEZEL_OUTER), 1))
        p.drawRect(rect.adjusted(0, 0, -1, -1))
        # Inner bezel highlight (1px inset)
        p.setPen(QPen(QColor(_BEZEL_INNER), 1))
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

        # 仅显示 provider_type（如 "codex"），不再带 "账户" 等用户自定义后缀
        self._name.setText(vm.config.provider_type)
        # 仅显示数字 + %（如 "86%"），不再带 "剩余" 前缀
        self._value.setText(self._format_percent(vm.progress()))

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

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._color = QColor("#00ffaa")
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
    ) -> None:
        super().__init__(parent)
        self._text = text
        self._color = color
        self._pixel_size = pixel_size
        self._bold = bold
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

    def _font(self) -> QFont:
        return _monospace_font(self._pixel_size, self._bold)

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
    """Fixed-size LCD progress bar with chunk gradient and top highlight."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._value = 0
        self.setFixedHeight(_BAR_H)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def set_value(self, value: int) -> None:
        self._value = max(0, min(100, int(value)))
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = self.rect()
        # Background bezel
        p.setPen(QPen(QColor(_BAR_BORDER), 1))
        p.setBrush(QColor(_BAR_BG))
        p.drawRoundedRect(rect.adjusted(0, 0, -1, -1), 3, 3)
        # Filled chunk
        if self._value > 0:
            inner = rect.adjusted(2, 2, -2, -2)
            w = int(inner.width() * self._value / 100)
            chunk = QRect(inner.x(), inner.y(), w, inner.height())
            if chunk.width() <= 0:
                return
            grad = QLinearGradient(chunk.x(), 0, chunk.right(), 0)
            grad.setColorAt(0.0, QColor(_BAR_CHUNK_A))
            grad.setColorAt(0.5, QColor(_BAR_CHUNK_B))
            grad.setColorAt(1.0, QColor(_BAR_CHUNK_A))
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