"""Gemini models through Google's official google-genai SDK."""

import os
import uuid

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from .base import LLMError, LLMResult, ToolCall, ToolSpec, Usage, content_text, user_text


def _to_gemini(messages: list[dict]) -> list:
    contents: list = []
    for m in messages:
        role = m["role"]
        if role == "user":
            contents.append(types.Content(role="user", parts=[types.Part.from_text(text=user_text(m))]))
        elif role == "assistant":
            raw = m.get("raw") or {}
            if raw.get("provider") == "gemini" and raw.get("content") is not None:
                contents.append(raw["content"])  # keeps Gemini's thought signatures
                continue
            parts = []
            if m.get("text"):
                parts.append(types.Part.from_text(text=m["text"]))
            for tc in m.get("tool_calls", []):
                parts.append(types.Part(function_call=types.FunctionCall(name=tc.name, args=tc.input)))
            if parts:
                contents.append(types.Content(role="model", parts=parts))
        elif role == "tool":
            contents.append(types.Content(role="user", parts=[
                types.Part.from_function_response(name=r["name"], response={"result": content_text(r["content"])}) for r in m["results"]
            ]))
    return contents


class GeminiProvider:
    name = "gemini"

    def __init__(self) -> None:
        self.client = genai.Client(api_key=os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))

    async def complete(self, model, system, messages, tools: list[ToolSpec], effort="medium") -> LLMResult:
        config_kwargs: dict = {"system_instruction": system}
        if tools:
            config_kwargs["tools"] = [types.Tool(function_declarations=[
                types.FunctionDeclaration(name=t.name, description=t.description, parameters_json_schema=t.input_schema)
                for t in tools
            ])]
            config_kwargs["automatic_function_calling"] = types.AutomaticFunctionCallingConfig(disable=True)
        try:
            resp = await self.client.aio.models.generate_content(
                model=model, contents=_to_gemini(messages), config=types.GenerateContentConfig(**config_kwargs)
            )
        except genai_errors.ClientError as e:
            raise LLMError(f"Gemini rejected the request ({e.code}): check the key and model ID '{model}'.") from e
        except genai_errors.ServerError as e:
            raise LLMError("Gemini server error. Please try again shortly.") from e

        cand = resp.candidates[0] if resp.candidates else None
        parts = (cand.content.parts if cand and cand.content else None) or []
        text = "".join(p.text for p in parts if getattr(p, "text", None) and not getattr(p, "thought", False))
        calls = [
            ToolCall(id=f"gem_{uuid.uuid4().hex[:12]}", name=p.function_call.name, input=dict(p.function_call.args or {}))
            for p in parts
            if getattr(p, "function_call", None)
        ]
        um = resp.usage_metadata
        cached = (getattr(um, "cached_content_token_count", 0) or 0) if um else 0
        usage = Usage(
            input_tokens=max(0, ((um.prompt_token_count or 0) if um else 0) - cached),
            output_tokens=((um.candidates_token_count or 0) + (getattr(um, "thoughts_token_count", 0) or 0)) if um else 0,
            cache_read_tokens=cached,
        )
        finish = str(getattr(cand, "finish_reason", "") or "")
        stop = "tool_use" if calls else ("max_tokens" if "MAX_TOKENS" in finish else "refusal" if "SAFETY" in finish else "end")
        return LLMResult(
            text=text.strip(),
            tool_calls=calls,
            usage=usage,
            stop=stop,
            served_model=model,
            raw={"provider": "gemini", "content": cand.content if cand else None},
        )
