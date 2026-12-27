#!/usr/bin/env python3
"""Probe free models with a Claude-Code-sized tool-calling request.

Usage: python3 tools/probe_models.py [provider/model ...] [--provider NAME] [--limit N]\n       [--skip N] [--repeat N] [--out FILE]

Sends, through the running proxy, one request per model with 12 Claude-Code-style
tools and a long system prompt (about 12K tokens) and checks that the model answers
with a correct `Read` tool call. Fallback is switched off for these requests, so a
failing model cannot be answered by another one. It uses real quota (1 request per
model) and prints a table; it never changes your configuration or prints keys.
"""

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fcc_cli import token as gateway_token

BASE_URL = os.environ.get("FCC_BASE_URL", "http://127.0.0.1:8082")
TOKEN = gateway_token()
MODEL_ID_PREFIX = "claude-fcc/"

_TOOL_NAMES = (
    ("Read", "Read a file from disk", {"file_path": "Absolute path of the file"}),
    ("Write", "Write a file", {"file_path": "Path", "content": "File content"}),
    (
        "Edit",
        "Replace text in a file",
        {"file_path": "Path", "old_string": "Text", "new_string": "Text"},
    ),
    ("Bash", "Run a shell command", {"command": "The command"}),
    ("Glob", "Find files by pattern", {"pattern": "Glob pattern"}),
    ("Grep", "Search file contents", {"pattern": "Regex"}),
    ("WebFetch", "Fetch a URL", {"url": "The URL"}),
    ("TaskCreate", "Create a task", {"subject": "Title", "description": "Details"}),
    ("TaskUpdate", "Update a task", {"taskId": "Id", "status": "New status"}),
    ("NotebookEdit", "Edit a notebook cell", {"path": "Path", "source": "Code"}),
    ("AskUserQuestion", "Ask the user", {"question": "The question"}),
    ("Skill", "Run a skill", {"skill": "Skill name"}),
)
_GUIDELINES = (
    "You are an interactive coding agent. Use the tools to read, search and edit the "
    "user's project. Prefer small, focused changes. Read a file before editing it. "
    "Never print secrets. Ask before destructive actions. Keep answers short. "
    "Follow the project's conventions and run the tests after changes. "
)


def build_tools() -> list[dict]:
    tools = []
    for name, description, properties in _TOOL_NAMES:
        tools.append(
            {
                "name": name,
                "description": description + ". " + _GUIDELINES * 3,
                "input_schema": {
                    "type": "object",
                    "properties": {
                        key: {"type": "string", "description": text}
                        for key, text in properties.items()
                    },
                    "required": list(properties),
                },
            }
        )
    return tools


def build_body(model: str, target_chars: int = 40000) -> dict:
    system = _GUIDELINES * (target_chars // len(_GUIDELINES))
    return {
        "model": model,
        "max_tokens": 512,
        "stream": True,
        "system": system,
        "tools": build_tools(),
        "messages": [
            {
                "role": "user",
                "content": "Use the Read tool to read /tmp/probe/README.md. Do nothing else.",
            }
        ],
    }


def parse_sse(text: str) -> dict:
    """Collect the tool calls, text and error from an Anthropic SSE stream."""
    tools: dict[int, dict] = {}
    result: dict = {"text": "", "tools": [], "error": None, "stop_reason": None}
    for block in text.split("\n\n"):
        data = next(
            (ln[5:].strip() for ln in block.splitlines() if ln.startswith("data:")), ""
        )
        if not data:
            continue
        try:
            event = json.loads(data)
        except ValueError:
            continue
        kind = event.get("type")
        if kind == "error":
            result["error"] = (event.get("error") or {}).get("message", "error")
        elif kind == "content_block_start":
            block_data = event.get("content_block", {})
            if block_data.get("type") == "tool_use":
                tools[event["index"]] = {"name": block_data.get("name"), "json": ""}
        elif kind == "content_block_delta":
            delta = event.get("delta", {})
            if delta.get("type") == "input_json_delta" and event["index"] in tools:
                tools[event["index"]]["json"] += delta.get("partial_json", "")
            elif delta.get("type") == "text_delta":
                result["text"] += delta.get("text", "")
        elif kind == "message_delta":
            result["stop_reason"] = (event.get("delta") or {}).get("stop_reason")
    result["tools"] = [tools[i] for i in sorted(tools)]
    return result


_UNSUPPORTED = re.compile(
    r"not supported|not enabled|no longer available|not found|only supports"
    r"|only available through"
    r"|does not support|decommissioned|invalid model",
    re.I,
)
_BAD_CALL = re.compile(r"validation failed|did not match schema", re.I)
_LIMITED = re.compile(
    r"\b429\b|rate.?limit|quota|too many requests|resource.?exhausted", re.I
)
_TIMEOUT = re.compile(r"timed out|timeout", re.I)
_BUSY = re.compile(
    r"\b50[234]\b|high demand|overloaded|unavailable|try again later", re.I
)


def error_status(message: str, code: int | None = None) -> str:
    """UNSUPPORTED (cannot do this), BAD_TOOL_CALL, RATE_LIMITED, BUSY, TIMEOUT or ERROR."""
    if _UNSUPPORTED.search(message):
        return "UNSUPPORTED"
    if _BAD_CALL.search(message):
        return "BAD_TOOL_CALL"
    if code == 429 or _LIMITED.search(message):
        return "RATE_LIMITED"
    if code in (502, 503, 504) or _BUSY.search(message):
        return "BUSY"
    if _TIMEOUT.search(message):
        return "TIMEOUT"
    return "ERROR"


def classify(parsed: dict) -> tuple[str, str]:
    """(status, detail) for one answer: PASS, NO_TOOL, WRONG_TOOL, BAD_JSON or an error."""
    if parsed["error"]:
        message = parsed["error"]
        return error_status(message), message[:120]
    if not parsed["tools"]:
        return "NO_TOOL", "answered in text: " + parsed["text"][:60].replace("\n", " ")
    call = parsed["tools"][0]
    if call["name"] != "Read":
        return "WRONG_TOOL", f"called {call['name']}"
    try:
        arguments = json.loads(call["json"] or "{}")
    except ValueError:
        return "BAD_JSON", call["json"][:80]
    path = arguments.get("file_path") if isinstance(arguments, dict) else None
    if not isinstance(path, str) or "README" not in path:
        return "BAD_JSON", f"arguments were {call['json'][:80]}"
    return "PASS", ""


def summarize(results: list[tuple[str, str, float]]) -> dict:
    """Combine repeated runs: PASS if all passed, FLAKY if only some did."""
    passes = sum(1 for status, _, _ in results if status == "PASS")
    last_status, last_detail, _ = results[-1]
    if passes == len(results):
        status = "PASS"
    elif passes:
        status = "FLAKY"
    else:
        status = last_status
    failed = next((d for s, d, _ in results if s != "PASS"), "")
    seconds = sum(s for _, _, s in results) / len(results)
    return {
        "status": status,
        "passes": passes,
        "runs": len(results),
        "detail": failed if status != "PASS" else last_detail,
        "seconds": round(seconds, 1),
    }


def _request(path: str, token: str, body: dict | None = None, timeout: int = 120):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(BASE_URL + path, data=data)
    request.add_header("x-api-key", token)
    request.add_header("anthropic-version", "2023-06-01")
    request.add_header("x-fcc-no-fallback", "1")
    if data is not None:
        request.add_header("content-type", "application/json")
    return urllib.request.urlopen(request, timeout=timeout)


def list_candidates() -> list[str]:
    with _request("/v1/models", TOKEN, timeout=60) as response:
        listing = json.load(response)
    ids = [item["id"].removeprefix(MODEL_ID_PREFIX) for item in listing["data"]]
    return [model for model in ids if "/" in model]


def probe(model: str, timeout: int) -> tuple[str, str, float]:
    started = time.monotonic()
    try:
        with _request(
            "/v1/messages", f"{TOKEN}:{model}", build_body(model), timeout
        ) as response:
            text = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:120]
        status = error_status(detail, exc.code)
        return status, f"HTTP {exc.code} {detail}", time.monotonic() - started
    except (urllib.error.URLError, OSError) as exc:
        return "ERROR", str(exc)[:120], time.monotonic() - started
    status, detail = classify(parse_sse(text))
    return status, detail, time.monotonic() - started


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("models", nargs="*", help="provider/model ids to test")
    parser.add_argument("--provider", help="only models of this provider")
    parser.add_argument("--limit", type=int, default=6, help="most models to test")
    parser.add_argument("--skip", type=int, default=0, help="skip the first N models")
    parser.add_argument(
        "--repeat", type=int, default=1, help="requests per model (3 shows flaky ones)"
    )
    parser.add_argument(
        "--delay", type=float, default=5.0, help="seconds between models"
    )
    parser.add_argument("--timeout", type=int, default=120)
    parser.add_argument("--out", default="probe-results.json")
    args = parser.parse_args(argv)

    try:
        models = args.models or list_candidates()
    except (urllib.error.URLError, OSError, ValueError) as exc:
        print(f"Cannot reach the proxy at {BASE_URL}: {exc}")
        return 1
    if args.provider:
        models = [m for m in models if m.startswith(args.provider + "/")]
    models = models[args.skip :]
    skipped = max(0, len(models) - args.limit)
    models = models[: args.limit]
    if not models:
        print("No models to test.")
        return 1
    runs = max(1, args.repeat)
    print(
        f"Testing {len(models)} model(s), {runs} request(s) each (12 tools, ~12K tokens)."
    )
    if skipped:
        print(f"{skipped} more not tested; raise --limit, use --skip or --provider.")

    rows = []
    for number, model in enumerate(models):
        results = []
        for attempt in range(runs):
            if number or attempt:
                time.sleep(args.delay)
            results.append(probe(model, args.timeout))
        row = {"model": model, **summarize(results)}
        rows.append(row)
        score = f" {row['passes']}/{row['runs']}" if runs > 1 else ""
        label = row["status"] + score
        print(f"{label:<16}{row['seconds']:6.1f}s  {model}  {row['detail']}")
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(rows, handle, indent=2)
    passed = [r for r in rows if r["status"] == "PASS"]
    print(f"\n{len(passed)} of {len(rows)} passed. Results saved to {args.out}.")
    print(
        "BUSY and RATE_LIMITED are temporary; UNSUPPORTED means the model cannot be used."
    )
    print("A pass shows one correct tool call, not that the model is good at coding.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
