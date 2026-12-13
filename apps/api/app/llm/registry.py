"""Creates one provider client per provider, lazily (so a missing SDK key never breaks startup)."""

from .base import Provider

_cache: dict[str, Provider] = {}

# Free-tier providers that speak the OpenAI Chat Completions API: name -> (label, key env, base URL).
OPENAI_COMPATIBLE = {
    "groq": ("Groq", "GROQ_API_KEY", "https://api.groq.com/openai/v1"),
    "openrouter": ("OpenRouter", "OPENROUTER_API_KEY", "https://openrouter.ai/api/v1"),
    "zai": ("Zhipu GLM", "ZAI_API_KEY", "https://api.z.ai/api/paas/v4"),
}


def get_provider(name: str) -> Provider:
    if name not in _cache:
        if name == "anthropic":
            from .anthropic_provider import AnthropicProvider
            _cache[name] = AnthropicProvider()
        elif name == "openai":
            from .openai_provider import OpenAIProvider
            _cache[name] = OpenAIProvider()
        elif name == "xai":
            from .openai_provider import OpenAIProvider
            _cache[name] = OpenAIProvider(name="xai", label="xAI Grok", key_env="XAI_API_KEY", base_url="https://api.x.ai/v1")
        elif name in OPENAI_COMPATIBLE:
            from .openai_provider import OpenAIProvider
            label, key_env, url = OPENAI_COMPATIBLE[name]
            _cache[name] = OpenAIProvider(name=name, label=label, key_env=key_env, base_url=url)
        elif name == "gemini":
            from .gemini_provider import GeminiProvider
            _cache[name] = GeminiProvider()
        else:
            from .demo_provider import DemoProvider
            _cache[name] = DemoProvider()
    return _cache[name]
