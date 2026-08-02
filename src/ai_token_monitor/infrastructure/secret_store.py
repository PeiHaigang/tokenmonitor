"""Secret storage via Windows Credential Locker (keyring) (spec §9.3).

Rules:
- Never write secrets to settings.json.
- If the system keyring is unavailable, refuse to silently fall back to a
  plaintext file. Callers surface a clear message instead.
"""

from __future__ import annotations

import keyring
from keyring.errors import KeyringError, PasswordDeleteError

SERVICE_NAME = "AiTokenMonitor"


class KeyringUnavailableError(RuntimeError):
    pass


class KeyringSecretStore:
    """Stores secrets in the OS credential locker."""

    def __init__(self, service_name: str = SERVICE_NAME) -> None:
        self._service = service_name

    @staticmethod
    def is_available() -> bool:
        try:
            backend = keyring.get_keyring()
            return backend is not None and backend.priority >= 0
        except KeyringError:
            return False

    def get_secret(self, reference: str) -> str | None:
        try:
            return keyring.get_password(self._service, reference)
        except KeyringError:
            return None

    def set_secret(self, reference: str, value: str) -> None:
        try:
            keyring.set_password(self._service, reference, value)
        except KeyringError as exc:  # pragma: no cover - backend failure
            raise KeyringUnavailableError(str(exc)) from exc

    def delete_secret(self, reference: str) -> None:
        try:
            keyring.delete_password(self._service, reference)
        except PasswordDeleteError:
            pass
        except KeyringError:
            pass


class InMemorySecretStore:
    """Test-only in-memory store. Never used in production paths."""

    def __init__(self) -> None:
        self._store: dict[str, str] = {}

    def get_secret(self, reference: str) -> str | None:
        return self._store.get(reference)

    def set_secret(self, reference: str, value: str) -> None:
        self._store[reference] = value

    def delete_secret(self, reference: str) -> None:
        self._store.pop(reference, None)
