"""Model catalog: every model the agent can use, its provider, tier and price.

Tiers:
  fast  - routing, small talk, simple lookups (cheapest)
  main  - data / document / action questions (Claude Opus 5.6 first)
  power - long or tricky analysis (Claude Opus 5.6 at high effort)

Claude prices are Anthropic first-party list prices (USD per 1M tokens).
OpenAI / Gemini IDs and prices come from .env because they change often.

Free models (Groq, Zhipu GLM, OpenRouter ":free") cost nothing but have daily
limits and may keep prompts for training: use them with sample data only.
Their IDs change often too, so every one can be overridden in .env. When one
fails or hits its limit, the agent moves on to the next model in the tier.
"""

import os

from .config import has_key


def _env_price(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


# OpenRouter free models (with tool use), comma separated in .env. The free list changes often:
# checked 2026-12-14 at openrouter.ai/api/v1/models (DeepSeek, Qwen, Kimi and GLM are no longer free there).
# "openrouter/free" lets OpenRouter pick any free model that is up right now.
DEFAULT_OPENROUTER_FREE = (
    "openrouter/free,nvidia/nemotron-3-ultra-550b-a55b:free,google/gemma-4-31b-it:free"
)
_OR_NAMES = {"deepseek": "DeepSeek", "qwen": "Qwen", "moonshotai": "Kimi", "z-ai": "GLM", "thudm": "GLM",
             "minimax": "MiniMax", "tencent": "Hunyuan", "baidu": "ERNIE", "meta-llama": "Llama", "google": "Gemma",
             "nvidia": "Nemotron", "openrouter": "Any free model"}


def openrouter_free() -> list[str]:
    return [m.strip() for m in os.getenv("OPENROUTER_FREE_MODELS", DEFAULT_OPENROUTER_FREE).split(",") if m.strip()]


def _free(model_id: str, provider: str, label: str, tier: str, about: str) -> dict:
    return {"id": model_id, "provider": provider, "label": label, "tier": tier, "free": True,
            "input_usd": 0.0, "output_usd": 0.0, "cache_read_usd": 0.0, "about": about}


def _free_models() -> list[dict]:
    out = [
        _free(os.getenv("GROQ_MAIN_MODEL", "openai/gpt-oss-120b"), "groq", "GPT-OSS 120B (Groq)", "main",
              "Free, very fast open model on Groq; good with data tools"),
        _free(os.getenv("GROQ_FAST_MODEL", "openai/gpt-oss-20b"), "groq", "GPT-OSS 20B (Groq)", "fast",
              "Free, small and quick; routing and short questions"),
        _free(os.getenv("GROQ_QWEN_MODEL", "qwen/qwen3-32b"), "groq", "Qwen (Groq)", "main",
              "Free Chinese model (Alibaba) on Groq"),
        _free(os.getenv("ZAI_MODEL", "glm-4.7-flash"), "zai", "GLM Flash (Zhipu)", "main",
              "Free Chinese model straight from Zhipu; one question at a time"),
    ]
    for mid in openrouter_free():
        maker = _OR_NAMES.get(mid.split("/")[0], mid.split("/")[0].title())
        out.append(_free(mid, "openrouter", f"{maker} (OpenRouter)", "main",
                         f"Free {maker} model through OpenRouter; 50 questions a day per account"))
    return out


def _models() -> list[dict]:
    return [
        {
            "id": "claude-opus-5-6", "provider": "anthropic", "label": "Claude Opus 5.6", "tier": "main",
            "input_usd": 4.0, "output_usd": 20.0, "cache_read_usd": 0.20,
            "about": "Main model: data, documents, actions and hard analysis",
        },
        {
            "id": "claude-sonnet-5-6", "provider": "anthropic", "label": "Claude Sonnet 5.6", "tier": "main",
            "input_usd": 2.0, "output_usd": 10.0, "cache_read_usd": 0.10,
            "about": "Cheaper backup to Opus for everyday questions",
        },
        {
            "id": "claude-opus-5-5", "provider": "anthropic", "label": "Claude Opus 5.5", "tier": "main",
            "input_usd": 4.0, "output_usd": 20.0, "cache_read_usd": 0.20,
            "about": "Previous Opus; takes over when Opus 5.6 does not answer",
        },
        {
            "id": "claude-sonnet-5-5", "provider": "anthropic", "label": "Claude Sonnet 5.5", "tier": "main",
            "input_usd": 2.0, "output_usd": 10.0, "cache_read_usd": 0.10,
            "about": "Previous Sonnet; runs screen control",
        },
        {
            "id": "claude-haiku-5-5", "provider": "anthropic", "label": "Claude Haiku 5.5", "tier": "fast",
            "input_usd": 0.10, "output_usd": 0.50, "cache_read_usd": 0.01,
            "about": "Routing and short questions; cheap and fast",
        },
        {
            "id": os.getenv("OPENAI_MAIN_MODEL", "gpt-5"), "provider": "openai", "label": "OpenAI GPT", "tier": "main",
            "input_usd": _env_price("OPENAI_MAIN_PRICE_IN", 1.25), "output_usd": _env_price("OPENAI_MAIN_PRICE_OUT", 10),
            "cache_read_usd": None, "about": "Another company's model, to compare answers",
        },
        {
            "id": os.getenv("GROK_MODEL", "grok-4.7"), "provider": "xai", "label": "xAI Grok", "tier": "main",
            "input_usd": _env_price("GROK_PRICE_IN", 2.0), "output_usd": _env_price("GROK_PRICE_OUT", 6.0),
            "cache_read_usd": _env_price("GROK_PRICE_CACHED", 0.50),
            "about": "xAI's flagship model, to compare answers",
        },
        {
            "id": os.getenv("GEMINI_MAIN_MODEL", "gemini-4-hydrogen"), "provider": "gemini", "label": "Gemini", "tier": "main",
            "input_usd": _env_price("GEMINI_MAIN_PRICE_IN", 1.50), "output_usd": _env_price("GEMINI_MAIN_PRICE_OUT", 7.50),
            "cache_read_usd": None, "about": "Google's model (free key from AI Studio works; free tier may train on prompts)",
        },
        {
            "id": os.getenv("GEMINI_FAST_MODEL", "gemini-3.8-flash"), "provider": "gemini", "label": "Gemini Flash", "tier": "fast",
            "input_usd": _env_price("GEMINI_FAST_PRICE_IN", 1.50), "output_usd": _env_price("GEMINI_FAST_PRICE_OUT", 7.50),
            "cache_read_usd": None, "about": "Google's cheap, fast model",
        },
        *_free_models(),
        {
            "id": "demo", "provider": "demo", "label": "Demo (no API key)", "tier": "any",
            "input_usd": 0.0, "output_usd": 0.0, "cache_read_usd": 0.0,
            "about": "Scripted answers on sample data, for testing the app",
        },
    ]


# Which model to try first for each tier. The first one that is enabled and has a key wins;
# if it fails or hits its limit, the next one takes over.
# Claude Opus 5.6 is the main model; Sonnet, the 5.5 models, Grok, OpenAI, Gemini are paid backups, then the free models.
TIER_ORDER = {
    "fast": ["claude-haiku-5-5", "gemini-fast", "groq-fast", "groq-main", "zai", "claude-sonnet-5-6"],
    "main": ["claude-opus-5-6", "claude-sonnet-5-6", "claude-opus-5-5", "claude-sonnet-5-5", "grok-main",
             "openai-main", "gemini-main", "groq-main", "zai", "groq-qwen", "openrouter-free", "gemini-fast"],
    "power": ["claude-opus-5-6", "claude-opus-5-5", "grok-main", "claude-sonnet-5-6", "claude-sonnet-5-5",
              "openai-main", "gemini-main", "groq-main", "zai", "groq-qwen", "openrouter-free"],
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


def _alias(name: str) -> list[str]:
    if name == "openrouter-free":
        return openrouter_free()
    return [{
        "openai-main": os.getenv("OPENAI_MAIN_MODEL", "gpt-5"),
        "grok-main": os.getenv("GROK_MODEL", "grok-4.7"),
        "gemini-main": os.getenv("GEMINI_MAIN_MODEL", "gemini-4-hydrogen"),
        "gemini-fast": os.getenv("GEMINI_FAST_MODEL", "gemini-3.8-flash"),
        "groq-main": os.getenv("GROQ_MAIN_MODEL", "openai/gpt-oss-120b"),
        "groq-fast": os.getenv("GROQ_FAST_MODEL", "openai/gpt-oss-20b"),
        "groq-qwen": os.getenv("GROQ_QWEN_MODEL", "qwen/qwen3-32b"),
        "zai": os.getenv("ZAI_MODEL", "glm-4.7-flash"),
    }.get(name, name)]


def tier_candidates(tier: str) -> list[str]:
    out: list[str] = []
    for n in TIER_ORDER.get(tier, TIER_ORDER["main"]):
        out += [m for m in _alias(n) if m not in out]
    return out


def cost_inr(model: dict, input_tokens: int, output_tokens: int, cache_read: int = 0, cache_write: int = 0,
             web_searches: int = 0, cache_write_1h: int = 0) -> float:
    """cache_write: everything written to the cache; cache_write_1h: the part of it that is kept for an hour."""
    from .config import USD_INR, WEB_SEARCH_USD

    cr = model.get("cache_read_usd")
    cr = model["input_usd"] if cr is None else cr
    usd = (
        input_tokens * model["input_usd"]
        + output_tokens * model["output_usd"]
        + cache_read * cr
        + (cache_write - cache_write_1h) * model["input_usd"] * 1.25
        + cache_write_1h * model["input_usd"] * 2
    ) / 1_000_000 + web_searches * WEB_SEARCH_USD
    return round(usd * USD_INR, 4)
