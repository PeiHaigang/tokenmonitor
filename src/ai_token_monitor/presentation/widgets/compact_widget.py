"""Compact mode widget (spec §12.1, §13). Minimal per-provider chips."""

from __future__ import annotations

from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QWidget

from ai_token_monitor.presentation.viewmodels.provider_card_vm import (
    ProviderCardViewModel,
)


class CompactWidget(QFrame):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(10, 6, 10, 6)
        self._layout.setSpacing(14)
        self._cards: list[ProviderCardViewModel] = []

    def set_cards(self, cards: list[ProviderCardViewModel]) -> None:
        self._cards = cards
        self.update()

    def update(self) -> None:  # type: ignore[override]  # noqa: A003
        while self._layout.count():
            item = self._layout.takeAt(0)
            if item.widget():  # type: ignore[union-attr]
                item.widget().deleteLater()  # type: ignore[union-attr]
        for vm in self._cards:
            chip = QHBoxLayout()
            dot = QLabel("●")
            dot.setStyleSheet(f"color: {vm.status_color()};font-size: 10px;")
            name = QLabel(vm.config.display_name)
            name.setObjectName("Secondary")
            value = QLabel(vm.primary_text())
            value.setObjectName("Title")
            chip.addWidget(dot)
            chip.addWidget(name)
            chip.addWidget(value)
            self._layout.addLayout(chip)
        self._layout.addStretch(1)
