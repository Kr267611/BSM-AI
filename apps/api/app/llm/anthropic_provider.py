"""Claude models through the official Anthropic SDK."""

import anthropic

from .base import LLMError, LLMResult, ToolCall, ToolSpec, Usage

# Models where the API can re-run a refused request on a fallback model
# inside the same call (server-side fallback, routed by refusal category).
FALLBACK_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5"}


def _to_claude(messages: list[dict]) -> list[dict]:
    out: list[dict] = []
    for m in messages:
        role = m["role"]
        if role == "user":
            out.append({"role": "user", "content": m["content"]})
        elif role == "assistant":
            raw = m.get("raw") or {}
            if raw.get("provider") == "anthropic":
                # Pass Claude's own blocks back unchanged (thinking, fallback blocks).
                content = raw["content"]
            else:
                content = []
                if m.get("text"):
                    content.append({"type": "text", "text": m["text"]})
                for tc in m.get("tool_calls", []):
                    content.append({"type": "tool_use", "id": tc.id, "name": tc.name, "input": tc.input})
                if not content:
                    content = [{"type": "text", "text": "(no text)"}]
            out.append({"role": "assistant", "content": content})
        elif role == "tool":
            out.append({
                "role": "user",
                "content": [
                    {"type": "tool_result", "tool_use_id": r["id"], "content": r["content"], "is_error": r["is_error"]}
                    for r in m["results"]
                ],
            })
    return out


class AnthropicProvider:
    name = "anthropic"

    def __init__(self) -> None:
        self.client = anthropic.AsyncAnthropic()

    async def complete(self, model, system, messages, tools: list[ToolSpec], effort="medium") -> LLMResult:
        kwargs = dict(
            model=model,
            max_tokens=16000,
            system=[{"type": "text", "text": system}],
            messages=_to_claude(messages),
            cache_control={"type": "ephemeral"},  # caches the stable prefix: tools + system + history
            thinking={"type": "adaptive", "display": "summarized"},
            output_config={"effort": effort},
        )
        if tools:
            kwargs["tools"] = [{"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools]

        try:
            if model in FALLBACK_MODELS:
                resp = await self.client.beta.messages.create(
                    betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs
                )
            else:
                resp = await self.client.messages.create(**kwargs)
        except anthropic.AuthenticationError as e:
            raise LLMError("Claude API key galat hai ya expire ho gayi (ANTHROPIC_API_KEY check karo).") from e
        except anthropic.PermissionDeniedError as e:
            raise LLMError(f"Is key ko {model} use karne ki permission nahi hai.") from e
        except anthropic.NotFoundError as e:
            raise LLMError(f"Model {model} nahi mila.") from e
        except anthropic.RateLimitError as e:
            raise LLMError("Claude rate limit lag gaya. Thodi der baad try karo.") from e
        except anthropic.BadRequestError as e:
            raise LLMError(f"Claude ne request reject ki: {e.message}") from e
        except anthropic.APIStatusError as e:
            raise LLMError(f"Claude server error ({e.status_code}). Thodi der baad try karo.") from e
        except anthropic.APIConnectionError as e:
            raise LLMError("Claude API tak connection nahi hua. Internet check karo.") from e

        data = resp.to_dict()
        text_parts, thinking_parts, calls, notes = [], [], [], []
        for block in data.get("content", []):
            t = block.get("type")
            if t == "text":
                text_parts.append(block.get("text", ""))
            elif t == "thinking":
                if block.get("thinking"):
                    thinking_parts.append(block["thinking"])
            elif t == "tool_use":
                calls.append(ToolCall(id=block["id"], name=block["name"], input=block.get("input") or {}))
            elif t == "fallback":
                notes.append(f"{block.get('from', {}).get('model')} ne mana kiya, {block.get('to', {}).get('model')} ne jawab diya")

        u = data.get("usage") or {}
        usage = Usage(
            input_tokens=u.get("input_tokens") or 0,
            output_tokens=u.get("output_tokens") or 0,
            cache_read_tokens=u.get("cache_read_input_tokens") or 0,
            cache_write_tokens=u.get("cache_creation_input_tokens") or 0,
        )
        stop_reason = data.get("stop_reason")
        stop = {"tool_use": "tool_use", "max_tokens": "max_tokens", "refusal": "refusal"}.get(stop_reason, "end")
        if calls and stop != "refusal":
            stop = "tool_use"
        return LLMResult(
            text="".join(text_parts).strip(),
            tool_calls=calls,
            usage=usage,
            stop=stop,
            served_model=data.get("model", model),
            thinking="\n".join(thinking_parts),
            raw={"provider": "anthropic", "content": data.get("content", [])},
            notes=notes,
        )
