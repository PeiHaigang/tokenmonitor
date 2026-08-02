"""Structural protocols used across the architecture.

These are intentionally framework-agnostic so providers can be tested without
PySide6, HTTPX or the Windows API.
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol, runtime_checkable

from ai_token_monitor.domain.enums import ProviderType
from ai_token_monitor.domain.models import ConnectionResult, ProviderSnapshot


@runtime_checkable
class SecretResolver(Protocol):
    """Resolves a stored credential by reference."""

    def get_secret(self, reference: str) -> str | None: ...

    def set_secret(self, reference: str, value: str) -> None: ...

    def delete_secret(self, reference: str) -> None: ...


@runtime_checkable
class UsageProvider(Protocol):
    """A provider that can test a connection and produce a snapshot."""

    provider_type: ProviderType

    async def test_connection(self, config: ProviderConfig) -> ConnectionResult: ...

    async def get_snapshot(
        self,
        config: ProviderConfig,
        period_start: datetime,
        period_end: datetime,
    ) -> ProviderSnapshot: ...


from ai_token_monitor.domain.config import ProviderConfig  # noqa: E402
