"""Provider registry (spec §7, §9).

Builds live ``UsageProvider`` instances from persisted ``ProviderConfig``.
"""

from __future__ import annotations

from ai_token_monitor.domain.config import ProviderConfig
from ai_token_monitor.domain.enums import ProviderType
from ai_token_monitor.domain.protocols import SecretResolver, UsageProvider
from ai_token_monitor.infrastructure.http_client import HttpClient
from ai_token_monitor.infrastructure.providers import create_provider


class ProviderRegistry:
    def __init__(
        self,
        http_client: HttpClient,
        secret_store: SecretResolver,
        configs: list[ProviderConfig] | None = None,
    ) -> None:
        self._http = http_client
        self._secrets = secret_store
        self._configs: dict[str, ProviderConfig] = {
            c.id: c for c in (configs or [])
        }
        self._instances: dict[str, UsageProvider] = {}

    def set_configs(self, configs: list[ProviderConfig]) -> None:
        self._configs = {c.id: c for c in configs}
        self._instances.clear()

    @property
    def http_client(self) -> HttpClient:
        return self._http

    @property
    def configs(self) -> list[ProviderConfig]:
        return list(self._configs.values())

    def get_config(self, provider_id: str) -> ProviderConfig | None:
        return self._configs.get(provider_id)

    def get_provider(self, config: ProviderConfig) -> UsageProvider:
        cached = self._instances.get(config.id)
        if cached is not None:
            return cached
        provider = create_provider(
            ProviderType(config.provider_type), self._http, self._secrets
        )
        self._instances[config.id] = provider
        return provider

    def enabled_configs(self) -> list[ProviderConfig]:
        return [c for c in self._configs.values() if c.enabled]
