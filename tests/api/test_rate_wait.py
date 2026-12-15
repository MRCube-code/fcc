from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from api.routes import stream_with_fallback, wait_if_all_cooling


class _Provider:
    def __init__(self, left: float) -> None:
        self.left = left

    def cooldown_left(self, model: str) -> float:
        return self.left


def _providers(**lefts: float):
    by_type = {name: _Provider(left) for name, left in lefts.items()}
    return lambda provider_type: by_type[provider_type]


@pytest.mark.asyncio
async def test_waits_for_the_soonest_model_when_every_model_is_cooling():
    sleep = AsyncMock()
    with (
        patch("api.routes.peek_provider", _providers(groq=20, gemini=6)),
        patch("api.routes.asyncio.sleep", sleep),
    ):
        await wait_if_all_cooling(["groq/a", "gemini/models/b"], max_wait=45)
    sleep.assert_awaited_once_with(6.5)


@pytest.mark.asyncio
async def test_no_wait_when_one_model_is_ready():
    sleep = AsyncMock()
    with (
        patch("api.routes.peek_provider", _providers(groq=20, gemini=0)),
        patch("api.routes.asyncio.sleep", sleep),
    ):
        await wait_if_all_cooling(["groq/a", "gemini/models/b"], max_wait=45)
    sleep.assert_not_awaited()


@pytest.mark.asyncio
async def test_long_cooldowns_still_fail_fast():
    sleep = AsyncMock()
    with (
        patch("api.routes.peek_provider", _providers(groq=300, gemini=90)),
        patch("api.routes.asyncio.sleep", sleep),
    ):
        await wait_if_all_cooling(["groq/a", "gemini/models/b"], max_wait=45)
    sleep.assert_not_awaited()


@pytest.mark.asyncio
async def test_zero_turns_the_wait_off():
    sleep = AsyncMock()
    with (
        patch("api.routes.peek_provider", _providers(groq=5)),
        patch("api.routes.asyncio.sleep", sleep),
    ):
        await wait_if_all_cooling(["groq/a"], max_wait=0)
    sleep.assert_not_awaited()


@pytest.mark.asyncio
async def test_providers_without_cooldowns_and_not_yet_created_ones_never_wait():
    sleep = AsyncMock()
    with (
        patch("api.routes.peek_provider", return_value=MagicMock()),
        patch("api.routes.asyncio.sleep", sleep),
    ):
        await wait_if_all_cooling(["groq/a"], max_wait=45)
    with (
        patch("api.routes.peek_provider", return_value=None),
        patch("api.routes.asyncio.sleep", sleep),
    ):
        await wait_if_all_cooling(["groq/a"], max_wait=45)
    sleep.assert_not_awaited()


@pytest.mark.asyncio
async def test_stream_with_fallback_waits_before_the_first_request():
    order: list[str] = []

    async def fake_wait(models, max_wait):
        order.append(f"wait {max_wait}")

    async def first():
        order.append("stream")
        yield "event: message_start\ndata: {}\n\n"

    with patch("api.routes.wait_if_all_cooling", fake_wait):
        events = [
            e
            async for e in stream_with_fallback(
                MagicMock(), ["groq/a"], first(), 1, "req", max_wait=30
            )
        ]
    assert order == ["wait 30", "stream"]
    assert events == ["event: message_start\ndata: {}\n\n"]


@pytest.mark.asyncio
async def test_waiting_never_creates_a_provider():
    sleep = AsyncMock()
    with (
        patch("api.routes.peek_provider", _providers(groq=5)),
        patch("api.routes.get_provider_for_type") as get,
        patch("api.routes.asyncio.sleep", sleep),
    ):
        await wait_if_all_cooling(["groq/a"], max_wait=45)
    get.assert_not_called()
