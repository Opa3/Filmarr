"""The language model: which provider answers, its keys, and the limits on its use (FP-23).

Edited in the web UI (Einstellungen → KI). Without a provider nothing is ever sent to a model,
and every area that has an AI help stays as it is without it. The helps themselves have a
switch of their own in the sections of their areas (all off after the installation). See
``docs/ki.md``.
"""

from collections.abc import Mapping
from enum import StrEnum
from typing import Annotated, ClassVar

from pydantic import AfterValidator, Field, SecretStr

from filmarr.core.settings.base import BaseUrl, SettingsSection, TrimmedStr


class AiProvider(StrEnum):
    NONE = "none"
    OLLAMA = "ollama"
    """An own Ollama server."""
    OLLAMA_CLOUD = "ollama_cloud"
    """The Ollama subscription at ollama.com, with an API key."""
    ANTHROPIC = "anthropic"
    GEMINI = "gemini"
    """The Gemini API of Google AI Studio, with an API key (free tier possible)."""
    # OpenAI-compatible APIs (``integrations/ai/openai_compat.py``, ``PRESETS``).
    DEEPSEEK = "deepseek"
    MOONSHOT = "moonshot"
    """Kimi."""
    QWEN = "qwen"
    """Alibaba Cloud Model Studio, international."""
    ZAI = "zai"
    """GLM models of Z.ai."""
    OPENROUTER = "openrouter"
    GROQ = "groq"
    MISTRAL = "mistral"
    XAI = "xai"
    OPENAI = "openai"
    OPENAI_COMPATIBLE = "openai_compatible"
    """Any other OpenAI-compatible address (LiteLLM, vLLM, LM Studio, Together, ...)."""


OPENAI_COMPATIBLE_PROVIDERS = frozenset(
    {
        AiProvider.DEEPSEEK,
        AiProvider.MOONSHOT,
        AiProvider.QWEN,
        AiProvider.ZAI,
        AiProvider.OPENROUTER,
        AiProvider.GROQ,
        AiProvider.MISTRAL,
        AiProvider.XAI,
        AiProvider.OPENAI,
        AiProvider.OPENAI_COMPATIBLE,
    }
)
MAX_FALLBACKS = 3


def _fallbacks(value: tuple[AiProvider, ...]) -> tuple[AiProvider, ...]:
    """Each provider once, without ``none``, at most ``MAX_FALLBACKS``."""
    seen: list[AiProvider] = []
    for provider in value:
        if provider is not AiProvider.NONE and provider not in seen:
            seen.append(provider)
    if len(seen) > MAX_FALLBACKS:
        raise ValueError(f"at most {MAX_FALLBACKS} fallback providers")
    return tuple(seen)


class AiSettings(SettingsSection):
    section: ClassVar[str] = "ai"
    exposed: ClassVar[bool] = True
    secret_destinations: ClassVar[Mapping[str, tuple[str, ...]]] = {
        "ollama_api_key": ("ollama_url",),
        "openai_compatible_api_key": ("openai_compatible_url",),
    }

    provider: AiProvider = AiProvider.NONE
    ollama_url: BaseUrl = ""
    ollama_api_key: SecretStr | None = None
    ollama_model: TrimmedStr = ""
    ollama_cloud_api_key: SecretStr | None = None
    """API key from https://ollama.com/settings/keys."""
    ollama_cloud_model: TrimmedStr = ""
    """Model name as ollama.com lists it, e.g. ``gpt-oss:120b``."""
    anthropic_api_key: SecretStr | None = None
    """API key from https://platform.claude.com/settings/keys."""
    anthropic_model: TrimmedStr = ""
    """Empty: ``claude-opus-5-5``."""
    gemini_api_key: SecretStr | None = None
    """API key from https://aistudio.google.com/apikey."""
    gemini_model: TrimmedStr = ""
    """Empty: ``gemini-flash-latest`` (Google's alias for the newest Flash model)."""
    deepseek_api_key: SecretStr | None = None
    deepseek_model: TrimmedStr = ""
    """Empty: ``deepseek-chat``."""
    moonshot_api_key: SecretStr | None = None
    moonshot_model: TrimmedStr = ""
    qwen_api_key: SecretStr | None = None
    qwen_model: TrimmedStr = ""
    zai_api_key: SecretStr | None = None
    zai_model: TrimmedStr = ""
    openrouter_api_key: SecretStr | None = None
    openrouter_model: TrimmedStr = ""
    """As OpenRouter names it, e.g. ``deepseek/deepseek-chat``; ``:free`` models cost nothing."""
    groq_api_key: SecretStr | None = None
    groq_model: TrimmedStr = ""
    mistral_api_key: SecretStr | None = None
    mistral_model: TrimmedStr = ""
    xai_api_key: SecretStr | None = None
    xai_model: TrimmedStr = ""
    openai_api_key: SecretStr | None = None
    openai_model: TrimmedStr = ""
    openai_compatible_url: BaseUrl = ""
    """Base address up to ``/v1``; ``/chat/completions`` and ``/models`` follow it."""
    openai_compatible_api_key: SecretStr | None = None
    """Empty for a server without keys (LM Studio, own vLLM)."""
    openai_compatible_model: TrimmedStr = ""

    fallback_providers: Annotated[tuple[AiProvider, ...], AfterValidator(_fallbacks)] = ()
    """Asked in this order when ``provider`` fails (no credit, rate limit, server error, not
    reachable, key rejected). Each needs its own key above."""

    max_tokens_per_day: int | None = Field(default=500_000, ge=1_000, le=100_000_000)
    """Input and output tokens of all AI calls in 24 hours at most. ``None``: no limit."""
    max_cost_per_month_usd: float | None = Field(default=10.0, ge=0.0, le=10_000.0)
    """Estimated cost of all calls in the current month (UTC) at most, for providers with a
    known price (the Claude API). ``None``: no limit."""
    max_output_tokens: int = Field(default=16_000, ge=256, le=64_000)
    """Output tokens of one answer at most, thinking included."""
