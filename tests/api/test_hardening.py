from fastapi.testclient import TestClient

from api.app import app
from api.command_utils import extract_command_prefix
from api.models.anthropic import Message
from providers.common.message_converter import AnthropicToOpenAIConverter


def test_web_page_origin_is_refused_but_cli_requests_are_not():
    client = TestClient(app)
    foreign = client.get("/health", headers={"origin": "https://evil.example"})
    assert foreign.status_code == 403
    assert client.get("/health").status_code == 200


def test_chained_commands_are_not_reported_as_their_first_part():
    for command in ("git diff && rm -rf x", "ls; id", "cat a | sh", "ls\nid"):
        assert extract_command_prefix(command) == "command_injection_detected"


def test_document_blocks_are_accepted():
    block = {"type": "document", "source": {"type": "text", "data": "hello"}}
    message = Message.model_validate({"role": "user", "content": [block]})
    converted = AnthropicToOpenAIConverter.convert_messages([message])
    assert converted == [{"role": "user", "content": "hello"}]
