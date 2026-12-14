"""Provider-neutral types shared by every model provider.

Conversation history is kept in one neutral shape so the agent can switch
models mid-conversation:

  {"role": "user", "content": "..."}
  {"role": "assistant", "text": "...", "tool_calls": [ToolCall...], "raw": {"provider": ..., "content": ...}}
  {"role": "tool", "results": [{"id": ..., "name": ..., "content": "...", "is_error": False}]}

`raw` keeps the provider's own blocks (thinking, signatures) so the same
provider gets them back unchanged; other providers rebuild from text/tool_calls.
"""

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class ToolSpec:
    name: str
    description: str
    input_schema: dict


@dataclass
class ToolCall:
    id: str
    name: str
    input: dict


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    web_searches: int = 0  # Claude's web search tool, billed per search


@dataclass
class LLMResult:
    text: str
    tool_calls: list[ToolCall]
    usage: Usage
    stop: str  # "tool_use" | "end" | "max_tokens" | "refusal"
    served_model: str
    thinking: str = ""
    raw: Any = None
    notes: list[str] = field(default_factory=list)
    files: list[dict] = field(default_factory=list)  # files the model made: {file_id, name, mime}


class LLMError(Exception):
    """A provider call failed; message is safe to show to the user."""


class Provider(Protocol):
    name: str

    async def complete(
        self,
        model: str,
        system: str,
        messages: list[dict],
        tools: list[ToolSpec],
        effort: str = "medium",
    ) -> LLMResult: ...
