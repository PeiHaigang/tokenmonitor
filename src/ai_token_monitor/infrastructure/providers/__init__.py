"""Provider factory (spec §7)."""

from __future__ import annotations

from ai_token_monitor.domain.enums import ProviderType
from ai_token_monitor.domain.protocols import SecretResolver, UsageProvider
from ai_token_monitor.infrastructure.http_client import HttpClient
from ai_token_monitor.infrastructure.providers.anthropic import AnthropicProvider
from ai_token_monitor.infrastructure.providers.codex import CodexProvider
from ai_token_monitor.infrastructure.providers.custom_http import CustomHttpProvider
from ai_token_monitor.infrastructure.providers.deepseek import DeepSeekProvider
from ai_token_monitor.infrastructure.providers.openai import OpenAIProvider
from ai_token_monitor.infrastructure.providers.qoder import QoderCreditsProvider
from ai_token_monitor.infrastructure.providers.siliconflow import SiliconFlowProvider

_FACTORIES = {
    ProviderType.DEEPSEEK: DeepSeekProvider,
    ProviderType.SILICONFLOW: SiliconFlowProvider,
    ProviderType.OPENAI: OpenAIProvider,
    ProviderType.ANTHROPIC: AnthropicProvider,
    ProviderType.QODER: QoderCreditsProvider,
    ProviderType.CODEX: CodexProvider,
    ProviderType.CUSTOM: CustomHttpProvider,
}


def create_provider(
    provider_type: ProviderType,
    http_client: HttpClient,
    secret_store: SecretResolver,
) -> UsageProvider:
    factory = _FACTORIES.get(provider_type)
    if factory is None:
        raise ValueError(f"Unsupported provider type: {provider_type}")
    return factory(http_client, secret_store)  # type: ignore[return-value]
