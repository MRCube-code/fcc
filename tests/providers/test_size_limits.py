"""A 413 that names its limit makes the model skip only requests above that limit."""

from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import openai
import pytest

from config.nim import NimSettings
from providers.base import ProviderConfig
from providers.exceptions import RateLimitError
from providers.nvidia_nim import NvidiaNimProvider

GROQ_413 = (
    "Error code: 413 - {'error': {'message': 'Request too large for model "
    "`openai/gpt-oss-120b` on tokens per minute (TPM): Limit 8000, Requested "
    "26156, please reduce your message size', 'code': 'rate_limit_exceeded'}}"
)


def _provider():
    config = ProviderConfig(
        api_key="k", base_url="https://t/v1", rate_limit=10, rate_window=60
    )
    return NvidiaNimProvider(config, nim_settings=NimSettings())


def _request():
    req = MagicMock()
    req.model, req.stream, req.messages = "m", True, []
    req.system = req.tools = req.tool_choice = req.metadata = None
    req.max_tokens = 100
    req.temperature = req.top_p = req.top_k = req.stop_sequences = None
    req.extra_body = req.thinking = None
    return req


def _error_413(message: str) -> openai.APIStatusError:
    response = httpx.Response(413, request=httpx.Request("POST", "http://x"))
    return openai.APIStatusError(message, response=response, body=None)


def test_a_413_with_a_limit_is_remembered_without_a_cooldown():
    provider = _provider()
    provider._skip_too_large("m", _error_413(GROQ_413))
    assert provider._size_limits == {"m": 8000}
    assert provider._cooldowns == {}


@pytest.mark.parametrize("message", ["too big", "Limit 0, Requested 5"])
def test_a_413_without_a_usable_limit_skips_the_model_for_a_while(message):
    provider = _provider()
    provider._skip_too_large("m", _error_413(message))
    assert provider._size_limits == {}
    assert provider._cooldowns["m"] > 0


def test_a_413_without_an_error_keeps_the_old_behaviour():
    provider = _provider()
    provider._skip_too_large("m")
    assert provider._cooldowns["m"] > 0


@pytest.mark.asyncio
async def test_a_request_above_the_limit_is_skipped_before_calling_the_provider():
    provider = _provider()
    provider._size_limits["m"] = 10
    with (
        patch.object(
            provider._client.chat.completions, "create", new_callable=AsyncMock
        ) as create,
        pytest.raises(RateLimitError, match="takes about 10 tokens"),
    ):
        [
            e
            async for e in provider.stream_response(
                _request(), raise_before_output=True
            )
        ]
    create.assert_not_awaited()


@pytest.mark.asyncio
async def test_the_last_model_is_still_tried_so_the_client_gets_a_real_error():
    provider = _provider()
    provider._size_limits["m"] = 10
    with patch.object(
        provider._client.chat.completions,
        "create",
        new_callable=AsyncMock,
        side_effect=_error_413(GROQ_413),
    ) as create:
        text = "".join([e async for e in provider.stream_response(_request())])
    create.assert_awaited_once()
    assert "event: error" in text
