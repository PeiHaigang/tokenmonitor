"""Shared fixtures for unit/integration tests (no GUI)."""

from __future__ import annotations

import pytest

from ai_token_monitor.infrastructure.http_client import HttpClient
from ai_token_monitor.infrastructure.secret_store import InMemorySecretStore


@pytest.fixture
def secret_store() -> InMemorySecretStore:
    return InMemorySecretStore()


@pytest.fixture
def http_client() -> HttpClient:
    return HttpClient(timeout_seconds=5.0, use_system_proxy=False)
