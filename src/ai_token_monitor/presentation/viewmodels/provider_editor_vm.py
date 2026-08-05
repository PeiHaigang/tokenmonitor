"""Provider editor view model (spec §11.4)."""

from __future__ import annotations

import asyncio
import uuid
from decimal import Decimal, InvalidOperation
from typing import Any

from PySide6.QtCore import QObject, Signal

from ai_token_monitor.application.commands import AppCommands
from ai_token_monitor.domain.config import ProviderConfig
from ai_token_monitor.domain.enums import ProviderType


class ProviderEditorViewModel(QObject):
    tested = Signal(object)  # ConnectionResult

    def __init__(
        self, commands: AppCommands, existing: ProviderConfig | None = None
    ) -> None:
        super().__init__()
        self._commands = commands
        self._existing = existing
        self._fields: dict[str, Any] = self._defaults(existing)

    @staticmethod
    def _defaults(existing: ProviderConfig | None) -> dict[str, Any]:
        if existing is None:
            return {
                "provider_type": ProviderType.DEEPSEEK.value,
                "display_name": "",
                "api_key": "",
                "base_url": "",
                "organization_id": "",
                "member_id": "",
                "monthly_budget": "",
                "currency": "",
                "account_mode": "teams",
                "manual_credits_remaining": "",
            }
        opts = existing.options or {}
        return {
            "provider_type": existing.provider_type,
            "display_name": existing.display_name,
            "api_key": "",
            "base_url": existing.base_url or "",
            "organization_id": existing.organization_id or "",
            "member_id": existing.member_id or "",
            "monthly_budget": (
                "" if existing.monthly_budget is None else str(existing.monthly_budget)
            ),
            "currency": existing.currency or "",
            "account_mode": opts.get("account_mode", "teams"),
            "manual_credits_remaining": opts.get("manual_credits_remaining", ""),
        }

    # -- field access ---------------------------------------------------
    def set_field(self, name: str, value: Any) -> None:
        self._fields[name] = value

    def get_field(self, name: str, default: Any = "") -> Any:
        return self._fields.get(name, default)

    @property
    def provider_type(self) -> str:
        return str(self._fields["provider_type"])

    @property
    def is_qoder(self) -> bool:
        return self.provider_type == ProviderType.QODER.value

    @property
    def is_custom(self) -> bool:
        return self.provider_type == ProviderType.CUSTOM.value

    # -- build ----------------------------------------------------------
    def build_config(self) -> ProviderConfig:
        ptype = self._fields["provider_type"]
        name = self._fields["display_name"].strip() or f"{ptype} 账户"
        try:
            raw = self._fields["monthly_budget"]
            budget = Decimal(str(raw)) if raw else None
        except (InvalidOperation, ValueError):
            budget = None

        options: dict[str, Any] = {}
        if self.is_qoder:
            options["account_mode"] = self._fields["account_mode"]
            if self._fields["account_mode"] == "personal":
                raw = self._fields["manual_credits_remaining"]
                if raw:
                    options["manual_credits_remaining"] = Decimal(str(raw))
        if self.is_custom:
            options["paths"] = {
                "balance": "data.balance",
                "total_tokens": "usage.total_tokens",
            }

        config = ProviderConfig(
            id=self._existing.id if self._existing else f"{ptype}_{uuid.uuid4().hex[:8]}",
            provider_type=ptype,
            display_name=name,
            enabled=True,
            base_url=self._fields["base_url"].strip() or None,
            organization_id=self._fields["organization_id"].strip() or None,
            member_id=self._fields["member_id"].strip() or None,
            monthly_budget=budget,
            currency=self._fields["currency"].strip() or None,
            options=options,
            secret_reference=self._existing.secret_reference if self._existing else None,
        )
        return config

    # -- actions --------------------------------------------------------
    def test(self) -> None:
        config = self.build_config()
        secret = self._fields["api_key"].strip()
        asyncio.ensure_future(self._test(config, secret))

    async def _test(self, config: ProviderConfig, secret: str) -> None:
        if secret:
            self._commands.upsert_provider(config, secret)
        result = await self._commands.test_provider(config)
        self.tested.emit(result)

    def save(self) -> ProviderConfig:
        config = self.build_config()
        secret = self._fields["api_key"].strip()
        return self._commands.upsert_provider(config, secret or None)
