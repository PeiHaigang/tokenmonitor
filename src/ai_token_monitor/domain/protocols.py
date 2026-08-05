"""Structural protocols used across the architecture.

These are intentionally framework-agnostic so providers can be tested without
PySide6, HTTPX or the Windows API.
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol, runtime_checkable

from ai_token_monitor.domain.enums import ProviderType
from ai_token_monitor.domain.models import ConnectionResult, ProviderSnapshot, UsageSample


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


@runtime_checkable
class UsageHistoryRecorder(Protocol):
    """Persists and reads per-refresh usage samples (statistics feature)."""

    def record_samples(self, samples: list[UsageSample]) -> None:
        """Append new samples and prune data older than the retention window."""
        ...

    def get_history(self, provider_id: str, since: datetime | None = None) -> list[UsageSample]:
        """Return samples for a provider, optionally filtered to ``since``."""
        ...

    def list_providers(self) -> list[str]:
        """Return ids of providers that have any recorded history."""
        ...

    def clear(self, provider_id: str | None) -> None:
        """Delete history for one provider, or all history when ``None``."""
        ...

    def set_retention_days(self, days: int) -> None:
        """Update the retention window in days."""
        ...
