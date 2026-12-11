"""Model catalog: every model the agent can use, its provider, tier and price.

Tiers:
  fast  - routing, small talk, simple lookups (cheapest)
  main  - data / document / action questions (Claude Opus 5.5 first)
  power - long or tricky analysis (Claude Opus 5.5 at high effort)

Claude prices are Anthropic first-party list prices (USD per 1M tokens).
OpenAI / Gemini IDs and prices come from .env because they change often.
"""

import os

from .config import has_key


def _env_price(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


def _models() -> list[dict]:
    return [
        {
            "id": "claude-opus-5-5", "provider": "anthropic", "label": "Claude Opus 5.5", "tier": "main",
            "input_usd": 4.0, "output_usd": 20.0, "cache_read_usd": 0.20,
            "about": "Main model: data, documents, actions aur mushkil analysis",
        },
        {
            "id": "claude-sonnet-5-5", "provider": "anthropic", "label": "Claude Sonnet 5.5", "tier": "main",
            "input_usd": 2.0, "output_usd": 10.0, "cache_read_usd": 0.10,
            "about": "Opus ka sasta backup, roz ke sawaalon ke liye",
        },
        {
            "id": "claude-haiku-5-5", "provider": "anthropic", "label": "Claude Haiku 5.5", "tier": "fast",
            "input_usd": 0.10, "output_usd": 0.50, "cache_read_usd": 0.01,
            "about": "Routing, chhote sawaal, sasta aur tez",
        },
        {
            "id": os.getenv("OPENAI_MAIN_MODEL", "gpt-5"), "provider": "openai", "label": "OpenAI GPT", "tier": "main",
            "input_usd": _env_price("OPENAI_MAIN_PRICE_IN", 1.25), "output_usd": _env_price("OPENAI_MAIN_PRICE_OUT", 10),
            "cache_read_usd": None, "about": "Doosri company ka model, jawab compare karne ke liye",
        },
        {
            "id": os.getenv("GROK_MODEL", "grok-4.7"), "provider": "xai", "label": "xAI Grok", "tier": "main",
            "input_usd": _env_price("GROK_PRICE_IN", 2.0), "output_usd": _env_price("GROK_PRICE_OUT", 6.0),
            "cache_read_usd": _env_price("GROK_PRICE_CACHED", 0.50),
            "about": "xAI ka flagship model, jawab compare karne ke liye",
        },
        {
            "id": os.getenv("GEMINI_MAIN_MODEL", "gemini-2.5-pro"), "provider": "gemini", "label": "Gemini Pro", "tier": "main",
            "input_usd": _env_price("GEMINI_MAIN_PRICE_IN", 1.25), "output_usd": _env_price("GEMINI_MAIN_PRICE_OUT", 10),
            "cache_read_usd": None, "about": "Google ka model; BigQuery/Vertex raaste ke saath fit",
        },
        {
            "id": os.getenv("GEMINI_FAST_MODEL", "gemini-2.5-flash"), "provider": "gemini", "label": "Gemini Flash", "tier": "fast",
            "input_usd": _env_price("GEMINI_FAST_PRICE_IN", 0.30), "output_usd": _env_price("GEMINI_FAST_PRICE_OUT", 2.50),
            "cache_read_usd": None, "about": "Google ka sasta, tez model",
        },
        {
            "id": "demo", "provider": "demo", "label": "Demo (bina API key)", "tier": "any",
            "input_usd": 0.0, "output_usd": 0.0, "cache_read_usd": 0.0,
            "about": "Sample data pe scripted jawab. UI aur flow test karne ke liye",
        },
    ]


# Which model to try first for each tier. The first one that is enabled and has a key wins.
# Claude Opus 5.5 is the main model; Sonnet, Grok, OpenAI, Gemini are backups.
TIER_ORDER = {
    "fast": ["claude-haiku-5-5", "gemini-fast", "claude-sonnet-5-5"],
    "main": ["claude-opus-5-5", "claude-sonnet-5-5", "grok-main", "openai-main", "gemini-main"],
    "power": ["claude-opus-5-5", "grok-main", "claude-sonnet-5-5", "openai-main", "gemini-main"],
}

# Which tier each kind of question uses by default (editable from the Models page).
DEFAULT_ROUTING = {"chat": "fast", "data": "main", "docs": "main", "action": "main", "complex": "power"}


def all_models() -> list[dict]:
    out = []
    for m in _models():
        out.append({**m, "has_key": has_key(m["provider"])})
    return out


def find(model_id: str) -> dict | None:
    return next((m for m in all_models() if m["id"] == model_id), None)


def _alias(name: str) -> str:
    return {
        "openai-main": os.getenv("OPENAI_MAIN_MODEL", "gpt-5"),
        "grok-main": os.getenv("GROK_MODEL", "grok-4.7"),
        "gemini-main": os.getenv("GEMINI_MAIN_MODEL", "gemini-2.5-pro"),
        "gemini-fast": os.getenv("GEMINI_FAST_MODEL", "gemini-2.5-flash"),
    }.get(name, name)


def tier_candidates(tier: str) -> list[str]:
    return [_alias(n) for n in TIER_ORDER.get(tier, TIER_ORDER["main"])]


def cost_inr(model: dict, input_tokens: int, output_tokens: int, cache_read: int = 0, cache_write: int = 0) -> float:
    from .config import USD_INR

    cr = model.get("cache_read_usd")
    cr = model["input_usd"] if cr is None else cr
    usd = (
        input_tokens * model["input_usd"]
        + output_tokens * model["output_usd"]
        + cache_read * cr
        + cache_write * model["input_usd"] * 1.25
    ) / 1_000_000
    return round(usd * USD_INR, 4)
