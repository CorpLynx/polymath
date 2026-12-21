from dataclasses import dataclass, field

from app.schemas.providers import Capabilities, ModelRole


@dataclass
class AnthropicProvider:
    """Claude API adapter (the default provider). Calls are implemented in M3."""

    models: dict[ModelRole, str]
    max_context: int = 200_000
    name: str = "anthropic"
    display_name: str = "Claude"
    capabilities: Capabilities = field(init=False)

    def __post_init__(self) -> None:
        # Claude supports images, server-side web search, tool use / JSON schema output and streaming.
        self.capabilities = Capabilities(
            vision=True,
            web_search=True,
            json_schema=True,
            tools=True,
            streaming=True,
            max_context=self.max_context,
        )
