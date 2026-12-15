"""tools/probe_models.py: request shape, answer classification and a full run."""

import importlib.util
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import ClassVar

import pytest

_PATH = Path(__file__).parents[2] / "tools" / "probe_models.py"
_spec = importlib.util.spec_from_file_location("probe_models", _PATH)
assert _spec is not None
assert _spec.loader is not None
probe_models = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(probe_models)


def _sse(*events):
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)


def _tool_stream(name="Read", arguments='{"file_path": "/tmp/probe/README.md"}'):
    half = len(arguments) // 2
    return _sse(
        {
            "type": "content_block_start",
            "index": 0,
            "content_block": {"type": "tool_use", "name": name},
        },
        {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "input_json_delta", "partial_json": arguments[:half]},
        },
        {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "input_json_delta", "partial_json": arguments[half:]},
        },
        {"type": "message_delta", "delta": {"stop_reason": "tool_use"}},
    )


def test_request_is_claude_code_sized():
    body = probe_models.build_body("m")
    assert len(body["tools"]) == 12
    assert body["stream"] is True
    size = len(json.dumps(body))
    assert 40000 < size < 90000  # roughly 12K tokens


def test_correct_tool_call_passes():
    parsed = probe_models.parse_sse(_tool_stream())
    assert probe_models.classify(parsed) == ("PASS", "")


@pytest.mark.parametrize(
    ("stream", "status"),
    [
        (_tool_stream(name="Bash"), "WRONG_TOOL"),
        (_tool_stream(arguments='{"file_path": '), "BAD_JSON"),
        (_tool_stream(arguments='{"path": "/x"}'), "BAD_JSON"),
        (
            _sse(
                {
                    "type": "content_block_delta",
                    "index": 0,
                    "delta": {"type": "text_delta", "text": "I will read it"},
                }
            ),
            "NO_TOOL",
        ),
        (
            _sse({"type": "error", "error": {"message": "rate limited, try later"}}),
            "RATE_LIMITED",
        ),
        (_sse({"type": "error", "error": {"message": "model gone"}}), "ERROR"),
    ],
)
def test_bad_answers_are_classified(stream, status):
    assert probe_models.classify(probe_models.parse_sse(stream))[0] == status


class _Fake(BaseHTTPRequestHandler):
    seen: ClassVar[list] = []

    def log_message(self, *args):
        pass

    def do_GET(self):
        body = json.dumps(
            {
                "data": [
                    {"id": "claude-fcc/groq/a"},
                    {"id": "claude-fcc/open_router/b:free"},
                    {"id": "claude-fcc/open_router/c:free"},
                ]
            }
        ).encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        length = int(self.headers["content-length"])
        self.rfile.read(length)
        _Fake.seen.append(
            (self.headers["x-api-key"], self.headers["x-fcc-no-fallback"])
        )
        good = self.headers["x-api-key"].endswith("open_router/b:free")
        body = _tool_stream() if good else _tool_stream(name="Bash")
        self.send_response(200)
        self.end_headers()
        self.wfile.write(body.encode())


def test_full_run_against_a_fake_proxy(tmp_path, monkeypatch, capsys):
    server = HTTPServer(("127.0.0.1", 0), _Fake)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        monkeypatch.setattr(
            probe_models, "BASE_URL", f"http://127.0.0.1:{server.server_port}"
        )
        monkeypatch.setattr(probe_models, "TOKEN", "tok")
        out = tmp_path / "results.json"
        code = probe_models.main(
            ["--provider", "open_router", "--delay", "0", "--out", str(out)]
        )
    finally:
        server.shutdown()
    assert code == 0
    rows = json.loads(out.read_text())
    assert [(r["model"], r["status"]) for r in rows] == [
        ("open_router/b:free", "PASS"),
        ("open_router/c:free", "WRONG_TOOL"),
    ]
    # the model is pinned through the token, and fallback is switched off
    assert _Fake.seen[0] == ("tok:open_router/b:free", "1")
    assert "1 of 2 passed" in capsys.readouterr().out


def test_unreachable_proxy_is_reported(monkeypatch, capsys):
    monkeypatch.setattr(probe_models, "BASE_URL", "http://127.0.0.1:1")
    assert probe_models.main([]) == 1
    assert "Cannot reach the proxy" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("message", "code", "status"),
    [
        (
            "models/aqa is not found for API version v1main, or is not supported for generateContent",
            404,
            "UNSUPPORTED",
        ),
        ("This model is no longer available to new users", 404, "UNSUPPORTED"),
        ("`tool calling` is not supported with this model", 400, "UNSUPPORTED"),
        ("Function calling is not enabled for models/x", 400, "UNSUPPORTED"),
        (
            "tool call validation failed: parameters did not match schema",
            400,
            "BAD_TOOL_CALL",
        ),
        ("Provider returned error", 429, "RATE_LIMITED"),
        ("Quota exceeded for this project", None, "RATE_LIMITED"),
        ("This model is currently experiencing high demand", 503, "BUSY"),
        ("Request timed out. (request_id=req_1)", None, "TIMEOUT"),
        (
            "models/genie-4 is only available through the Interactions API.",
            400,
            "UNSUPPORTED",
        ),
        ("something odd happened", 500, "ERROR"),
    ],
)
def test_error_status(message, code, status):
    assert probe_models.error_status(message, code) == status


def test_repeated_runs_are_summarised():
    ok, bad = ("PASS", "", 1.0), ("BAD_JSON", "no path", 3.0)
    assert probe_models.summarize([ok, ok, ok])["status"] == "PASS"
    flaky = probe_models.summarize([ok, bad, ok])
    assert (flaky["status"], flaky["passes"], flaky["runs"]) == ("FLAKY", 2, 3)
    assert flaky["detail"] == "no path"
    assert probe_models.summarize([bad, bad])["status"] == "BAD_JSON"
    assert probe_models.summarize([ok, bad])["seconds"] == 2.0
