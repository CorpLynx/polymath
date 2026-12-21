## AI provider layer

Every model call in the backend goes through one `LLMProvider` interface, so Claude (the default), Gemini, OpenAI and any OpenAI-compatible endpoint (local models through Ollama, LM Studio or vLLM, plus gateways) are interchangeable by configuration.

```python
class LLMProvider(Protocol):
    name: str
    capabilities: Capabilities   # vision, web_search, json_schema, tools, streaming, max_context

    async def complete(self, req: CompletionRequest) -> CompletionResult: ...
    def stream(self, req: CompletionRequest) -> AsyncIterator[StreamEvent]: ...

class CompletionRequest(BaseModel):
    role: ModelRole              # planner | writer | fast | vision
    system: str
    messages: list[Message]      # text and image parts
    response_schema: type[BaseModel] | None = None
    tools: list[ToolSpec] = []
    web_search: bool = False
    max_tokens: int = 4096
    temperature: float = 0.4
```

| Adapter | Covers | Structured output | Web search |
| --- | --- | --- | --- |
| `anthropic.py` (default) | Claude API | Tool-use or native JSON schema | Claude’s server-side web search tool |
| `gemini.py` | Gemini API | Native response schema | Google Search grounding |
| `openai_compat.py` | OpenAI, OpenCode gateway, Ollama, LM Studio, vLLM, OpenRouter | JSON schema where supported, else prompt-and-validate | OpenAI’s web search tool where available, else the backend’s search tool loop |

### Rules

- **Model roles, not model names, in pipeline code.** `providers.yaml` maps each role to a model per provider. Claude defaults: planner and writer `claude-sonnet-5-5` (planner MAY use `claude-opus-5-5`), fast `claude-haiku-5-5`, vision `claude-sonnet-5-5`. Other providers’ model names are left for the user to fill in.
- **Capability fallback.** When a provider lacks native web search, the backend runs its own tool loop with the search API from Content sourcing. When it lacks vision, critique is disabled for that provider and the app says so.
- **Structured output always validated.** Every response with a `response_schema` is parsed with Pydantic. On failure, one repair call sends the validation errors back; a second failure fails the stage with a clear error.
- **Retries.** Exponential backoff on 429 and 5xx (3 tries). An optional `fallback_chain` in config moves to the next provider after that.
- **Cost control.** Log input and output tokens per call and per job. `MAX_BUILD_TOKENS` caps a build; the job pauses and reports if it would exceed it. Use prompt caching where the provider supports it.
- **Selection.** `GET /v1/providers` lists configured providers and their capabilities. The app sends a preferred provider per request; the backend validates it and falls back to the default.
- **Keys** live only in backend environment variables (`ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY`, `OPENAI_COMPAT_BASE_URL`, `OPENAI_COMPAT_API_KEY`).

Open question: “OpenCode” is assumed to mean an OpenAI-compatible endpoint (for example the OpenCode Zen gateway) configured through `openai_compat.py`. If it means driving the OpenCode agent itself, that needs its own adapter.
