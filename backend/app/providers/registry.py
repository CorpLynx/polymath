"""Builds the set of configured providers from settings (keys) and providers.yaml (models per role)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from app.config import Settings
from app.providers.anthropic import AnthropicProvider
from app.providers.base import LLMProvider
from app.providers.fake import FakeProvider
from app.schemas.providers import MODEL_ROLES, ModelRole, ProviderInfo


class ProviderRegistry:
    def __init__(self, providers: dict[str, LLMProvider], default: str) -> None:
        self._providers = providers
        self.default_name = default

    @classmethod
    def from_settings(cls, settings: Settings) -> ProviderRegistry:
        if settings.mock_mode:
            return cls({"fake": FakeProvider()}, "fake")
        config = _load_config(settings.providers_config)
        providers: dict[str, LLMProvider] = {}
        if settings.anthropic_api_key is not None and "anthropic" in config:
            entry = config["anthropic"]
            providers["anthropic"] = AnthropicProvider(
                models=_models(entry, "anthropic"), max_context=int(entry.get("max_context", 200_000))
            )
        return cls(providers, settings.default_provider)

    def names(self) -> list[str]:
        return list(self._providers)

    def resolve(self, preferred: str | None) -> LLMProvider | None:
        """The app's preferred provider if configured, else the default, else any configured one."""
        for name in (preferred, self.default_name):
            if name and name in self._providers:
                return self._providers[name]
        return next(iter(self._providers.values()), None)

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
