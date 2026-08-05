"""About dialog (spec §11.6)."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from ai_token_monitor.presentation.viewmodels.about_vm import AboutViewModel


class AboutDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("关于")
        self.resize(360, 200)
        vm = AboutViewModel()

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"<b>{vm.app_name}</b>  v{vm.version}"))
        layout.addWidget(QLabel(vm.description))
        links = "<br>".join(f'<a href="{url}">{name}</a>' for name, url in vm.links)
        link_label = QLabel(links)
        link_label.setOpenExternalLinks(True)
        layout.addWidget(link_label)
        layout.addStretch(1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
