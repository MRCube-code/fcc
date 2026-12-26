"""A screenshot inside a tool result must not be counted as base64 text."""

from api.models.anthropic import Message
from api.request_utils import get_token_count


def test_tool_result_image_is_counted_as_one_image():
    image = {
        "type": "image",
        "source": {"type": "base64", "media_type": "image/png", "data": "A" * 400_000},
    }
    message = Message.model_validate(
        {
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": "t", "content": [image]}
            ],
        }
    )
    assert get_token_count([message]) < 1000
