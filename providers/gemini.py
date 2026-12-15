"""Gemini through its OpenAI-compatible API."""

from typing import Any

from providers.base import ProviderConfig
from providers.lmstudio import LMStudioProvider

# Documented value for tool calls whose signature we no longer have (another model
# made them, or the proxy restarted):
# https://ai.google.dev/gemini-api/docs/generate-content/thought-signatures
_SKIP_SIGNATURE = {"google": {"thought_signature": "skip_thought_signature_validator"}}
_MAX_REMEMBERED = 2000


class GeminiProvider(LMStudioProvider):
    """Gemini 3+ rejects (400) a tool-result turn without the call's thought signature.

    Claude Code's tool_use blocks cannot carry it, so keep it here by tool ID.
    """

    def __init__(self, config: ProviderConfig):
        super().__init__(config, "GEMINI")
        self._tool_extras: dict[str, dict] = {}

    def _remember_tool_extra(self, tool_id: str, tool_call: Any) -> None:
        extra = getattr(tool_call, "extra_content", None)
        if isinstance(extra, dict):
            self._tool_extras[tool_id] = extra
            while len(self._tool_extras) > _MAX_REMEMBERED:
                del self._tool_extras[next(iter(self._tool_extras))]

    def _prepare_body(self, body: dict) -> dict:
        for message in body.get("messages", []):
            # Only the first call of a parallel group carries a signature.
            for i, call in enumerate(message.get("tool_calls") or []):
                extra = self._tool_extras.get(call["id"])
                if extra is None and i == 0:
                    extra = _SKIP_SIGNATURE
                if extra:
                    call["extra_content"] = extra
        return body
