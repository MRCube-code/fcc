"""fcc_launcher.py (the launcher for Windows, usable anywhere) and install.py's PATH merge."""

import importlib.util
import os
import socket
import stat
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT))
import fcc_launcher as launcher  # noqa: E402


@pytest.fixture(autouse=True)
def no_update_check(monkeypatch):
    """Launching must not contact GitHub from a test."""
    monkeypatch.setenv("FCC_UPDATE_CHECK", "0")
    monkeypatch.setenv("FCC_FULL", "1")  # most tests compare the exact claude arguments


spec = importlib.util.spec_from_file_location("fcc_install", ROOT / "install.py")
assert spec is not None and spec.loader is not None
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)

FAKE_GATEWAY = textwrap.dedent(
    """
    import sys, threading, time
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200 if self.path == "/health" else 404)
            self.end_headers()
            self.wfile.write(b"{}")
        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", int(sys.argv[1])), Handler)
    if len(sys.argv) > 2:
        threading.Timer(float(sys.argv[2]), server.shutdown).start()
    server.serve_forever()
    """
)
CLAUDE = """#!/bin/sh
{
  echo "cwd=$PWD"
  echo "base=$ANTHROPIC_BASE_URL"
  echo "token=$ANTHROPIC_AUTH_TOKEN"
  echo "apikey=${ANTHROPIC_API_KEY:-}"
  echo "nothinking=${CLAUDE_CODE_DISABLE_THINKING:-}"
  echo "args=$*"
} > "$FAKE_SEEN"
"""


@pytest.fixture
def world(tmp_path, monkeypatch):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    repo = tmp_path / "repo"
    repo.mkdir()
    project = tmp_path / "project"
    project.mkdir()
    fake = tmp_path / "fake_gateway.py"
    fake.write_text(FAKE_GATEWAY)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    claude = bin_dir / "claude"
    claude.write_text(CLAUDE)
    claude.chmod(claude.stat().st_mode | stat.S_IEXEC)

    monkeypatch.setattr(launcher, "REPO", repo)
    monkeypatch.setattr(launcher, "home_flags", list)
    monkeypatch.setattr(launcher, "PORT", port)
    monkeypatch.setattr(launcher, "BASE_URL", f"http://127.0.0.1:{port}")
    monkeypatch.setattr(
        launcher, "gateway_command", lambda: [sys.executable, str(fake), str(port)]
    )
    monkeypatch.setattr(launcher, "START_TIMEOUT_SECONDS", 10)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("FAKE_SEEN", str(tmp_path / "seen.txt"))
    for name in (
        "ANTHROPIC_BASE_URL",
        "ANTHROPIC_AUTH_TOKEN",
        "ANTHROPIC_API_KEY",
        "PROXY_AUTH_TOKEN",
        "CLAUDE_CODE_DISABLE_THINKING",
        "FCC_SECRETS_FILE",
        "FCC_MODELS_FILE",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(project)

    class World:
        pass

    w = World()
    w.tmp, w.repo, w.project, w.port, w.fake = tmp_path, repo, project, port, fake
    w.seen = lambda: dict(
        line.split("=", 1) for line in (tmp_path / "seen.txt").read_text().splitlines()
    )
    return w


def test_listening_pids_reads_windows_netstat_output():
    output = (
        "  Proto  Local Address          Foreign Address        State           PID\n"
        "  TCP    127.0.0.1:8082         0.0.0.0:0              LISTENING       4242\n"
        "  TCP    0.0.0.0:80082          0.0.0.0:0              LISTENING       1\n"
        "  TCP    127.0.0.1:8082         127.0.0.1:50000        ESTABLISHED     7\n"
        "  TCP    [::]:8082              [::]:0                 LISTENING       4243\n"
    )
    assert launcher.listening_pids(output, 8082) == {4242, 4243}
    assert launcher.listening_pids("", 8082) == set()


def test_merge_path_appends_once_and_ignores_case_and_slashes():
    assert installer.merge_path("C:\\a;C:\\b", "C:\\fcc") == "C:\\a;C:\\b;C:\\fcc"
    assert installer.merge_path("", "C:\\fcc") == "C:\\fcc"
    if os.name == "nt":
        assert installer.merge_path("C:\\a;c:\\FCC\\", "C:\\fcc") is None
    else:
        assert installer.merge_path("/a;/fcc/", "/fcc") is None


def test_saved_keys_and_models_are_loaded_and_listed(world, monkeypatch):
    secrets = world.tmp / "secrets.env"
    secrets.write_text("GROQ_API_KEY='gsk_test'\nEMPTY=\n")
    models = world.tmp / "models.env"
    models.write_text('MODEL_SONNET="groq/x"\n')
    monkeypatch.setenv("FCC_SECRETS_FILE", str(secrets))
    monkeypatch.setenv("FCC_MODELS_FILE", str(models))
    env: dict[str, str] = {}
    launcher.load_saved_env(env)
    assert env["GROQ_API_KEY"] == "gsk_test"
    assert env["MODEL_SONNET"] == "groq/x"
    assert env["FCC_MANAGED_ENV"].split(",") == [
        "GROQ_API_KEY",
        "EMPTY",
        "MODEL_SONNET",
    ]


def test_claude_environment_forces_the_gateway_and_drops_the_anthropic_key(world):
    env = launcher.claude_environment(
        {"ANTHROPIC_BASE_URL": "https://api.anthropic.com", "ANTHROPIC_API_KEY": "sk-x"}
    )
    assert env["ANTHROPIC_BASE_URL"] == launcher.BASE_URL
    assert "ANTHROPIC_API_KEY" not in env
    assert env["ANTHROPIC_AUTH_TOKEN"] == "freecc"
    assert env["CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY"] == "1"


def test_claude_environment_token_order(world):
    (world.repo / ".env").write_text("PROXY_AUTH_TOKEN='from-dotenv'\n")
    assert launcher.claude_environment({})["ANTHROPIC_AUTH_TOKEN"] == "from-dotenv"
    env = launcher.claude_environment({"PROXY_AUTH_TOKEN": "from-env"})
    assert env["ANTHROPIC_AUTH_TOKEN"] == "from-env"
    kept = launcher.claude_environment({"ANTHROPIC_AUTH_TOKEN": "freecc:groq/m"})
    assert kept["ANTHROPIC_AUTH_TOKEN"] == "freecc:groq/m"


def test_has_api_key_looks_in_env_file_and_environment(world):
    assert not launcher.has_api_key({})
    assert not launcher.has_api_key({"GROQ_API_KEY": ""})
    assert launcher.has_api_key({"GROQ_API_KEY": "gsk"})
    (world.repo / ".env").write_text("OPENROUTER_API_KEY=sk-or\n")
    assert launcher.has_api_key({})


def test_starts_the_gateway_runs_claude_in_your_folder_and_stops_it_after(
    world, capsys
):
    assert launcher.main(["hello", "world"]) == 0
    seen = world.seen()
    assert seen["cwd"] == str(world.project)
    assert seen["base"] == launcher.BASE_URL
    assert seen["token"] == "freecc"
    assert seen["args"] == "hello world"
    assert not launcher.healthy()
    assert not launcher.pid_file().exists()
    out = capsys.readouterr().out
    assert "Gateway ready" in out
    assert "No API keys yet" in out


def test_a_running_gateway_is_reused_and_left_running(world, capsys):
    import subprocess

    other = subprocess.Popen([sys.executable, str(world.fake), str(world.port)])
    try:
        for _ in range(40):
            if launcher.healthy():
                break
            import time

            time.sleep(0.25)
        assert launcher.main([]) == 0
        assert "already running" in capsys.readouterr().out
        assert launcher.healthy()
    finally:
        other.terminate()
        other.wait()


def test_fast_sets_the_thinking_switches_and_is_not_passed_on(world):
    assert launcher.main(["--fast", "-p", "hi"]) == 0
    seen = world.seen()
    assert seen["nothinking"] == "1"
    assert seen["args"] == "-p hi"


def test_lite_tools_are_the_default_and_full_is_not_passed_on(world, monkeypatch):
    monkeypatch.delenv("FCC_FULL")
    assert launcher.main(["-p", "hi"]) == 0
    assert world.seen()["args"].startswith("--tools Bash,Read,")
    assert launcher.main(["--full", "--fast", "-p", "hi"]) == 0
    assert world.seen()["args"] == "-p hi"


def test_mode_flag_is_consumed_even_without_a_mode_script(world):
    assert launcher.main(["--mode", "auto", "-p", "hi"]) == 0
    assert world.seen()["args"] == "-p hi"


def test_mode_script_runs_in_your_folder(world):
    (world.project / ".claude").mkdir()
    (world.project / ".claude" / "mode.py").write_text(
        "import sys, pathlib\npathlib.Path('mode-ran.txt').write_text(' '.join(sys.argv[1:]))\n"
    )
    assert launcher.main(["--mode", "dangerous", "go"]) == 0
    assert (world.project / "mode-ran.txt").read_text() == "dangerous yes"
    assert launcher.main(["go"]) == 0
    assert (world.project / "mode-ran.txt").read_text() == "reset-danger"


def test_gateway_only_waits_until_the_gateway_ends(world, monkeypatch, capsys):
    port = str(world.port)
    monkeypatch.setattr(
        launcher,
        "gateway_command",
        lambda: [sys.executable, str(world.fake), port, "1"],
    )
    assert launcher.main(["--gateway"]) == 0
    assert "Gateway ready" in capsys.readouterr().out
    assert not launcher.healthy()


def test_a_gateway_that_dies_at_start_reports_the_log(world, monkeypatch):
    monkeypatch.setattr(
        launcher,
        "gateway_command",
        lambda: [sys.executable, "-c", "print('boom: no module'); raise SystemExit(1)"],
    )
    with pytest.raises(SystemExit) as error:
        launcher.main([])
    assert "Gateway failed to start" in str(error.value)
    assert "boom: no module" in str(error.value)
    assert not launcher.pid_file().exists()


def test_missing_claude_is_reported_before_anything_starts(world, monkeypatch, capsys):
    monkeypatch.setenv("PATH", "/nonexistent")
    assert launcher.main([]) == 1
    assert "'claude' is not installed" in capsys.readouterr().err
    assert not launcher.healthy()


def test_home_flags_pass_settings_and_plugin_dir(tmp_path, monkeypatch):
    monkeypatch.undo()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cc"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    flags = launcher.home_flags()
    assert flags[0] == "--settings"
    assert Path(flags[1]).is_file()
    assert flags[2] == "--plugin-dir"
    assert (tmp_path / "cc" / "commands" / "parallel-build.md").is_file()
