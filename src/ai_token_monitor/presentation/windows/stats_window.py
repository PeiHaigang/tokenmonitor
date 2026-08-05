"""Usage statistics window (spec §new).

Shows a provider's metric over a configurable time window: a value trend line
and per-refresh usage bars, plus a summary. Time window is chosen from presets
or a custom range. Data is recorded automatically on every refresh by
:class:`RefreshService`.
"""

from __future__ import annotations

import contextlib
from datetime import datetime, timedelta

from PySide6.QtCore import QDateTime, Qt, Signal, Slot
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QComboBox,
    QDateTimeEdit,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from ai_token_monitor.application.commands import AppCommands
from ai_token_monitor.presentation.viewmodels.stats_vm import StatsViewModel
from ai_token_monitor.presentation.widgets.usage_chart import UsageChart

_RANGE_PRESETS = {
    "今天": "today",
    "最近 1 小时": 1,
    "最近 6 小时": 6,
    "最近 24 小时": 24,
    "最近 7 天": 24 * 7,
    "最近 30 天": 24 * 30,
    "全部": None,
    "自定义…": "custom",
}


class StatsWindow(QWidget):
    _request_reload = Signal()

    def __init__(self, commands: AppCommands, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("使用统计")
        self.setMinimumSize(820, 560)
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.Window)

        self._commands = commands
        self._vm = StatsViewModel(commands)
        self._range_key = "今天"
        self._custom_from: datetime | None = None
        self._custom_to: datetime | None = None

        self._build_ui()
        self._vm.data_changed.connect(self._render)
        self._apply_range()
        self._refresh_provider_list()

        # Live update: reload when a refresh completes (thread-safe via signal).
        self._request_reload.connect(self._on_request_reload)
        self._refresh_listener = lambda _snaps: self._request_reload.emit()
        self._commands.add_refresh_listener(self._refresh_listener)
        self._vm.refresh_completed.connect(self._on_refresh_completed)

    # -- UI construction -------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        # toolbar
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self._provider_combo = QComboBox()
        self._provider_combo.setMinimumWidth(160)
        self._provider_combo.currentTextChanged.connect(self._on_provider_changed)
        self._range_combo = QComboBox()
        self._range_combo.addItems(list(_RANGE_PRESETS.keys()))
        self._range_combo.setCurrentText(self._range_key)
        self._range_combo.currentTextChanged.connect(self._on_range_changed)

        self._from_edit = QDateTimeEdit(QDateTime.currentDateTime().addSecs(-86400))
        self._to_edit = QDateTimeEdit(QDateTime.currentDateTime())
        for ed in (self._from_edit, self._to_edit):
            ed.setDisplayFormat("yyyy-MM-dd HH:mm")
            ed.setCalendarPopup(True)
            ed.dateTimeChanged.connect(self._on_custom_changed)
        self._from_edit.setVisible(False)
        self._to_edit.setVisible(False)

        self._month_label = QLabel("月份")
        self._month_combo = QComboBox()
        self._month_combo.setMinimumWidth(120)
        self._month_combo.setVisible(False)
        self._month_label.setVisible(False)
        self._month_combo.currentIndexChanged.connect(self._on_month_changed)

        self._refresh_btn = QPushButton("刷新")
        self._refresh_btn.clicked.connect(self._on_manual_refresh)
        self._clear_btn = QPushButton("清除数据")
        self._clear_btn.clicked.connect(self._on_clear)
        self._close_btn = QPushButton("关闭")
        self._close_btn.clicked.connect(self.close)

        bar.addWidget(QLabel("账户"))
        bar.addWidget(self._provider_combo)
        self._range_label = QLabel("时间段")
        bar.addWidget(self._range_label)
        bar.addWidget(self._range_combo)
        bar.addWidget(self._from_edit)
        bar.addWidget(self._to_edit)
        bar.addWidget(self._month_label)
        bar.addWidget(self._month_combo)
        bar.addStretch(1)
        bar.addWidget(self._refresh_btn)
        bar.addWidget(self._clear_btn)
        bar.addWidget(self._close_btn)
        root.addLayout(bar)

        # mode switch
        mode_row = QHBoxLayout()
        self._value_radio = QRadioButton("数值趋势")
        self._usage_radio = QRadioButton("区间用量")
        self._comparison_radio = QRadioButton("模型对比")
        self._monthly_radio = QRadioButton("月度统计")
        self._usage_radio.setChecked(True)
        self._value_radio.toggled.connect(lambda _: self._on_value_usage_toggled())
        self._usage_radio.toggled.connect(lambda _: self._on_value_usage_toggled())
        self._comparison_radio.toggled.connect(self._on_comparison_toggled)
        self._monthly_radio.toggled.connect(self._on_monthly_toggled)
        self._status_label = QLabel("")
        self._status_label.setObjectName("Secondary")
        self._hover_label = QLabel("")
        self._hover_label.setObjectName("Secondary")
        mode_row.addWidget(self._value_radio)
        mode_row.addWidget(self._usage_radio)
        mode_row.addWidget(self._comparison_radio)
        mode_row.addWidget(self._monthly_radio)
        mode_row.addWidget(self._status_label)
        mode_row.addStretch(1)
        mode_row.addWidget(self._hover_label)
        root.addLayout(mode_row)

        # chart
        self._chart = UsageChart()
        self._chart.hover_changed.connect(self._hover_label.setText)
        root.addWidget(self._chart, stretch=1)

        # summary
        self._summary_frame = QFrame()
        self._summary_frame.setObjectName("Card")
        self._summary_layout = QHBoxLayout(self._summary_frame)
        self._summary_layout.setSpacing(18)
        root.addWidget(self._summary_frame)

        self._update_toolbar_visibility()

    # -- events ----------------------------------------------------------
    def _refresh_provider_list(self) -> None:
        providers = self._vm.configured_providers()
        current = self._provider_combo.currentText()
        self._provider_combo.blockSignals(True)
        self._provider_combo.clear()
        if providers:
            self._provider_combo.addItems([name for _, name in providers])
            if current in [name for _, name in providers]:
                self._provider_combo.setCurrentText(current)
            else:
                self._provider_combo.setCurrentIndex(0)
                self._vm.set_provider(providers[0][0])
        else:
            self._provider_combo.addItem("（无账户）")
            self._vm.set_provider(None)
        self._provider_combo.blockSignals(False)

    def _on_provider_changed(self, name: str) -> None:
        mapping = {n: pid for pid, n in self._vm.configured_providers()}
        if name in mapping:
            self._vm.set_provider(mapping[name])
        if self._monthly_radio.isChecked():
            self._populate_months()

    def _on_range_changed(self, key: str) -> None:
        self._range_key = key
        is_custom = key == "自定义…"
        self._from_edit.setVisible(is_custom)
        self._to_edit.setVisible(is_custom)
        self._apply_range()

    def _on_custom_changed(self) -> None:
        if self._range_key != "自定义…":
            return
        self._apply_range()

    def _apply_range(self) -> None:
        if self._range_key == "自定义…":
            self._custom_from = self._from_edit.dateTime().toPython()  # type: ignore[assignment]
            self._custom_to = self._to_edit.dateTime().toPython()  # type: ignore[assignment]
            self._vm.set_range(self._custom_from, self._custom_to)
        elif self._range_key == "全部":
            self._vm.set_range(None, None)
        elif self._range_key == "今天":
            now = datetime.now()
            start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
            end_of_day = start_of_day + timedelta(days=1)
            self._vm.set_range(start_of_day, end_of_day)
        else:
            hours = _RANGE_PRESETS[self._range_key]
            assert isinstance(hours, int)
            since = datetime.now() - timedelta(hours=hours)
            self._vm.set_range(since, None)

    def _on_clear(self) -> None:
        from PySide6.QtWidgets import QMessageBox

        pid = self._vm.provider_id
        reply = QMessageBox.question(
            self,
            "清除统计",
            "确定要清除当前时间段范围内的使用记录吗？" if pid else "确定要清除全部使用记录吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._vm.clear_history(pid)

    def _on_manual_refresh(self) -> None:
        # Trigger a REAL provider refresh so a fresh sample is recorded at the
        # current time and the time axis advances. (Previously this only
        # re-read stale history, so the axis never moved and the click looked
        # like it did nothing.)
        self._refresh_btn.setEnabled(False)
        self._refresh_btn.setText("刷新中…")
        self._status_label.setText("正在刷新…")
        self._vm.refresh()

    def _on_refresh_completed(self) -> None:
        self._refresh_btn.setEnabled(True)
        self._refresh_btn.setText("刷新")
        self._update_status()

    def _update_status(self) -> None:
        if self._monthly_radio.isChecked():
            if self._vm.daily_series:
                self._status_label.setText(f"月度统计：{self._vm.month_label}")
            else:
                self._status_label.setText("该月份暂无数据。")
            return
        last = self._vm.summary.get("last_time") if self._vm.summary else None
        if last:
            self._status_label.setText(f"最近采样：{last}")
        elif self._vm.has_data:
            self._status_label.setText("")
        else:
            self._status_label.setText("暂无数据，请先刷新或等待自动刷新记录。")

    def _on_value_usage_toggled(self) -> None:
        """Exiting monthly mode back to a value/usage view reloads the data."""
        if self._monthly_radio.isChecked():
            return
        self._vm.set_monthly_mode(False)
        self._render()

    def _on_comparison_toggled(self, checked: bool) -> None:
        if checked:
            self._vm.load_comparison()

    def _on_monthly_toggled(self, checked: bool) -> None:
        self._update_toolbar_visibility()
        if checked:
            self._populate_months()
        else:
            self._vm.set_monthly_mode(False)
        self._render()

    def _on_month_changed(self, _index: int) -> None:
        key = self._month_combo.currentData()
        if isinstance(key, tuple) and len(key) == 2:
            self._vm.load_monthly(key[0], key[1])

    def _update_toolbar_visibility(self) -> None:
        monthly = self._monthly_radio.isChecked()
        self._month_label.setVisible(monthly)
        self._month_combo.setVisible(monthly)
        self._range_label.setVisible(not monthly)
        self._range_combo.setVisible(not monthly)
        self._from_edit.setVisible(not monthly and self._range_key == "自定义…")
        self._to_edit.setVisible(not monthly and self._range_key == "自定义…")

    def _populate_months(self) -> None:
        """Fill the month selector and load the default (current/latest) month."""
        months = self._vm.available_months()
        self._month_combo.blockSignals(True)
        self._month_combo.clear()
        if not months:
            self._month_combo.addItem("（无数据）")
            self._month_combo.blockSignals(False)
            self._vm.set_provider(self._vm.provider_id)
            return
        default = (datetime.now().year, datetime.now().month)
        if default not in months:
            default = months[0]
        for _i, (y, m) in enumerate(months):
            self._month_combo.addItem(f"{y}-{m:02d}", (y, m))
        self._month_combo.setCurrentIndex(
            next(i for i, (y, m) in enumerate(months) if (y, m) == default)
        )
        self._month_combo.blockSignals(False)
        self._vm.load_monthly(*default)

    @Slot()
    def _on_request_reload(self) -> None:
        if self._comparison_radio.isChecked():
            self._vm.load_comparison()
        elif self._monthly_radio.isChecked():
            key = self._month_combo.currentData()
            if isinstance(key, tuple) and len(key) == 2:
                self._vm.load_monthly(key[0], key[1])
            else:
                self._vm.reload()
        else:
            self._vm.reload()
        self._refresh_provider_list()

    def closeEvent(self, event: QCloseEvent) -> None:
        with contextlib.suppress(Exception):
            self._commands.remove_refresh_listener(self._refresh_listener)
        super().closeEvent(event)

    # -- rendering -------------------------------------------------------
    def _render(self) -> None:
        if self._comparison_radio.isChecked():
            items = self._vm.comparison_chart_items
            if items:
                self._chart.set_comparison_data(items)
            else:
                self._chart.clear()
            self._render_comparison_summary()
            return

        if self._monthly_radio.isChecked():
            if self._vm.daily_series:
                self._chart.set_daily_data(
                    self._vm.daily_series,
                    self._vm.format_usage_value,
                    unit=f"{self._vm.usage_unit}/天",
                    month_title=self._vm.month_label,
                )
            else:
                self._chart.clear()
            self._render_monthly_summary()
            return

        if self._vm.has_data and self._usage_radio.isChecked() and self._vm.usage_series:
            self._chart.set_data(
                self._vm.usage_series,
                self._vm.format_usage_value,
                mode=UsageChart.MODE_USAGE,
                unit=f"{self._vm.usage_unit}/次",
            )
        elif self._vm.has_data and self._value_radio.isChecked():
            self._chart.set_data(
                self._vm.value_series,
                self._vm.format_value,
                mode=UsageChart.MODE_VALUE,
                unit=self._vm.unit,
            )
        else:
            self._chart.clear()
        self._render_summary()
        self._update_status()

    def _render_summary(self) -> None:
        # clear old widgets
        while self._summary_layout.count():
            item = self._summary_layout.takeAt(0)
            w = item.widget()  # type: ignore[union-attr]
            if w is not None:
                w.deleteLater()

        s = self._vm.summary
        if not s:
            self._summary_layout.addWidget(QLabel("暂无数据，请先刷新或等待自动刷新记录。"))
            return

        total = s["total_usage"]
        avg = s["avg_per_refresh"]
        fmt = self._vm.format_value
        fmt_usage = self._vm.format_usage_value

        rows = [
            ("总使用量", fmt_usage(total) if total is not None else "—"),
            ("平均每次刷新", fmt_usage(avg) if avg is not None else "—"),
            ("刷新采样点", str(s["count"])),
            ("时间跨度", s["span"]),
            ("起始", f'{s["first_time"]} · {fmt(s["first_value"])}'),
            ("结束", f'{s["last_time"]} · {fmt(s["last_value"])}'),
        ]
        for label, value in rows:
            col = QVBoxLayout()
            col.setSpacing(2)
            title = QLabel(label)
            title.setObjectName("Secondary")
            val = QLabel(value)
            val.setObjectName("Primary")
            col.addWidget(title)
            col.addWidget(val)
            self._summary_layout.addLayout(col)
        self._summary_layout.addStretch(1)

    def _render_monthly_summary(self) -> None:
        while self._summary_layout.count():
            item = self._summary_layout.takeAt(0)
            w = item.widget()  # type: ignore[union-attr]
            if w is not None:
                w.deleteLater()

        s = self._vm.summary
        if not s:
            self._summary_layout.addWidget(
                QLabel("暂无数据，请先刷新或等待自动刷新记录。")
            )
            return

        total = s["total_usage"]
        days = s["days_with_usage"]
        month = s["month"]
        fmt = self._vm.format_usage_value
        avg = (total / days) if days else None

        rows = [
            ("月份", month),
            ("月度总使用量", fmt(total)),
            ("有用量天数", f"{days} 天"),
            ("日均使用量", fmt(avg) if avg is not None else "—"),
        ]
        for label, value in rows:
            col = QVBoxLayout()
            col.setSpacing(2)
            title = QLabel(label)
            title.setObjectName("Secondary")
            val = QLabel(value)
            val.setObjectName("Primary")
            col.addWidget(title)
            col.addWidget(val)
            self._summary_layout.addLayout(col)
        self._summary_layout.addStretch(1)

    def _render_comparison_summary(self) -> None:
        while self._summary_layout.count():
            item = self._summary_layout.takeAt(0)
            w = item.widget()  # type: ignore[union-attr]
            if w is not None:
                w.deleteLater()

        data = self._vm.comparison_summary
        if not data:
            self._summary_layout.addWidget(
                QLabel("暂无对比数据，请先配置多个账户并等待自动刷新记录。")
            )
            return

        for entry in data:
            col = QVBoxLayout()
            col.setSpacing(2)
            title = QLabel(entry["display_name"])
            title.setObjectName("Secondary")
            val = QLabel(f'{entry["formatted"]} {entry["unit"]}')
            val.setObjectName("Primary")
            col.addWidget(title)
            col.addWidget(val)
            self._summary_layout.addLayout(col)
        self._summary_layout.addStretch(1)
