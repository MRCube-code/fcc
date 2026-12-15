import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import openai
import pytest

from providers.base import ProviderConfig
from providers.exceptions import RateLimitError
from providers.gemini import GeminiProvider


class _Stream:
    def __init__(self, chunks):
        self._chunks = chunks

    async def __aiter__(self):
        for chunk in self._chunks:
            yield chunk


def _chunk(finish_reason=None, tool_calls=None, content=None):
    delta = SimpleNamespace(
        content=content, tool_calls=tool_calls, reasoning_content=None
    )
    choice = SimpleNamespace(delta=delta, finish_reason=finish_reason)
    return SimpleNamespace(choices=[choice], usage=None)


def _request(model="gemini-test"):
    request = MagicMock()
    request.model = model
    request.messages = [SimpleNamespace(role="user", content="hi")]
    request.system = request.temperature = request.top_p = None
    request.stop_sequences = request.tools = request.tool_choice = None
    request.max_tokens = 100
    return request


def _provider():
    return GeminiProvider(ProviderConfig(api_key="k", base_url="https://x.test/v1"))


async def _run(provider, create, **kwargs):
    with patch.object(provider._client.chat.completions, "create", create):
        return "".join(
            [e async for e in provider.stream_response(_request(), **kwargs)]
        )


@pytest.mark.asyncio
async def test_thought_signature_is_sent_back_with_its_tool_call():
    provider = _provider()
    extra = {"google": {"thought_signature": "sig"}}
    call = SimpleNamespace(
        index=None,  # Gemini may omit it
        id="call_1",
        function=SimpleNamespace(name="Read", arguments="{}"),
        extra_content=extra,
    )
    create = AsyncMock(return_value=_Stream([_chunk("tool_calls", [call])]))
    assert "call_1" in await _run(provider, create)

    history = {"messages": [{"tool_calls": [{"id": "call_1"}, {"id": "other"}]}]}
    calls = provider._prepare_body(history)["messages"][0]["tool_calls"]
    assert calls[0]["extra_content"] == extra
    assert "extra_content" not in calls[1]


def test_unknown_signature_uses_documented_skip_value():
    body = {"messages": [{"tool_calls": [{"id": "from-another-model"}]}]}
    call = _provider()._prepare_body(body)["messages"][0]["tool_calls"][0]
    assert call["extra_content"]["google"]["thought_signature"] == (
        "skip_thought_signature_validator"
    )


@pytest.mark.asyncio
async def test_429_with_fallback_is_not_retried_and_cools_the_model_down():
    provider = _provider()
    response = httpx.Response(
        429,
        headers={"retry-after": "30"},
        request=httpx.Request("POST", "https://x.test"),
    )
    create = AsyncMock(
        side_effect=openai.RateLimitError("slow down", response=response, body=None)
    )
    for _ in range(2):  # the second attempt must not reach the provider
        with pytest.raises(RateLimitError):
            await _run(provider, create, raise_before_output=True)
    assert create.await_count == 1
    assert not provider._rate_limiter.is_blocked()  # other models keep working


@pytest.mark.asyncio
async def test_stream_cut_off_before_any_output_is_an_error():
    output = await _run(_provider(), AsyncMock(return_value=_Stream([])))
    assert "event: error" in output
    assert "message_stop" not in output


@pytest.mark.asyncio
async def test_long_cooldown_sends_nothing_even_without_a_fallback():
    provider = _provider()
    provider._cooldowns["gemini-test"] = time.monotonic() + 3600
    create = AsyncMock()
    output = await _run(provider, create)
    assert "rate_limit_error" in output
    create.assert_not_awaited()
    assert provider._cooldowns["gemini-test"] - time.monotonic() > 3000


@pytest.mark.asyncio
async def test_arguments_split_without_index_stay_in_one_call():
    def delta(call_id, name, arguments):
        function = SimpleNamespace(name=name, arguments=arguments)
        return SimpleNamespace(index=None, id=call_id, function=function)

    chunks = [
        _chunk(tool_calls=[delta("call_1", "Read", '{"file_')]),
        _chunk("tool_calls", [delta(None, None, 'path": "a"}')]),
    ]
    output = await _run(_provider(), AsyncMock(return_value=_Stream(chunks)))
    assert output.count('"type": "tool_use"') == 1
