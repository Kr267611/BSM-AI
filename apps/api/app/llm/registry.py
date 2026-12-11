"""Creates one provider client per provider, lazily (so a missing SDK key never breaks startup)."""

from .base import Provider

_cache: dict[str, Provider] = {}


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
        elif name == "gemini":
            from .gemini_provider import GeminiProvider
            _cache[name] = GeminiProvider()
        else:
            from .demo_provider import DemoProvider
            _cache[name] = DemoProvider()
    return _cache[name]
