"""OpenAI models through the official openai SDK (Chat Completions with tools).

The same class also serves xAI Grok: xAI's API accepts the OpenAI SDK with
base_url https://api.x.ai/v1 and an XAI_API_KEY.
"""

import json
import os

from openai import APIConnectionError, APIStatusError, AsyncOpenAI, AuthenticationError, RateLimitError

from .base import LLMError, LLMResult, ToolCall, ToolSpec, Usage, content_text, user_text


def _to_openai(system: str, messages: list[dict]) -> list[dict]:
    out: list[dict] = [{"role": "system", "content": system}]
    for m in messages:
        role = m["role"]
        if role == "user":
            out.append({"role": "user", "content": user_text(m)})
        elif role == "assistant":
            msg: dict = {"role": "assistant", "content": m.get("text") or None}
            if m.get("tool_calls"):
                msg["tool_calls"] = [
                    {"id": tc.id, "type": "function", "function": {"name": tc.name, "arguments": json.dumps(tc.input)}}
                    for tc in m["tool_calls"]
                ]
            out.append(msg)
        elif role == "tool":
            for r in m["results"]:
                out.append({"role": "tool", "tool_call_id": r["id"], "content": content_text(r["content"])})
    return out


class OpenAIProvider:
    def __init__(self, name: str = "openai", label: str = "OpenAI", key_env: str = "OPENAI_API_KEY",
                 base_url: str | None = None) -> None:
        self.name = name
        self.label = label
        self.key_env = key_env
        self.client = AsyncOpenAI(api_key=os.getenv(key_env), base_url=base_url)

    async def complete(self, model, system, messages, tools: list[ToolSpec], effort="medium") -> LLMResult:
        kwargs = dict(model=model, messages=_to_openai(system, messages))
        if tools:
            kwargs["tools"] = [
                {"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.input_schema}}
                for t in tools
            ]
        try:
            resp = await self.client.chat.completions.create(**kwargs)
        except AuthenticationError as e:
            raise LLMError(f"{self.label} API key is wrong (check {self.key_env}).") from e
        except RateLimitError as e:
            raise LLMError(f"{self.label} limit reached for now (free quota or credits used up).") from e
        except APIStatusError as e:
            raise LLMError(f"{self.label} error ({e.status_code}) for model '{model}'.") from e
        except APIConnectionError as e:
            raise LLMError(f"Could not reach the {self.label} API.") from e

        choice = resp.choices[0]
        msg = choice.message
        calls = []
        for tc in msg.tool_calls or []:
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {}
            calls.append(ToolCall(id=tc.id, name=tc.function.name, input=args))
        u = resp.usage
        cached = 0
        if u is not None and getattr(u, "prompt_tokens_details", None) is not None:
            cached = getattr(u.prompt_tokens_details, "cached_tokens", 0) or 0
        usage = Usage(
            input_tokens=max(0, (u.prompt_tokens if u else 0) - cached),
            output_tokens=u.completion_tokens if u else 0,
            cache_read_tokens=cached,
        )
        stop = {"tool_calls": "tool_use", "length": "max_tokens", "content_filter": "refusal"}.get(choice.finish_reason, "end")
        if calls:
            stop = "tool_use"
        return LLMResult(
            text=(msg.content or "").strip(),
            tool_calls=calls,
            usage=usage,
            stop=stop,
            served_model=resp.model or model,
            raw={"provider": self.name},
        )
