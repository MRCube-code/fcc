"""fcc_cli.py: stats, models, paths, completion and the run/resume/continue rewrites."""

import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT))
import fcc_cli as cli  # noqa: E402

USAGE = {
    "day": "2026-12-20",
    "models": {
        "groq/a": {"requests": 8, "errors": 2, "tokens": 12000},
        "openrouter/b": {"requests": 2, "errors": 0, "tokens": 1500000},
    },
}
MODELS = {
    "tiers": {
        "haiku": [
            {"model": "groq/a", "free": True, "keys": 1, "cooldown_seconds": 0},
            {"model": "nvidia/x", "free": False, "keys": 0, "cooldown_seconds": 30},
        ],
        "default": [],
    }
}


@pytest.fixture
def gateway(monkeypatch):
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, self.headers.get("x-api-key")))
            body = {"/fcc/usage": USAGE, "/fcc/models": MODELS}.get(self.path)
            self.send_response(200 if body else 404)
            self.end_headers()
            self.wfile.write(json.dumps(body or {}).encode())

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("FCC_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "tok:groq/a")
    yield seen
    server.shutdown()


def test_rewrites():
    assert cli.rewrite(["run", "fix", "it"]) == ["-p", "fix", "it"]
    assert cli.rewrite(["resume"]) == ["--resume"]
    assert cli.rewrite(["continue", "--model", "x"]) == ["--continue", "--model", "x"]
    assert cli.rewrite(["-p", "run"]) == ["-p", "run"]
    assert cli.rewrite([]) == []


def test_stats_table_totals_and_token_without_pin(gateway, capsys):
    assert cli.main(["stats"]) == 0
    out = capsys.readouterr().out
    assert "groq/a" in out and "25%" in out and "TOTAL" in out and "1.5M" in out
    assert out.index("groq/a") < out.index("openrouter/b")
    assert gateway == [("/fcc/usage", "tok")]


def test_stats_json_is_the_raw_answer(gateway, capsys):
    assert cli.main(["stats", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == USAGE


def test_models_marks_refused_and_missing_keys(gateway, capsys):
    assert cli.main(["models"]) == 0
    out = capsys.readouterr().out
    assert "haiku:" in out and "groq/a\n" in out
    assert "nvidia/x  (REFUSED: not free, no key, cooling down 30s)" in out


def test_unreachable_gateway_is_a_clean_error(monkeypatch, capsys):
    monkeypatch.setenv("FCC_BASE_URL", "http://127.0.0.1:9")
    assert cli.main(["stats"]) == 1
    assert "not reachable" in capsys.readouterr().err


def test_empty_usage(capsys):
    assert "No requests yet." in cli.render_stats({"day": "d", "models": {}})


def test_paths_lists_without_reading_secrets(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    (tmp_path / "fcc").mkdir()
    (tmp_path / "fcc" / "secrets.env").write_text("GROQ_API_KEY=supersecret")
    assert cli.main(["paths"]) == 0
    out = capsys.readouterr().out
    assert "secrets.env" in out and "yes" in out and "supersecret" not in out


@pytest.mark.parametrize("shell", ["bash", "zsh", "powershell"])
def test_completion_lists_every_subcommand(shell, capsys):
    assert cli.main(["completion", shell]) == 0
    out = capsys.readouterr().out
    for word in cli.SUBCOMMANDS:
        assert word in out


def test_completion_rejects_unknown_shell(capsys):
    assert cli.main(["completion", "fish"]) == 2


def test_bash_completion_script_is_valid_bash():
    script = cli.completion("bash")
    assert subprocess.run(["bash", "-n"], input=script, text=True).returncode == 0


def test_fcc_start_runs_local_subcommands_without_claude_or_uv(tmp_path):
    """`fcc paths` must work even when uv/claude are missing (exec python3 early)."""
    out = subprocess.run(
        ["bash", str(ROOT / "fcc-start"), "paths"],
        capture_output=True,
        text=True,
        env={
            "PATH": str(Path(sys.executable).parent) + ":/usr/bin:/bin",
            "HOME": str(tmp_path),
        },
    )
    assert out.returncode == 0 and "keys (secrets.env)" in out.stdout


def test_new_commands_exist_with_frontmatter():
    for name in ("review-changes", "init-agents", "handoff", "parallel-build"):
        text = (ROOT / "fcc-pack" / "fcc-tools" / "commands" / f"{name}.md").read_text()
        assert text.startswith("---\ndescription: ")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ('"my tok" # note', "my tok"),
        ("abc # note", "abc"),
        ("abc#notcomment", "abc#notcomment"),
        ("'single'", "single"),
        ("  plain  ", "plain"),
        ('"unterminated', "unterminated"),
        ("", ""),
    ],
)
def test_env_value_reads_like_dotenv(raw, expected):
    assert cli.env_value(raw) == expected


def test_token_from_env_file_with_export_and_comment(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text('export PROXY_AUTH_TOKEN="s3cret" # mine\n')
    monkeypatch.setattr(cli, "REPO", tmp_path)
    for name in ("ANTHROPIC_AUTH_TOKEN", "PROXY_AUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    assert cli.token() == "s3cret"
