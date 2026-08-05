"""Provider editor dialog (spec §11.4)."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ai_token_monitor.application.commands import AppCommands
from ai_token_monitor.domain.config import ProviderConfig
from ai_token_monitor.domain.enums import ProviderType
from ai_token_monitor.domain.models import ConnectionResult
from ai_token_monitor.presentation.viewmodels.provider_editor_vm import (
    ProviderEditorViewModel,
)

_PROVIDER_LABELS = {
    ProviderType.DEEPSEEK.value: "DeepSeek",
    ProviderType.SILICONFLOW.value: "SiliconFlow",
    ProviderType.OPENAI.value: "OpenAI",
    ProviderType.ANTHROPIC.value: "Anthropic",
    ProviderType.QODER.value: "Qoder",
    ProviderType.CODEX.value: "Codex",
    ProviderType.CUSTOM.value: "自定义 OpenAI 兼容",
}


class ProviderEditorDialog(QDialog):
    def __init__(
        self,
        commands: AppCommands,
        existing: ProviderConfig | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("编辑账户" if existing else "添加账户")
        self.resize(460, 360)
        self._commands = commands
        self._vm = ProviderEditorViewModel(commands, existing=existing)

        self._build_ui()
        self._bind()
        self._reconfigure()

    # -- ui -------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        box = QGroupBox("账户信息")
        form = QFormLayout(box)

        self._type = QComboBox()
        self._type.addItems(
            [_PROVIDER_LABELS[t] for t in _PROVIDER_LABELS]
        )
        self._type.currentTextChanged.connect(self._on_type_changed)
        form.addRow("平台", self._type)

        self._name = QLineEdit()
        form.addRow("显示名称", self._name)

        self._key = QLineEdit()
        self._key.setEchoMode(QLineEdit.EchoMode.Password)
        self._key.setPlaceholderText("仅保存于系统凭据库")
        form.addRow("API Key", self._key)

        self._base = QLineEdit()
        self._base.setPlaceholderText("可选，覆盖默认 API 地址")
        form.addRow("Base URL", self._base)

        self._discover_btn = QPushButton("从本机 Codex 配置自动发现")
        self._discover_btn.setToolTip("Codex 套餐用量通过本地 codex app-server 读取，无需额外配置")
        self._discover_btn.clicked.connect(self._on_discover)
        self._discover_btn.setVisible(False)
        form.addRow("", self._discover_btn)

        self._org = QLineEdit()
        form.addRow("Organization ID", self._org)

        self._member = QLineEdit()
        form.addRow("Member ID", self._member)

        self._budget = QLineEdit()
        self._budget.setPlaceholderText("可选，月度预算")
        form.addRow("月度预算", self._budget)

        self._currency = QLineEdit()
        form.addRow("货币", self._currency)

        self._account_mode = QComboBox()
        self._account_mode.addItems(["teams", "personal"])
        self._account_mode.currentTextChanged.connect(self._reconfigure)
        form.addRow("账户模式", self._account_mode)

        self._manual = QLineEdit()
        self._manual.setPlaceholderText("手动填写剩余 Credits")
        form.addRow("手动 Credits", self._manual)

        root.addWidget(box)

        self._test_btn = QPushButton("测试连接")
        self._test_btn.clicked.connect(self._on_test)
        self._test_result = QPlainTextEdit()
        self._test_result.setReadOnly(True)
        self._test_result.setMaximumHeight(60)
        root.addWidget(self._test_btn)
        root.addWidget(self._test_result)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    # -- binding --------------------------------------------------------
    def _bind(self) -> None:
        self._type.setCurrentText(_PROVIDER_LABELS.get(self._vm.provider_type, "DeepSeek"))
        self._name.setText(self._vm.get_field("display_name"))
        self._key.setText(self._vm.get_field("api_key"))
        self._base.setText(self._vm.get_field("base_url"))
        self._org.setText(self._vm.get_field("organization_id"))
        self._member.setText(self._vm.get_field("member_id"))
        self._budget.setText(self._vm.get_field("monthly_budget"))
        self._currency.setText(self._vm.get_field("currency"))
        self._account_mode.setCurrentText(self._vm.get_field("account_mode"))
        self._manual.setText(self._vm.get_field("manual_credits_remaining"))

        self._name.textChanged.connect(lambda v: self._vm.set_field("display_name", v))
        self._key.textChanged.connect(lambda v: self._vm.set_field("api_key", v))
        self._base.textChanged.connect(lambda v: self._vm.set_field("base_url", v))
        self._org.textChanged.connect(lambda v: self._vm.set_field("organization_id", v))
        self._member.textChanged.connect(lambda v: self._vm.set_field("member_id", v))
        self._budget.textChanged.connect(lambda v: self._vm.set_field("monthly_budget", v))
        self._currency.textChanged.connect(lambda v: self._vm.set_field("currency", v))
        self._manual.textChanged.connect(
            lambda v: self._vm.set_field("manual_credits_remaining", v)
        )
        self._vm.tested.connect(self._show_test)

    def _on_type_changed(self, label: str) -> None:
        ptype = next(
            (k for k, v in _PROVIDER_LABELS.items() if v == label),
            ProviderType.DEEPSEEK.value,
        )
        self._vm.set_field("provider_type", ptype)
        self._reconfigure()

    def _reconfigure(self) -> None:
        ptype = self._vm.provider_type
        is_qoder = ptype == ProviderType.QODER.value
        is_custom = ptype == ProviderType.CUSTOM.value
        is_openai = ptype == ProviderType.OPENAI.value
        is_anthropic = ptype == ProviderType.ANTHROPIC.value
        is_codex = ptype == ProviderType.CODEX.value

        # Codex 通过本地 codex app-server 通信，无需 API Key、URL 等配置
        self._key.setVisible(not is_codex)
        self._base.setVisible(is_custom or is_qoder or is_anthropic or is_openai)
        self._org.setVisible(
            is_openai or (is_qoder and self._vm.get_field("account_mode") == "teams")
        )
        self._member.setVisible(is_qoder and self._vm.get_field("account_mode") == "teams")
        self._account_mode.setVisible(is_qoder)
        self._manual.setVisible(is_qoder and self._vm.get_field("account_mode") == "personal")
        self._discover_btn.setVisible(False)
        self._key.setPlaceholderText(
            "Teams 密钥" if is_qoder else "仅保存于系统凭据库"
        )

    # -- actions --------------------------------------------------------
    def _on_discover(self) -> None:
        # Codex 不再使用 ~/.codex/config.toml 获取配置，
        # 而是通过本地 codex app-server 直接读取套餐用量。
        # 用户只需确保已通过 codex login 登录即可。
        self._test_result.setPlainText(
            "Codex 通过本地 app-server 获取套餐用量，无需额外配置。\n"
            "请确保已在终端执行 codex login 登录。"
        )

    def _on_test(self) -> None:
        self._test_result.setPlainText("测试中…")
        self._vm.test()

    def _show_test(self, result: ConnectionResult) -> None:
        self._test_result.setPlainText(f"[{result.status.value}] {result.message}")

    def _on_accept(self) -> None:
        self._vm.save()
        self.accept()
