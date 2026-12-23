"""Provider-neutral types shared by every model provider.

Conversation history is kept in one neutral shape so the agent can switch
models mid-conversation:

  {"role": "user", "content": "...", "files": [{"name", "way", "claude_id", "expires_at"}]}   (files only if there are any)
  {"role": "assistant", "text": "...", "tool_calls": [ToolCall...], "raw": {"provider": ..., "content": ...}}
  {"role": "tool", "results": [{"id": ..., "name": ..., "content": "...", "is_error": False}]}

A result's content is text, or (Claude's computer toolset) a list of text/image
blocks with "toolset": "computer"; other providers read it through content_text().

`raw` keeps the provider's own blocks (thinking, signatures) so the same
provider gets them back unchanged; other providers rebuild from text/tool_calls.
"""

from dataclasses import dataclass, field
from typing import Any, Protocol


# In the system text: what comes after this can differ with each question (the page open in Chrome, attached sheets).
# Claude caches the part before it, so a new chat pays for that part only once in a while; other models just read on.
CHANGING = "\n\n[About this question]\n"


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
    toolset: str | None = None  # "computer" for Claude's computer toolset members


def content_text(content) -> str:
    """A tool result as plain text: image blocks become "[screenshot]"."""
    if isinstance(content, str):
        return content
    parts = []
    for b in content or []:
        if isinstance(b, dict) and b.get("type") == "text":
            parts.append(str(b.get("text", "")))
        elif isinstance(b, dict) and b.get("type") == "image":
            parts.append("[screenshot]")
    return "\n".join(parts)


def user_text(m: dict) -> str:
    """A question as plain text, for models that can't open the files added to it (every model except Claude)."""
    names = ", ".join(f["name"] for f in m.get("files") or [])
    if not names:
        return m["content"]
    return (f"{m['content']}\n\n[The person attached: {names}. You can't see attached files; only Claude models can. "
            "If the question needs them, say so and suggest choosing a Claude model.]").strip()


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
