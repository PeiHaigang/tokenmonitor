"""Domain enums. No dependency on PySide6, HTTPX, or Windows APIs."""

from enum import StrEnum


class ProviderState(StrEnum):
    """Lifecycle / data state of a provider card."""

    NOT_CONFIGURED = "not_configured"
    LOADING = "loading"
    AVAILABLE = "available"
    PARTIAL = "partial"
    UNAUTHORIZED = "unauthorized"
    RATE_LIMITED = "rate_limited"
    OFFLINE = "offline"
    ERROR = "error"


class MetricKind(StrEnum):
    """Primary metric that a card highlights."""

    BALANCE = "balance"
    CREDITS = "credits"
    USAGE = "usage"
    COST = "cost"
    BUDGET = "budget"
    MIXED = "mixed"
    UNAVAILABLE = "unavailable"


class SpendDirection(StrEnum):
    """How the tracked primary metric relates to spend/usage.

    - INCREASE: the metric grows as usage grows (e.g. period cost, tokens, credits used).
    - DECREASE: the metric shrinks as usage grows (e.g. account balance, remaining credits).
    """

    INCREASE = "increase"
    DECREASE = "decrease"


class ProviderType(StrEnum):
    DEEPSEEK = "deepseek"
    SILICONFLOW = "siliconflow"
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    QODER = "qoder"
    CODEX = "codex"
    CUSTOM = "custom_http"


class ThemePreference(StrEnum):
    SYSTEM = "system"
    LIGHT = "light"
    DARK = "dark"
    LCD = "lcd"


class DockPosition(StrEnum):
    FREE = "free"
    TOP_LEFT = "top_left"
    TOP_RIGHT = "top_right"
    BOTTOM_LEFT = "bottom_left"
    BOTTOM_RIGHT = "bottom_right"


class StatusBarEdge(StrEnum):
    """Which screen edge the compact status bar docks to."""
    TOP = "top"
    BOTTOM = "bottom"
    LEFT = "left"
    RIGHT = "right"


class ConnectionStatus(StrEnum):
    """Outcome of a connection test."""

    SUCCESS = "success"
    UNAUTHORIZED = "unauthorized"
    PERMISSION_DENIED = "permission_denied"
    QUOTA_EXHAUSTED = "quota_exhausted"
    RATE_LIMITED = "rate_limited"
    NETWORK_ERROR = "network_error"
    FORMAT_ERROR = "format_error"
    UNSUPPORTED = "unsupported"
    UNKNOWN = "unknown"
