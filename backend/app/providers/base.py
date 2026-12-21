"""Provider interface. Pipeline code asks for a model role; config maps roles to concrete models.

M0 only describes providers (name, models per role, capabilities). `complete` and `stream` arrive with the
first real adapter in M3.
"""

from typing import Protocol

from app.schemas.providers import Capabilities, ModelRole


class LLMProvider(Protocol):
    name: str
    display_name: str
    capabilities: Capabilities
    models: dict[ModelRole, str]
