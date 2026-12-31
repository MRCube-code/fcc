import json

from providers.common.lean import (
    MAX_OUTPUT_TOKENS,
    ROOMY_OUTPUT_TOKENS,
    shrink_body,
)


def _tool(name, description="Does a thing.\nLong usage notes " * 40):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "A long prose " * 30},
                    "description": {"type": "string", "description": "x" * 50},
                    "mode": {"type": "string", "enum": ["a", "b"]},
                },
                "required": ["path"],
            },
        },
    }


def _body():
    return {
        "model": "openai/gpt-oss-20b",
        "max_tokens": 32000,
        "messages": [
            {"role": "system", "content": "rule " * 2000},
            {
                "role": "user",
                "content": "<system-reminder>skills " * 50
                + "</system-reminder>\nfix the bug",
            },
        ],
        "tools": [_tool("Read"), _tool("Bash"), _tool("Workflow"), _tool("Agent")],
        "tool_choice": "auto",
    }


def test_drops_rarely_used_tools_and_shortens_the_rest():
    slim = shrink_body(_body())
    assert [t["function"]["name"] for t in slim["tools"]] == ["Read", "Bash"]
    function = slim["tools"][0]["function"]
    assert len(function["description"]) <= 200
    assert "\n" not in function["description"]


def test_schema_keeps_structure_but_loses_prose():
    properties = shrink_body(_body())["tools"][0]["function"]["parameters"][
        "properties"
    ]
    # a property that is itself called "description" must survive
    assert set(properties) == {"path", "description", "mode"}
    assert properties["path"] == {"type": "string"}
    assert properties["mode"]["enum"] == ["a", "b"]


def test_system_prompt_reminders_and_output_are_capped():
    slim = shrink_body(_body())
    assert len(slim["messages"][0]["content"]) == 3000
    assert slim["messages"][1]["content"] == "fix the bug"
    assert slim["max_tokens"] == ROOMY_OUTPUT_TOKENS


def test_a_large_request_keeps_the_short_answer_limit():
    body = _body()
    body["messages"][1]["content"] = "x" * 40000
    assert shrink_body(body)["max_tokens"] == MAX_OUTPUT_TOKENS


def test_message_that_is_only_a_reminder_is_not_emptied():
    body = _body()
    body["messages"][1]["content"] = "<system-reminder>only</system-reminder>"
    assert shrink_body(body)["messages"][1]["content"]


def test_list_content_and_no_tools():
    body = _body()
    body["tools"] = [_tool("Agent")]
    body["messages"][1]["content"] = [
        {"type": "text", "text": "<system-reminder>x</system-reminder>do it"},
        {"type": "image_url", "image_url": {"url": "data:..."}},
    ]
    slim = shrink_body(body)
    assert "tools" not in slim
    assert "tool_choice" not in slim
    # Lean limits are tiny and an image costs thousands of tokens: it becomes text.
    assert slim["messages"][1]["content"] == "do it\n[image omitted]"


def test_original_body_is_not_modified():
    body = _body()
    before = json.dumps(body)
    shrink_body(body)
    assert json.dumps(body) == before
