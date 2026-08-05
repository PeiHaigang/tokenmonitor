"""Pydantic configuration models (spec §6.2).

Only plain serializable data here; no secrets, no paths that depend on the OS.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field

from ai_token_monitor.domain.enums import DockPosition, StatusBarEdge, ThemePreference


class ProviderConfig(BaseModel):
    id: str
    provider_type: str
    display_name: str
    enabled: bool = True

    base_url: str | None = None
    organization_id: str | None = None
    member_id: str | None = None

    monthly_budget: Decimal | None = Field(default=None, ge=0)
    currency: str | None = None

    options: dict[str, Any] = Field(default_factory=dict)
    secret_reference: str | None = None


class AppSettings(BaseModel):
    model_config = {"extra": "ignore"}

    refresh_interval_minutes: int = Field(default=5, ge=1, le=60)
    theme: ThemePreference = ThemePreference.SYSTEM
    compact_mode: bool = False
    always_on_top: bool = True
    lock_position: bool = False
    dock_position: DockPosition = DockPosition.FREE
    status_bar_enabled: bool = True
    status_bar_edge: StatusBarEdge = StatusBarEdge.TOP
    status_bar_carousel_seconds: int = Field(default=4, ge=2, le=30)
    opacity: float = Field(default=0.96, ge=0.70, le=1.0)
    start_with_windows: bool = False
    start_hidden: bool = False
    network_timeout_seconds: float = Field(default=15.0, ge=1.0, le=120.0)
    use_system_proxy: bool = True
    providers: list[ProviderConfig] = Field(default_factory=list)
    decimal_places: int = Field(default=2, ge=0, le=4)
    primary_metric: dict[str, str] = Field(default_factory=dict)
    usage_history_retention_days: int = Field(default=90, ge=1, le=3650)
