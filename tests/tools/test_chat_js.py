"""The chat page's browser script: its pure helpers, run with Node."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "api" / "chat.js"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="node not installed")


def run(expression: str):
    code = f"const c=require({json.dumps(str(SCRIPT))});console.log(JSON.stringify({expression}))"
    out = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, timeout=30, check=True
    )
    return json.loads(out.stdout)


def test_script_is_valid_javascript():
    subprocess.run(["node", "--check", str(SCRIPT)], check=True, timeout=30)


def test_split_fences_handles_text_code_and_an_open_fence():
    assert run('c.splitFences("a\\n```py\\nx=1\\n```\\nb")') == [
        {"code": False, "text": "a\n"},
        {"code": True, "text": "x=1\n"},
        {"code": False, "text": "\nb"},
    ]
    assert run('c.splitFences("```js\\nlet a")') == [{"code": True, "text": "let a"}]
    assert run('c.splitFences("")') == []


def test_parse_sse_keeps_the_unfinished_part_and_skips_junk():
    stream = (
        'event: a\ndata: {"n":1}\n\nevent: b\ndata: not json\n\n'
        'data: {"n":2}\n\ndata: {"n"'
    )
    parsed = run(f"c.parseSSE({json.dumps(stream)})")
    assert parsed["events"] == [{"n": 1}, {"n": 2}]
    assert parsed["rest"] == 'data: {"n"'


def test_error_text_prefers_the_server_message():
    assert run('c.errorText(400, \'{"error":{"message":"No key"}}\')') == "No key"
    assert run('c.errorText(403, \'{"detail":"Reload"}\')') == "Reload"
    assert run('c.errorText(500, "boom")') == "Request failed (500): boom"


def test_download_text_labels_both_sides():
    text = run(
        'c.toMarkdown([{role:"user",content:"hi"},{role:"assistant",content:"yo"}])'
    )
    assert text == "**You:**\n\nhi\n\n---\n\n**Assistant:**\n\nyo"
