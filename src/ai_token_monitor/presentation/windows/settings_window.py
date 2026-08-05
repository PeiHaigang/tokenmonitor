"""Settings window (spec §11)."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ai_token_monitor.application.commands import AppCommands
from ai_token_monitor.domain.enums import StatusBarEdge, ThemePreference
from ai_token_monitor.infrastructure.autostart import disable as autostart_disable
from ai_token_monitor.infrastructure.autostart import enable as autostart_enable
from ai_token_monitor.infrastructure.autostart import is_enabled as autostart_enabled
from ai_token_monitor.presentation.dialogs.provider_editor import ProviderEditorDialog
from ai_token_monitor.presentation.themes.theme import apply_theme
from ai_token_monitor.presentation.viewmodels.settings_vm import SettingsViewModel

_THEME_MAP = {
    "跟随系统": ThemePreference.SYSTEM,
    "浅色": ThemePreference.LIGHT,
    "深色": ThemePreference.DARK,
    "液晶像素": ThemePreference.LCD,
}
_THEME_INV = {v: k for k, v in _THEME_MAP.items()}

_EDGE_LABELS = {
    StatusBarEdge.TOP: "顶部",
    StatusBarEdge.BOTTOM: "底部",
    StatusBarEdge.LEFT: "左侧",
    StatusBarEdge.RIGHT: "右侧",
}
_EDGE_INV = {v: k for k, v in _EDGE_LABELS.items()}


class SettingsWindow(QDialog):
    applied = Signal(object)

    def __init__(self, commands: AppCommands, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("设置")
        self.setMinimumWidth(460)
        self.resize(520, 560)
        self._commands = commands
        self._vm = SettingsViewModel(commands)
        self._editor = None

        self._build_ui()
        self._bind()

    # -- ui -------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        tabs = QTabWidget()

        tabs.addTab(self._build_general(), "常规")
        tabs.addTab(self._build_providers(), "账户")
        root.addWidget(tabs, 1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _build_general(self) -> QGroupBox:
        box = QGroupBox("常规")
        form = QFormLayout(box)

        self._theme = QComboBox()
        self._theme.addItems(list(_THEME_MAP))
        form.addRow("主题", self._theme)

        self._interval = QSpinBox()
        self._interval.setRange(1, 60)
        self._interval.setSuffix(" 分钟")
        form.addRow("刷新间隔", self._interval)

        self._opacity = QSlider()
        self._opacity.setRange(70, 100)
        self._opacity.setOrientation(Qt.Orientation.Horizontal)
        self._opacity_label = QLabel()
        op_layout = QHBoxLayout()
        op_layout.addWidget(self._opacity)
        op_layout.addWidget(self._opacity_label)
        form.addRow("窗口透明度", op_layout)

        self._decimal = QSpinBox()
        self._decimal.setRange(0, 4)
        form.addRow("金额小数位", self._decimal)

        self._always_top = QCheckBox("始终置顶")
        self._lock = QCheckBox("锁定位置")
        self._status_bar = QCheckBox("显示状态栏")
        self._status_edge = QComboBox()
        self._status_edge.addItems(list(_EDGE_LABELS.values()))
        self._status_carousel = QSpinBox()
        self._status_carousel.setRange(2, 30)
        self._status_carousel.setSuffix(" 秒")
        self._proxy = QCheckBox("使用系统代理")
        self._autostart = QCheckBox("开机自启")
        self._autostart.setEnabled(autostart_enabled() or True)  # always enabled on Windows
        form.addRow(self._always_top)
        form.addRow(self._lock)
        form.addRow(self._status_bar)
        form.addRow("状态栏位置", self._status_edge)
        form.addRow("轮播间隔", self._status_carousel)
        form.addRow(self._proxy)
        form.addRow(self._autostart)

        self._timeout = QSpinBox()
        self._timeout.setRange(1, 120)
        self._timeout.setSuffix(" 秒")
        form.addRow("网络超时", self._timeout)
        return box

    def _build_providers(self) -> QGroupBox:
        box = QGroupBox("已配置账户")
        layout = QVBoxLayout(box)
        self._list = QListWidget()
        self._list.itemDoubleClicked.connect(self._edit_selected)
        layout.addWidget(self._list)

        row = QHBoxLayout()
        add_btn = QPushButton("添加账户")
        add_btn.setObjectName("Accent")
        add_btn.clicked.connect(self._add_provider)
        edit_btn = QPushButton("编辑")
        edit_btn.clicked.connect(self._edit_selected)
        remove_btn = QPushButton("删除")
        remove_btn.clicked.connect(self._remove_selected)
        row.addWidget(add_btn)
        row.addWidget(edit_btn)
        row.addWidget(remove_btn)
        layout.addLayout(row)
        return box

    # -- binding / state -----------------------------------------------
    def _bind(self) -> None:
        d = self._vm.draft
        self._theme.setCurrentText(_THEME_INV.get(d.theme, "跟随系统"))
        self._interval.setValue(d.refresh_interval_minutes)
        self._opacity.setValue(int(d.opacity * 100))
        self._opacity_label.setText(f"{int(d.opacity * 100)}%")
        self._opacity.valueChanged.connect(
            lambda v: self._opacity_label.setText(f"{v}%")
        )
        self._decimal.setValue(d.decimal_places)
        self._always_top.setChecked(d.always_on_top)
        self._lock.setChecked(d.lock_position)
        self._status_bar.setChecked(d.status_bar_enabled)
        self._status_edge.setCurrentText(_EDGE_LABELS.get(d.status_bar_edge, "顶部"))
        self._status_carousel.setValue(d.status_bar_carousel_seconds)
        self._proxy.setChecked(d.use_system_proxy)
        self._autostart.setChecked(d.start_with_windows)
        self._timeout.setValue(int(d.network_timeout_seconds))
        self._refresh_list()

    def _refresh_list(self) -> None:
        self._list.clear()
        for config in self._vm._commands.list_providers():
            item = QListWidgetItem(f"{config.display_name}  ({config.provider_type})")
            item.setData(1000, config.id)
            self._list.addItem(item)

    # -- actions --------------------------------------------------------
    def _collect(self) -> None:
        self._vm.set(
            theme=_THEME_MAP[self._theme.currentText()],
            refresh_interval_minutes=self._interval.value(),
            opacity=self._opacity.value() / 100,
            decimal_places=self._decimal.value(),
            always_on_top=self._always_top.isChecked(),
            lock_position=self._lock.isChecked(),
            status_bar_enabled=self._status_bar.isChecked(),
            status_bar_edge=_EDGE_INV[self._status_edge.currentText()],
            status_bar_carousel_seconds=self._status_carousel.value(),
            use_system_proxy=self._proxy.isChecked(),
            start_with_windows=self._autostart.isChecked(),
            network_timeout_seconds=float(self._timeout.value()),
        )

    def _on_accept(self) -> None:
        self._collect()
        settings = self._vm.apply()
        if settings.start_with_windows:
            autostart_enable()
        else:
            autostart_disable()
        app = QApplication.instance()
        if app is not None:
            apply_theme(app, settings.theme)  # type: ignore[arg-type]
        self.applied.emit(settings)
        self.accept()

    def _add_provider(self) -> None:
        dialog = ProviderEditorDialog(self._commands, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._refresh_list()
            if self.parentWidget():
                parent = self.parentWidget()
                if parent is not None:
                    parent.update()

    def _edit_selected(self, *_args: object) -> None:
        item = self._list.currentItem()
        if item is None:
            return
        pid = item.data(1000)
        config = self._commands.list_providers()
        target = next((c for c in config if c.id == pid), None)
        if target is None:
            return
        dialog = ProviderEditorDialog(self._commands, existing=target, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._refresh_list()

    def _remove_selected(self) -> None:
        item = self._list.currentItem()
        if item is None:
            return
        pid = item.data(1000)
        self._commands.remove_provider(pid)
        self._refresh_list()
