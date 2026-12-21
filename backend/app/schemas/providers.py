from typing import Literal

from app.schemas.base import APIModel

ModelRole = Literal["planner", "writer", "fast", "vision"]
MODEL_ROLES: tuple[ModelRole, ...] = ("planner", "writer", "fast", "vision")


class Capabilities(APIModel):
    vision: bool = False
    web_search: bool = False
    json_schema: bool = False
    tools: bool = False
    streaming: bool = False
    max_context: int = 0


class ProviderInfo(APIModel):
    """One entry of `GET /v1/providers`."""

    name: str
    display_name: str
    is_default: bool
    models: dict[ModelRole, str]
    capabilities: Capabilities
