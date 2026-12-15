#!/usr/bin/env python3
"""Check models through the running proxy: streaming, tool call, tool result, coding.

Usage: python3 tools/verify_models.py [provider/model ...] [--no-coding]

Uses real quota: 3 requests per model, plus a short Claude Code session (usually
3-6 requests) for the coding task. OpenRouter free accounts get 50 a day.
"""

import argparse
import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE_URL = os.environ.get("FCC_BASE_URL", "http://127.0.0.1:8082")
DEFAULT_MODELS = [
    "open_router/recursive/flint-v1.1:free",
    "open_router/baidu/ernie-5.5-flash-preview:free",
    "open_router/nvidia/nemotron-3-ultra-550b-a55b:free",
    "open_router/nvidia/nemotron-3.5-lightning:free",
]
TOOL = {
    "name": "add",
    "description": "Add two integers.",
    "input_schema": {
        "type": "object",
        "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}},
        "required": ["a", "b"],
    },
}


def token():
    if os.environ.get("PROXY_AUTH_TOKEN"):
        return os.environ["PROXY_AUTH_TOKEN"]
    env_file = Path(__file__).resolve().parent.parent / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            if line.strip().startswith("PROXY_AUTH_TOKEN="):
                return line.split("=", 1)[1].strip().strip("\"'") or "freecc"
    return "freecc"


def stream(model, messages, tools=None):
    """One streamed request -> (content blocks, stop_reason, first token s, total s)."""
    body = {
        "model": f"claude-fcc/{model}",
        "max_tokens": 2000,
        "stream": True,
        "messages": messages,
    }
    if tools:
        body["tools"] = tools
    request = urllib.request.Request(
        f"{BASE_URL}/v1/messages",
        data=json.dumps(body).encode(),
        headers={"content-type": "application/json", "x-api-key": token()},
    )
    start = time.monotonic()
    blocks, partial = {}, {}
    stop_reason, first, stopped = None, None, False
    with urllib.request.urlopen(request, timeout=180) as response:
        for raw in response:
            if not raw.startswith(b"data: "):
                continue
            event = json.loads(raw[6:])
            kind = event.get("type")
            if kind == "error":
                raise RuntimeError(event["error"]["message"])
            if kind == "content_block_start":
                blocks[event["index"]] = dict(event["content_block"])
            elif kind == "content_block_delta":
                first = first or time.monotonic() - start
                delta, block = event["delta"], blocks[event["index"]]
                if delta["type"] == "text_delta":
                    block["text"] += delta["text"]
                elif delta["type"] == "input_json_delta":
                    index = event["index"]
                    partial[index] = partial.get(index, "") + delta["partial_json"]
            elif kind == "message_delta":
                stop_reason = event["delta"]["stop_reason"]
            elif kind == "message_stop":
                stopped = True
    if not stopped:
        raise RuntimeError("stream ended without message_stop")
    for index, text in partial.items():
        blocks[index]["input"] = json.loads(text)
    content = [blocks[i] for i in sorted(blocks)]
    return content, stop_reason, first or 0.0, time.monotonic() - start


def check_streaming(model):
    content, _, first, total = stream(
        model, [{"role": "user", "content": "Reply with exactly: OK"}]
    )
    text = "".join(b.get("text", "") for b in content)
    assert "OK" in text, f"unexpected reply {text[:80]!r}"
    return f"first token {first:.1f}s, total {total:.1f}s"


def check_tools(model):
    question = {"role": "user", "content": "Use the add tool to add 4127 and 5892."}
    content, stop, _, _ = stream(model, [question], [TOOL])
    calls = [b for b in content if b["type"] == "tool_use"]
    assert calls and stop == "tool_use", f"no tool call (stop_reason={stop})"
    assert calls[0]["input"] == {"a": 4127, "b": 5892}, f"bad input {calls[0]['input']}"
    history = [
        question,
        {"role": "assistant", "content": calls[:1]},
        {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": calls[0]["id"],
                    "content": "10019",
                }
            ],
        },
    ]
    content, _, _, total = stream(model, history, [TOOL])
    text = "".join(b.get("text", "") for b in content).replace(",", "")
    assert "10019" in text, f"tool result not used: {text[:80]!r}"
    return f"call and result round trip, {total:.1f}s"


def check_coding(model):
    """Let Claude Code fix a one-line bug in a throwaway directory."""
    claude = shutil.which("claude")
    assert claude, "claude CLI not found"
    env = {
        **os.environ,
        "ANTHROPIC_BASE_URL": BASE_URL,
        "ANTHROPIC_AUTH_TOKEN": token(),
    }
    env.pop("ANTHROPIC_API_KEY", None)
    with tempfile.TemporaryDirectory() as directory:
        target = Path(directory) / "calc.py"
        target.write_text("def add(a, b):\n    return a - b\n")
        start = time.monotonic()
        run = subprocess.run(
            [
                claude,
                "--model",
                f"claude-fcc/{model}",
                "-p",
                "calc.py has a bug: add() must return the sum. Fix the file.",
                "--tools",
                "Read,Edit,Write",
                "--permission-mode",
                "acceptEdits",
                "--max-turns",
                "8",
                "--output-format",
                "text",
            ],
            cwd=directory,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=600,
        )
        assert run.returncode == 0, (run.stdout + run.stderr).strip()[-200:]
        # Inspect the syntax tree; never execute model-written code.
        returns = [
            node.value
            for node in ast.walk(ast.parse(target.read_text()))
            if isinstance(node, ast.Return)
        ]
        assert returns and isinstance(getattr(returns[0], "op", None), ast.Add), (
            f"file not fixed: {target.read_text()[:100]!r}"
        )
        return f"fixed calc.py in {time.monotonic() - start:.0f}s"


def main():
    parser = argparse.ArgumentParser(description=(__doc__ or "").partition("\n")[0])
    parser.add_argument("models", nargs="*", default=DEFAULT_MODELS)
    parser.add_argument("--no-coding", action="store_true")
    args = parser.parse_args()
    checks = [("streaming", check_streaming), ("tools", check_tools)]
    if not args.no_coding:
        checks.append(("coding", check_coding))

    failures = 0
    for model in args.models:
        model = model.removeprefix("claude-fcc/")
        print(f"\n{model}")
        for name, check in checks:
            try:
                print(f"  PASS {name}: {check(model)}", flush=True)
            except urllib.error.HTTPError as error:
                failures += 1
                print(f"  FAIL {name}: HTTP {error.code} {error.read()[:200]!r}")
                break
            except Exception as error:
                failures += 1
                print(f"  FAIL {name}: {error}")
                break  # don't spend more quota on a model that already failed
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
