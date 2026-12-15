"""Several comma-separated API keys for one provider rotate on a rate limit."""

import time
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import openai
import pytest

from config.nim import NimSettings
from providers.base import ProviderConfig
from providers.common.keys import split_keys
from providers.nvidia_nim import NvidiaNimProvider


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("a", ["a"]),
        ("a,b", ["a", "b"]),
        (" a , b\nc ", ["a", "b", "c"]),
        ("a,,a,b", ["a", "b"]),
        ("", []),
    ],
)
def test_split_keys(value, expected):
    assert split_keys(value) == expected


def _provider(keys="k1,k2"):
    config = ProviderConfig(
        api_key=keys, base_url="https://t/v1", rate_limit=10, rate_window=60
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


def _stream():
    delta = MagicMock()
    delta.content, delta.tool_calls, delta.reasoning_content = "hi", None, None
    choice = MagicMock()
    choice.delta, choice.finish_reason = delta, "stop"
    chunk = MagicMock()
    chunk.choices, chunk.usage = [choice], None

    async def gen():
        yield chunk

    return gen()


def _rate_limit(retry_after="30"):
    response = httpx.Response(
        429,
        request=httpx.Request("POST", "http://x"),
        headers={"retry-after": retry_after},
    )
    return openai.RateLimitError("limited", response=response, body=None)


def _auth_error():
    response = httpx.Response(401, request=httpx.Request("POST", "http://x"))
    return openai.AuthenticationError("bad key", response=response, body=None)


async def _run(provider):
    return "".join([e async for e in provider.stream_response(_request())])


def test_one_key_keeps_a_single_client():
    provider = _provider("only")
    assert provider._extra_clients == []
    assert len(provider._clients()) == 1


def test_each_key_gets_its_own_client():
    provider = _provider("a,b,c")
    assert len(provider._clients()) == 3
    assert provider._client is provider._clients()[0]


@pytest.mark.asyncio
async def test_rate_limited_key_switches_to_the_next_key():
    provider = _provider()
    first, second = provider._clients()
    with (
        patch.object(
            first.chat.completions,
            "create",
            new_callable=AsyncMock,
            side_effect=_rate_limit(),
        ) as first_create,
        patch.object(
            second.chat.completions,
            "create",
            new_callable=AsyncMock,
            return_value=_stream(),
        ) as second_create,
    ):
        text = await _run(provider)
    assert "hi" in text and "event: error" not in text
    assert first_create.await_count == 1
    assert second_create.await_count == 1
    assert provider._cooldowns.keys() == {"m"}  # only key 1 cools down


@pytest.mark.asyncio
async def test_cooling_key_is_not_tried_again():
    provider = _provider()
    first, second = provider._clients()
    provider._cooldowns["m"] = time.monotonic() + 60  # key 1 is cooling
    with (
        patch.object(
            first.chat.completions, "create", new_callable=AsyncMock
        ) as first_create,
        patch.object(
            second.chat.completions,
            "create",
            new_callable=AsyncMock,
            return_value=_stream(),
        ),
    ):
        text = await _run(provider)
    assert "hi" in text
    assert first_create.await_count == 0


@pytest.mark.asyncio
async def test_all_keys_limited_reports_a_rate_limit():
    provider = _provider()
    first, second = provider._clients()
    with (
        patch.object(
            first.chat.completions,
            "create",
            new_callable=AsyncMock,
            side_effect=_rate_limit(),
        ),
        patch.object(
            second.chat.completions,
            "create",
            new_callable=AsyncMock,
            side_effect=_rate_limit(),
        ),
    ):
        text = await _run(provider)
    assert "event: error" in text
    assert set(provider._cooldowns) == {"m", "m#1"}


@pytest.mark.asyncio
async def test_rejected_key_is_skipped_for_every_model():
    provider = _provider()
    first, second = provider._clients()
    with (
        patch.object(
            first.chat.completions,
            "create",
            new_callable=AsyncMock,
            side_effect=_auth_error(),
        ),
        patch.object(
            second.chat.completions,
            "create",
            new_callable=AsyncMock,
            return_value=_stream(),
        ),
    ):
        text = await _run(provider)
    assert "hi" in text
    assert not provider._key_ready("another-model", 0)
    assert provider._key_ready("another-model", 1)


@pytest.mark.asyncio
async def test_request_too_large_skips_the_model_on_every_key():
    provider = _provider()
    provider._skip_too_large("m")
    assert not provider._key_ready("m", 0)
    assert not provider._key_ready("m", 1)


@pytest.mark.asyncio
async def test_cleanup_closes_every_client():
    provider = _provider("a,b")
    await provider.cleanup()
    assert all(client.is_closed() for client in provider._clients())
