"""Which provider/model strings may be used while FREE_MODELS_ONLY is on."""

import re
from collections.abc import Collection

# Local servers, and APIs whose free tier needs no payment card.
_FREE_TIER_PROVIDERS = ("lmstudio", "ollama", "groq", "nvidia_nim", "cloudflare")
# Gemini models without a free tier (https://ai.google.dev/gemini-api/docs/pricing).
# Cerebras only offers trial credits that need a payment method (no permanent free
# tier, inference-docs.cerebras.ai/support/rate-limits); Mistral's free mode returns
# 402 for API calls (docs.mistral.ai/admin/billing-usage/usage-limits).
_PAID_PROVIDERS = ("deepseek", "together", "cerebras", "mistral")
_GEMINI_PAID_MARKERS = ("-pro", "carbon", "neon", "argon")


# Speech, safety-filter and embedding models cannot run Claude Code.
_NON_CHAT_MARKERS = ("whisper", "orpheus", "guard", "embed", "tts", "transcribe")


# Whole words in the id: real-time voice and question-answering-only endpoints.
_NON_CHAT_WORDS = frozenset({"aqa", "live"})


def is_chat_model(model_id: str) -> bool:
    """False for catalogue entries that can never answer a coding prompt."""
    lowered = model_id.lower()
    if any(marker in lowered for marker in _NON_CHAT_MARKERS):
        return False
    return not _NON_CHAT_WORDS.intersection(re.split(r"[^a-z0-9]+", lowered))


def is_free_model(provider_model: str, configured: Collection[str] = ()) -> bool:
    """Whether `provider/model` is allowed in free-only mode.

    DeepSeek, Together, Cerebras and Mistral are always refused. OpenRouter needs the explicit `:free` suffix and Gemini excludes known paid
    models, even when configured. Providers whose price cannot be told from the ID
    (custom, ...) are allowed only if the user put that exact
    model in MODEL/MODEL_*, never because it was picked from a catalogue.

    This checks IDs, not billing: a key with billing enabled can still be charged.
    """
    provider, _, model = provider_model.partition("/")
    if provider == "open_router":
        return model.endswith(":free") and not model.startswith("~")
    if provider == "gemini":
        return not any(marker in model.lower() for marker in _GEMINI_PAID_MARKERS)
    if provider in _PAID_PROVIDERS:
        return False
    return provider in _FREE_TIER_PROVIDERS or provider_model in configured
