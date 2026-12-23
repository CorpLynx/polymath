"""Builds the set of configured providers from settings (keys) and providers.yaml (models per role), and
routes calls through the chosen provider and the optional `fallback_chain`.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import yaml

from app.config import Settings
from app.providers.anthropic import WEB_SEARCH_TOOL, AnthropicProvider
from app.providers.base import (
    CapabilityMissing,
    CompletionRequest,
    CompletionResult,
    LLMProvider,
    ProviderUnavailable,
    StreamEvent,
    missing_capability,
)
from app.providers.fake import FakeProvider
from app.schemas.providers import MODEL_ROLES, ModelRole, ProviderInfo

log = logging.getLogger("polymath.ai")


class ProviderRegistry:
    def __init__(
        self, providers: dict[str, LLMProvider], default: str, fallback_chain: list[str] | None = None
    ) -> None:
        self._providers = providers
        self.default_name = default
        self.fallback_chain = [name for name in fallback_chain or [] if name in providers]

    @classmethod
    def from_settings(cls, settings: Settings, config: dict[str, Any] | None = None) -> ProviderRegistry:
        """Providers with a key in settings, configured by providers.yaml (or `config`, for tests)."""
        if settings.mock_mode:
            return cls({"fake": FakeProvider()}, "fake")
        if config is None:
            config = _load_config(settings.providers_config)
        providers: dict[str, LLMProvider] = {}
        if settings.anthropic_api_key is not None and "anthropic" in config:
            entry = config["anthropic"]
            providers["anthropic"] = AnthropicProvider(
                models=_models(entry, "anthropic"),
                api_key=settings.anthropic_api_key.get_secret_value(),
                max_context=int(entry.get("max_context", 200_000)),
                web_search_tool=str(entry.get("web_search_tool", WEB_SEARCH_TOOL)),
                web_search_max_uses=int(entry.get("web_search_max_uses", 5)),
                timeout=float(entry.get("timeout_seconds", 120)),
            )
        chain = config.get("fallback_chain") or []
        if not isinstance(chain, list):
            raise ValueError("providers.yaml: fallback_chain must be a list of provider names")
        return cls(providers, settings.default_provider, [str(name) for name in chain])

    def names(self) -> list[str]:
        return list(self._providers)

    def resolve(self, preferred: str | None) -> LLMProvider | None:
        """The app's preferred provider if configured, else the default, else any configured one."""
        for name in (preferred, self.default_name):
            if name and name in self._providers:
                return self._providers[name]
        return next(iter(self._providers.values()), None)

    def router(self, preferred: str | None) -> ProviderRouter | None:
        """The resolved provider, then the rest of the fallback chain; None when no provider is configured."""
        primary = self.resolve(preferred)
        if primary is None:
            return None
        rest = [self._providers[name] for name in self.fallback_chain if name != primary.name]
        return ProviderRouter([primary, *rest])

    def describe(self) -> list[ProviderInfo]:
        default = self.resolve(None)
        return [
            ProviderInfo(
                name=p.name,
                display_name=p.display_name,
                is_default=p is default,
                models=dict(p.models),
                capabilities=p.capabilities,
            )
            for p in self._providers.values()
        ]


class ProviderRouter:
    """An LLMProvider that calls the chosen provider and, after ProviderUnavailable, the next in the chain.

    The chosen provider must have the capabilities a request needs (else CapabilityMissing, so the app can
    offer one that does); fallbacks without them are skipped. A stream falls back only before its first event.
    """

    def __init__(self, chain: list[LLMProvider]) -> None:
        if not chain:
            raise ValueError("a router needs at least one provider")
        self.chain = chain
        primary = chain[0]
        self.name = primary.name
        self.display_name = primary.display_name
        self.capabilities = primary.capabilities
        self.models: dict[ModelRole, str] = primary.models

    def _candidates(self, req: CompletionRequest) -> list[LLMProvider]:
        if (capability := missing_capability(self.capabilities, req)) is not None:
            raise CapabilityMissing(capability, self.name)
        return [p for p in self.chain if missing_capability(p.capabilities, req) is None]

    async def complete(self, req: CompletionRequest) -> CompletionResult:
        failure: ProviderUnavailable | None = None
        for provider in self._candidates(req):
            try:
                return await provider.complete(req)
            except ProviderUnavailable as exc:
                failure = exc
                _log_fallback(provider, req)
        assert failure is not None
        raise failure

    async def stream(self, req: CompletionRequest) -> AsyncIterator[StreamEvent]:
        failure: ProviderUnavailable | None = None
        for provider in self._candidates(req):
            events = provider.stream(req)
            try:
                first = await anext(events)
            except StopAsyncIteration:
                return
            except ProviderUnavailable as exc:
                failure = exc
                _log_fallback(provider, req)
                continue
            yield first
            async for event in events:
                yield event
            return
        assert failure is not None
        raise failure


def _log_fallback(provider: LLMProvider, req: CompletionRequest) -> None:
    log.warning(
        "provider_fallback",
        extra={"provider": provider.name, "role": req.role, "prompt_name": req.prompt_name},
    )


def _load_config(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text()) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a mapping of provider name to settings")
    return data


def _models(entry: dict[str, Any], provider: str) -> dict[ModelRole, str]:
    models = entry.get("models") or {}
    missing = [role for role in MODEL_ROLES if not models.get(role)]
    if missing:
        raise ValueError(f"providers.yaml: {provider} has no model for roles {missing}")
    return {role: str(models[role]) for role in MODEL_ROLES}
