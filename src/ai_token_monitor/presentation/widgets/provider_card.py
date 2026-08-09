"""Provider card widget (spec §12.3)."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ai_token_monitor.domain.enums import ProviderState
from ai_token_monitor.presentation.viewmodels.provider_card_vm import (
    ProviderCardViewModel,
)

_PERSONAL_USAGE_URL = "https://qoder.com.cn/account/usage"


class ProviderCard(QFrame):
    refresh_requested = Signal(str)
    edit_requested = Signal(str)
    remove_requested = Signal(str)

    def __init__(self, vm: ProviderCardViewModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.vm = vm
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        self._build_ui()
        self.update()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(6)

        # header
        header = QHBoxLayout()
        self._title = QLabel()
        self._title.setObjectName("Title")
        self._title.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        self._status = QLabel()
        self._status.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred
        )
        header.addWidget(self._title, 1)
        header.addWidget(self._status)

        self._menu_btn = QPushButton("⋮")
        self._menu_btn.setObjectName("Icon")
        self._menu_btn.setFixedSize(24, 24)
        self._menu_btn.clicked.connect(self._open_menu)
        header.addWidget(self._menu_btn)

        self._refresh_btn = QPushButton("↻")
        self._refresh_btn.setObjectName("Icon")
        self._refresh_btn.setFixedSize(24, 24)
        self._refresh_btn.clicked.connect(lambda: self.refresh_requested.emit(self.vm.provider_id))
        header.addWidget(self._refresh_btn)
        root.addLayout(header)

        # primary
        self._primary = QLabel()
        self._primary.setObjectName("Primary")
        self._primary.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        self._primary_label = QLabel()
        self._primary_label.setObjectName("Secondary")
        self._primary_label.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred
        )
        prim = QHBoxLayout()
        prim.addWidget(self._primary, 1)
        prim.addWidget(self._primary_label)
        root.addLayout(prim)

        self._secondary = QLabel()
        self._secondary.setObjectName("Secondary")
        self._secondary.setWordWrap(True)
        self._secondary.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        root.addWidget(self._secondary)

        self._progress = QProgressBar()
        self._progress.setTextVisible(False)
        self._progress.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        root.addWidget(self._progress)

        self._quota = QVBoxLayout()
        self._quota.setSizeConstraint(QVBoxLayout.SizeConstraint.SetNoConstraint)
        root.addLayout(self._quota, 1)

        self._tokens = QLabel()
        self._tokens.setObjectName("Secondary")
        self._tokens.setWordWrap(True)
        self._tokens.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        root.addWidget(self._tokens)

        self._error = QLabel()
        self._error.setObjectName("ErrorText")
        self._error.setWordWrap(True)
        self._error.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        root.addWidget(self._error)

        self._updated = QLabel()
        self._updated.setObjectName("Secondary")
        root.addWidget(self._updated)

    def _open_menu(self) -> None:
        menu = QMenu(self)
        menu.addAction("刷新", lambda: self.refresh_requested.emit(self.vm.provider_id))
        menu.addAction("编辑", lambda: self.edit_requested.emit(self.vm.provider_id))
        menu.addAction("删除", lambda: self.remove_requested.emit(self.vm.provider_id))
        menu.exec(self._menu_btn.mapToGlobal(self._menu_btn.rect().bottomLeft()))

    def update(self) -> None:  # type: ignore[override]  # noqa: A003
        vm = self.vm
        self.setProperty("status", vm.snapshot.state.value)
        if self.style() is not None:
            self.style().unpolish(self)
            self.style().polish(self)

        self._title.setText(vm.config.display_name)
        self._status.setText(vm.status_label())
        self._status.setStyleSheet(f"color: {vm.status_color()};")

        self._primary.setText(vm.primary_text())
        self._primary_label.setText(vm.primary_label())
        self._secondary.setText(vm.secondary_text())

        pct = vm.progress()
        if pct < 0:
            self._progress.hide()
        else:
            self._progress.show()
            self._progress.setValue(pct)

        self._set_quota(vm)
        self._tokens.setText(vm.tokens_text())
        self._tokens.setVisible(bool(vm.tokens_text()))

        self._error.setText(vm.error_text())
        self._error.setVisible(bool(vm.error_text()))

        self._updated.setText(vm.updated_text())
        self._updated.setVisible(vm.snapshot.state != ProviderState.NOT_CONFIGURED)

        if vm.is_qoder_personal_no_data:
            self._error.setText("官方个人用量 API 暂未开放")
            self._error.setVisible(True)

    def _set_quota(self, vm: ProviderCardViewModel) -> None:
        # clear previous
        while self._quota.count():
            item = self._quota.takeAt(0)
            if item.widget():  # type: ignore[union-attr]
                item.widget().deleteLater()  # type: ignore[union-attr]
        for name, text, pct in vm.quota_rows():
            row = QHBoxLayout()
            row.setSpacing(8)

            label = QLabel(name)
            label.setObjectName("Secondary")
            label.setWordWrap(False)
            label.setSizePolicy(
                QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred
            )
            label.setMinimumWidth(40)
            label.setToolTip(name)

            value = QLabel(text)
            value.setObjectName("Secondary")
            value.setWordWrap(False)
            value.setSizePolicy(
                QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred
            )
            value.setMinimumWidth(50)
            value.setToolTip(text)

            bar = QProgressBar()
            bar.setTextVisible(False)
            bar.setMaximum(100)
            bar.setValue(pct)
            bar.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
            )
            row.addWidget(label)
            row.addWidget(value)
            row.addWidget(bar, 1)
            self._quota.addLayout(row)
