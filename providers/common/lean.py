"""Shrink a Claude Code request for providers with a small tokens-per-minute limit.

Claude Code's first request is about 12k tokens, mostly tool descriptions. Groq's free
plan allows 8k tokens a minute, so it answers 413 however short the prompt is.
"""

import json
import re
from typing import Any

from providers.common.message_converter import has_images, strip_images

# Tools a small model rarely needs; each costs 400-900 tokens of description.
DROP_TOOLS = frozenset(
    {
        "Agent",
        "Skill",
        "ToolSearch",
        "ListAgents",
        "Workflow",
        "ScheduleWakeup",
        "ReportFindings",
        "DeferredToolPlaceholder",
    }
)
MAX_DESCRIPTION_CHARS = 200
MAX_SYSTEM_CHARS = 3000
MAX_OUTPUT_TOKENS = 1500
# A small request may ask for a longer answer: 1,500 tokens cuts a file write in half.
ROOMY_OUTPUT_TOKENS = 3000
# Input plus answer to stay under, below Groq's 8k tokens a minute.
REQUEST_BUDGET_TOKENS = 7000
# Tool results for lean providers: one result at most this long, older ones shorter.
LEAN_TOOL_RESULT_CHARS = 6000
OLD_TOOL_RESULT_CHARS = 1500
RECENT_TOOL_RESULTS = 2

_REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.DOTALL)


def _slim_schema(schema: Any) -> Any:
    """Keep types, enums and required lists; drop prose."""
    if isinstance(schema, dict):
        return {
            key: (
                {name: _slim_schema(prop) for name, prop in value.items()}
                if key == "properties" and isinstance(value, dict)
                else _slim_schema(value)
            )
            for key, value in schema.items()
            if key not in ("description", "title", "$schema", "examples")
        }
    if isinstance(schema, list):
        return [_slim_schema(item) for item in schema]
    return schema


def _slim_tool(tool: dict[str, Any]) -> dict[str, Any]:
    function = dict(tool["function"])
    description = str(function.get("description", "")).strip()
    function["description"] = description.split("\n", 1)[0][:MAX_DESCRIPTION_CHARS]
    function["parameters"] = _slim_schema(function.get("parameters", {}))
    return {**tool, "function": function}


def _strip_reminders(text: str) -> str:
    stripped = _REMINDER.sub("", text).strip()
    return stripped or text  # never leave a message empty


def _slim_message(message: dict[str, Any]) -> dict[str, Any]:
    content = message.get("content")
    role = message.get("role")
    if role == "system" and isinstance(content, str):
        return {**message, "content": content[:MAX_SYSTEM_CHARS]}
    if role == "user" and isinstance(content, str):
        return {**message, "content": _strip_reminders(content)}
    if role == "user" and isinstance(content, list):
        parts = [
            {**p, "text": _strip_reminders(p["text"])}
            if p.get("type") == "text" and isinstance(p.get("text"), str)
            else p
            for p in content
        ]
        return {**message, "content": parts}
    return message


def shrink_body(body: dict[str, Any]) -> dict[str, Any]:
    """Return a smaller copy of an OpenAI-format chat request."""
    slim = dict(body)
    tools = [
        _slim_tool(t)
        for t in body.get("tools") or []
        if t.get("function", {}).get("name") not in DROP_TOOLS
    ]
    if tools:
        slim["tools"] = tools
    else:
        slim.pop("tools", None)
        slim.pop("tool_choice", None)
    slim["messages"] = [_slim_message(m) for m in body.get("messages", [])]
    if has_images(slim):  # one image costs thousands of tokens; lean limits are tiny
        slim = strip_images(slim)
    spare = REQUEST_BUDGET_TOKENS - len(json.dumps(slim)) // 4
    ceiling = max(MAX_OUTPUT_TOKENS, min(ROOMY_OUTPUT_TOKENS, spare))
    for key in ("max_tokens", "max_completion_tokens"):
        if slim.get(key):
            slim[key] = min(slim[key], ceiling)
    return slim


def _cut(text: str, limit: int) -> str:
    head = text[: limit * 6 // 10]
    tail = text[len(text) - (limit - len(head)) :]
    trimmed = len(text) - len(head) - len(tail)
    return f"{head}\n[... {trimmed} characters trimmed by the gateway ...]\n{tail}"


def trim_tool_results(
    body: dict[str, Any], max_chars: int, old_chars: int = OLD_TOOL_RESULT_CHARS
) -> dict[str, Any]:
    """Return a copy of an OpenAI-format request with long tool results cut down.

    A long file read or build log is re-sent with every later request. The last
    RECENT_TOOL_RESULTS results may use `max_chars`; older ones are cut to `old_chars`.
    The start and end of a result are kept, since errors and summaries sit there.
    """
    messages = body.get("messages", [])
    tool_at = [
        i
        for i, m in enumerate(messages)
        if m.get("role") == "tool" and isinstance(m.get("content"), str)
    ]
    recent = set(tool_at[-RECENT_TOOL_RESULTS:])
    out = list(messages)
    for i in tool_at:
        limit = max_chars if i in recent else min(old_chars, max_chars)
        text = messages[i]["content"]
        if len(text) > limit:
            out[i] = {**messages[i], "content": _cut(text, limit)}
    return {**body, "messages": out}
