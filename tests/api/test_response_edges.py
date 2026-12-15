import json
from unittest.mock import MagicMock, patch

import pytest

from api.detection import is_suggestion_mode_request
from api.models.anthropic import Message, MessagesRequest
from api.optimization_handlers import try_title_skip
from api.routes import collect_message, message_events, stream_with_fallback
from config.settings import Settings


def _event(name: str, **data) -> str:
    return f"event: {name}\ndata: {json.dumps({'type': name, **data})}\n\n"


async def _events(*items: str):
    for item in items:
        yield item


async def _tool_turn(arguments: str) -> dict:
    return await collect_message(
        _events(
            _event("message_start", message={"id": "m", "content": []}),
            _event(
                "content_block_start",
                index=0,
                content_block={
                    "type": "tool_use",
                    "id": "t",
                    "name": "Read",
                    "input": {},
                },
            ),
            _event(
                "content_block_delta",
                index=0,
                delta={"type": "input_json_delta", "partial_json": arguments},
            ),
            _event("content_block_stop", index=0),
        )
    )


@pytest.mark.asyncio
async def test_cut_off_tool_arguments_do_not_fail_the_request():
    message = await _tool_turn('{"file_path": "x')
    assert message["content"][0]["input"] == {"_invalid_arguments": '{"file_path": "x'}


@pytest.mark.asyncio
async def test_non_object_tool_arguments_are_flagged():
    message = await _tool_turn("[1]")
    assert message["content"][0]["input"] == {"_invalid_arguments": "[1]"}


@pytest.mark.asyncio
async def test_fallback_sends_message_start_if_first_model_never_did():
    async def broken():
        raise RuntimeError("could not build the request")
        yield ""

    provider = MagicMock()
    provider.stream_response = lambda request, **kwargs: _events(
        "event: message_start\ndata: {}\n\n", "event: message_stop\ndata: {}\n\n"
    )
    with patch("api.routes.get_provider_for_type", return_value=provider):
        events = [
            event
            async for event in stream_with_fallback(
                MagicMock(), ["groq/a", "open_router/b:free"], broken(), 1, "req"
            )
        ]
    assert [e.split("\n")[0] for e in events] == [
        "event: message_start",
        "event: message_stop",
    ]


def _title_request(**extra) -> MessagesRequest:
    return MessagesRequest(
        model="m",
        max_tokens=100,
        system="You are naming a coding session. Write a title.",
        messages=[
            Message.model_validate(
                {
                    "role": "user",
                    "content": "<session>\nfix the login page bug on mobile\n</session>",
                }
            )
        ],
        **extra,
    )


def _settings() -> Settings:
    settings = Settings()
    settings.enable_title_generation_skip = True
    return settings


def test_session_title_is_answered_locally_as_json():
    reply = try_title_skip(_title_request(), _settings())
    assert reply is not None
    block = reply.content[0]
    text = block["text"] if isinstance(block, dict) else block.model_dump()["text"]
    assert json.loads(text) == {"title": "fix the login page bug"}


def test_local_reply_streams_when_asked():
    reply = try_title_skip(_title_request(), _settings())
    assert reply is not None
    events = message_events(reply)
    assert events[0].startswith("event: message_start")
    assert "naming" not in "".join(events)
    assert "title" in "".join(events)
    assert events[-1].startswith("event: message_stop")


def test_old_suggestion_marker_does_not_blank_later_replies():
    pasted = Message.model_validate(
        {"role": "user", "content": "what does [SUGGESTION MODE: mean?"}
    )
    later = Message.model_validate({"role": "user", "content": "now fix the bug"})
    request = MessagesRequest(model="m", max_tokens=100, messages=[pasted, later])
    assert not is_suggestion_mode_request(request)
