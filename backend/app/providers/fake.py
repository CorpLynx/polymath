from dataclasses import dataclass, field

from app.schemas.providers import Capabilities, ModelRole


@dataclass
class FakeProvider:
    """Mock-mode provider: no network, no key, no cost. Canned structured outputs arrive with the first
    AI call in M3; until then it only describes itself, so the app's provider list and picker have data."""

    name: str = "fake"
    display_name: str = "Fake (mock mode)"
    models: dict[ModelRole, str] = field(
        default_factory=lambda: {
            "planner": "fake-planner",
            "writer": "fake-writer",
            "fast": "fake-fast",
            "vision": "fake-vision",
        }
    )
    capabilities: Capabilities = field(
        default_factory=lambda: Capabilities(
            vision=True, web_search=True, json_schema=True, tools=True, streaming=True, max_context=200_000
        )
    )
