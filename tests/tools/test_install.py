"""fcc-start and install.sh, run for real with stand-in uv / claude / curl programs."""

import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")

UV = """#!/bin/sh
echo "uv $*" >> "$FAKE_LOG"
case "$1" in
  run) touch "$FAKE_UP"; exec sleep "${FAKE_SLEEP:-30}" ;;
esac
exit 0
"""
CURL = """#!/bin/sh
[ -f "$FAKE_UP" ]
"""
PKILL = """#!/bin/sh
echo "pkill $*" >> "$FAKE_LOG"
exit 0
"""
CLAUDE = """#!/bin/sh
echo "claude $*" >> "$FAKE_LOG"
if [ "$1" = "plugin" ]; then exit 0; fi
{
  echo "cwd=$PWD"
  echo "base=$ANTHROPIC_BASE_URL"
  echo "token=$ANTHROPIC_AUTH_TOKEN"
  echo "args=$*"
  echo "nothinking=${CLAUDE_CODE_DISABLE_THINKING:-}"
  echo "apikey=${ANTHROPIC_API_KEY:-}"
} > "$FAKE_SEEN"
"""


def _script(path, body):
    path.write_text(body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


@pytest.fixture
def world(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    for name in ("fcc-start", "install.sh"):
        shutil.copy(ROOT / name, repo / name)
    (repo / ".env.example").write_text("GROQ_API_KEY=\n")
    (repo / "fcc-pack").mkdir()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _script(bin_dir / "uv", UV)
    _script(bin_dir / "claude", CLAUDE)
    _script(bin_dir / "curl", CURL)
    _script(bin_dir / "pkill", PKILL)
    home = tmp_path / "home"
    home.mkdir()
    project = tmp_path / "myproject"
    project.mkdir()
    env = {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "HOME": str(home),
        "FAKE_LOG": str(tmp_path / "log.txt"),
        "FAKE_SEEN": str(tmp_path / "seen.txt"),
        "FAKE_UP": str(tmp_path / "gateway-up"),
        "XDG_CACHE_HOME": str(tmp_path / "cache"),
        "FCC_FULL": "1",  # most tests compare the exact claude arguments
    }
    for name in (
        "ANTHROPIC_BASE_URL",
        "ANTHROPIC_AUTH_TOKEN",
        "PROXY_AUTH_TOKEN",
        "CLAUDE_CODE_DISABLE_THINKING",
    ):
        env.pop(name, None)
    for name in [n for n in env if n.endswith("_API_KEY")]:
        del env[name]
    return repo, project, home, env, tmp_path


def _seen(tmp_path):
    lines = (tmp_path / "seen.txt").read_text().splitlines()
    return dict(line.split("=", 1) for line in lines)


def _run(command, cwd, env):
    return subprocess.run(
        command, cwd=cwd, env=env, capture_output=True, text=True, timeout=60
    )


def test_fcc_start_starts_gateway_and_runs_claude_in_your_folder(world):
    repo, project, _, env, tmp = world
    done = _run([str(repo / "fcc-start"), "-c"], project, env)
    assert done.returncode == 0, done.stderr
    seen = _seen(tmp)
    assert seen["cwd"] == str(project.resolve())
    assert seen["base"] == "http://127.0.0.1:8082"
    assert seen["token"] == "freecc"
    assert seen["args"] == "-c"
    log = (tmp / "log.txt").read_text()
    assert "uv run uvicorn server:app --host 127.0.0.1 --port 8082" in log
    assert "http://127.0.0.1:8082/fcc" in done.stdout


def test_token_comes_from_the_dotenv_and_is_never_printed(world):
    repo, project, _, env, tmp = world
    (repo / ".env").write_text('GROQ_API_KEY=\nPROXY_AUTH_TOKEN="s3cret-value"\n')
    done = _run([str(repo / "fcc-start")], project, env)
    assert _seen(tmp)["token"] == "s3cret-value"
    assert "s3cret-value" not in done.stdout + done.stderr


def test_gateway_url_is_forced_and_your_token_is_kept(world):
    repo, project, _, env, tmp = world
    env["ANTHROPIC_AUTH_TOKEN"] = "mine:groq/llama"
    env["ANTHROPIC_BASE_URL"] = "https://api.anthropic.com"
    env["ANTHROPIC_API_KEY"] = "sk" + "-ant-should-not-reach-the-gateway"
    done = _run([str(repo / "fcc-start")], project, env)
    seen = _seen(tmp)
    assert seen["token"] == "mine:groq/llama"
    assert seen["base"] == "http://127.0.0.1:8082"
    assert seen["apikey"] == ""
    assert "sk-ant" not in done.stdout + done.stderr


def test_fast_flag_sets_the_speed_options(world):
    repo, project, _, env, tmp = world
    _run([str(repo / "fcc-start"), "--fast", "-c"], project, env)
    seen = _seen(tmp)
    assert seen["nothinking"] == "1"
    assert seen["args"] == "-c"


def test_fcc_start_sends_the_lite_tools_unless_full(world):
    repo, project, _, env, tmp_path = world
    env["FCC_FULL"] = "0"
    _run([str(repo / "fcc-start"), "-p", "hi"], project, env)
    seen = (tmp_path / "seen.txt").read_text()
    assert "--tools Bash,Read,Edit,Write,Glob,Grep --strict-mcp-config" in seen
    _run([str(repo / "fcc-start"), "--full", "-p", "hi"], project, env)
    assert "--tools" not in (tmp_path / "seen.txt").read_text()


def test_missing_tool_is_reported_before_anything_starts(world):
    repo, project, _, env, tmp = world
    (Path(env["PATH"].split(":")[0]) / "claude").unlink()
    env["PATH"] = env["PATH"].split(":")[0] + ":/usr/bin:/bin"
    done = _run(["/bin/bash", str(repo / "fcc-start")], project, env)
    if shutil.which("claude", path="/usr/bin:/bin"):
        pytest.skip("a real claude is on the system path")
    assert done.returncode == 1
    assert "'claude' is not installed" in done.stderr
    assert not (tmp / "log.txt").exists()


def test_install_creates_everything_and_is_repeatable(world):
    repo, _, home, env, tmp = world
    first = _run(["bash", str(repo / "install.sh")], repo, env)
    assert first.returncode == 0, first.stderr
    launcher = home / ".local" / "bin" / "fcc"
    assert launcher.is_file()
    assert os.access(launcher, os.X_OK)
    assert f'exec "{repo}/fcc-start"' in launcher.read_text()
    assert (repo / ".env").read_text() == "GROQ_API_KEY=\n"
    assert stat.S_IMODE((repo / ".env").stat().st_mode) == 0o600
    bashrc = (home / ".bashrc").read_text()
    assert bashrc.count('export PATH="$HOME/.local/bin:$PATH"') == 1
    log = (tmp / "log.txt").read_text()
    assert "uv sync" in log
    assert f"claude plugin marketplace add {repo}/fcc-pack" in log
    assert "claude plugin install fcc-tools@fcc-local" in log

    (repo / ".env").write_text("GROQ_API_KEY=mine\n")
    second = _run(["bash", str(repo / "install.sh")], repo, env)
    assert second.returncode == 0, second.stderr
    assert (repo / ".env").read_text() == "GROQ_API_KEY=mine\n"
    assert (home / ".bashrc").read_text().count("local/bin") == 1
    assert list((home / ".local" / "bin").glob("fcc.bak.*")) == []


def test_install_keeps_an_old_fcc_command_as_a_backup(world):
    repo, _, home, env, _ = world
    old = home / ".local" / "bin" / "fcc"
    old.parent.mkdir(parents=True)
    old.write_text("#!/bin/sh\necho old\n")
    assert _run(["bash", str(repo / "install.sh")], repo, env).returncode == 0
    backups = list(old.parent.glob("fcc.bak.*"))
    assert len(backups) == 1
    assert "echo old" in backups[0].read_text()
    assert str(repo) in old.read_text()


def test_install_names_what_is_missing(world):
    repo, _, _, env, _ = world
    (Path(env["PATH"].split(":")[0]) / "uv").unlink()
    env["PATH"] = env["PATH"].split(":")[0] + ":/usr/bin:/bin"
    if shutil.which("uv", path="/usr/bin:/bin"):
        pytest.skip("a real uv is on the system path")
    done = _run(["/bin/bash", str(repo / "install.sh")], repo, env)
    assert done.returncode == 1
    assert "Missing: uv" in done.stderr


def test_a_running_gateway_is_reused_not_replaced(world):
    repo, project, _, env, tmp = world
    (tmp / "gateway-up").write_text("")
    done = _run([str(repo / "fcc-start")], project, env)
    assert done.returncode == 0, done.stderr
    assert "already running" in done.stdout
    log = (tmp / "log.txt").read_text()
    assert "uvicorn" not in log
    assert "pkill" not in log
    assert _seen(tmp)["cwd"] == str(project.resolve())


def test_restart_replaces_a_running_gateway(world):
    repo, project, _, env, tmp = world
    (tmp / "gateway-up").write_text("")
    done = _run([str(repo / "fcc-start"), "--restart"], project, env)
    assert done.returncode == 0, done.stderr
    log = (tmp / "log.txt").read_text()
    assert "pkill -f uvicorn server:app" in log
    assert "uvicorn server:app" in log


def test_gateway_only_starts_the_gateway_and_never_claude(world):
    repo, project, _, env, tmp = world
    env["FAKE_SLEEP"] = "1"
    done = _run([str(repo / "fcc-start"), "--gateway"], project, env)
    assert done.returncode == 0, done.stderr
    assert "Gateway ready: http://127.0.0.1:8082" in done.stdout
    assert not (tmp / "seen.txt").exists()
    assert "uvicorn server:app" in (tmp / "log.txt").read_text()


def test_gateway_only_does_not_need_claude_installed(world):
    repo, project, _, env, _ = world
    (Path(env["PATH"].split(":")[0]) / "claude").unlink()
    (world[4] / "gateway-up").write_text("")
    done = _run(["/bin/bash", str(repo / "fcc-start"), "--gateway"], project, env)
    assert done.returncode == 0, done.stderr


def test_the_gateway_pid_file_is_removed_when_it_stops(world):
    repo, project, _, env, tmp = world
    env["FAKE_SLEEP"] = "1"
    _run([str(repo / "fcc-start"), "--gateway"], project, env)
    assert not (tmp / "cache" / "fcc" / "gateway.pid").exists()


def test_install_stops_in_termux_itself(world):
    repo, _, _, env, _ = world
    env["TERMUX_VERSION"] = "0.118"
    env["FCC_DEBIAN_FILE"] = "/nonexistent/debian_version"
    done = _run(["bash", str(repo / "install.sh")], repo, env)
    assert done.returncode == 1
    assert "proot-distro login debian" in done.stderr


def test_install_runs_in_debian_inside_termux(world):
    repo, _, _, env, _ = world
    env["TERMUX_VERSION"] = "0.118"
    marker = repo.parent / "debian_version"
    marker.write_text("12\n")
    env["FCC_DEBIAN_FILE"] = str(marker)
    assert _run(["bash", str(repo / "install.sh")], repo, env).returncode == 0


def test_vscode_files_are_valid_and_match_the_script():
    import json

    settings = json.loads((ROOT / ".vscode" / "settings.json").read_text())
    names = {e["name"] for e in settings["claudeCode.environmentVariables"]}
    assert names == {
        "ANTHROPIC_BASE_URL",
        "ANTHROPIC_AUTH_TOKEN",
        "CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY",
    }
    assert settings["claudeCode.disableLoginPrompt"] is True
    assert settings["terminal.integrated.env.linux"]["ANTHROPIC_BASE_URL"].endswith(
        ":8082"
    )
    tasks = json.loads((ROOT / ".vscode" / "tasks.json").read_text())["tasks"]
    first = tasks[0]
    assert first["runOptions"] == {"runOn": "folderOpen"}
    assert first["isBackground"] is True
    start = (ROOT / "fcc-start").read_text()
    for task in tasks:
        command = task["command"]
        if command.startswith("./fcc-start"):
            for flag in command.split()[1:]:
                assert f"{flag})" in start, flag
    assert json.loads((ROOT / ".vscode" / "extensions.json").read_text())


def test_first_run_without_keys_says_what_to_do(world):
    repo, project, _, env, _ = world
    (repo / ".env").write_text("GROQ_API_KEY=\n# GEMINI_API_KEY=abcdefgh12345\n")
    done = _run([str(repo / "fcc-start")], project, env)
    assert "No API keys yet" in done.stdout
    assert "http://127.0.0.1:8082/fcc/secrets" in done.stdout


@pytest.mark.parametrize("where", ["dotenv", "secrets", "environment"])
def test_no_hint_once_a_key_exists(world, where):
    repo, project, home, env, _ = world
    if where == "dotenv":
        (repo / ".env").write_text("GROQ_API_KEY=gsk_abcdefgh12345678\n")
    elif where == "secrets":
        folder = home / ".config" / "fcc"
        folder.mkdir(parents=True)
        (folder / "secrets.env").write_text("GROQ_API_KEY='gsk_abcdefgh12345678'\n")
    else:
        env["GROQ_API_KEY"] = "gsk_abcdefgh12345678"
    done = _run([str(repo / "fcc-start")], project, env)
    assert "No API keys yet" not in done.stdout
    assert "gsk_abcdefgh12345678" not in done.stdout + done.stderr


def test_install_creates_zshrc_for_a_zsh_user_but_not_for_a_bash_user(world):
    repo, _, home, env, _ = world
    bash_user = _run(
        ["bash", str(repo / "install.sh")], repo, {**env, "SHELL": "/bin/bash"}
    )
    assert bash_user.returncode == 0, bash_user.stderr
    assert not (home / ".zshrc").exists()
    zsh_user = _run(
        ["bash", str(repo / "install.sh")], repo, {**env, "SHELL": "/bin/zsh"}
    )
    assert zsh_user.returncode == 0, zsh_user.stderr
    assert (home / ".zshrc").read_text().count(
        'export PATH="$HOME/.local/bin:$PATH"'
    ) == 1


def test_token_line_with_export_and_a_comment(world):
    repo, project, _, env, tmp = world
    shutil.copy(ROOT / "fcc_cli.py", repo / "fcc_cli.py")
    (repo / ".env").write_text("export PROXY_AUTH_TOKEN=abc123 # my token\n")
    done = _run([str(repo / "fcc-start")], project, env)
    assert done.returncode == 0, done.stderr
    assert _seen(tmp)["token"] == "abc123"
