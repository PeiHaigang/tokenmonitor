"""Domain errors. Providers raise these; the application layer maps them to states."""

from __future__ import annotations


class ProviderError(Exception):
    """Base class for all provider failures."""


class UnauthorizedError(ProviderError):
    """API key missing, malformed, or rejected (401)."""


class PermissionDeniedError(ProviderError):
    """Authenticated but lacking permission for the requested resource (403)."""


class QuotaExhaustedError(ProviderError):
    """Account or plan quota has been reached (e.g. Qoder status=restricted)."""


class RateLimitedError(ProviderError):
    """Too many requests (429)."""

    def __init__(self, message: str = "", retry_after_seconds: float | None = None) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class ResponseFormatError(ProviderError):
    """Response received but could not be parsed / recognized."""


class NetworkUnavailableError(ProviderError):
    """Network unreachable / timeout / connection failure."""


class NotConfiguredError(ProviderError):
    """Provider has no credentials configured."""


class UnsupportedOperationError(ProviderError):
    """The platform does not expose an automatic query capability."""
