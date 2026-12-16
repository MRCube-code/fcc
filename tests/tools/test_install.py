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
  run) exec sleep 30 ;;
esac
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
    _script(bin_dir / "curl", "#!/bin/sh\nexit 0\n")
    _script(bin_dir / "pkill", "#!/bin/sh\nexit 0\n")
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
    }
    for name in (
        "ANTHROPIC_BASE_URL",
        "ANTHROPIC_AUTH_TOKEN",
        "PROXY_AUTH_TOKEN",
        "CLAUDE_CODE_DISABLE_THINKING",
    ):
        env.pop(name, None)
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


def test_existing_environment_wins(world):
    repo, project, _, env, tmp = world
    env["ANTHROPIC_AUTH_TOKEN"] = "mine:groq/llama"
    env["ANTHROPIC_BASE_URL"] = "http://localhost:9999"
    _run([str(repo / "fcc-start")], project, env)
    seen = _seen(tmp)
    assert seen["token"] == "mine:groq/llama"
    assert seen["base"] == "http://localhost:9999"


def test_fast_flag_sets_the_speed_options(world):
    repo, project, _, env, tmp = world
    _run([str(repo / "fcc-start"), "--fast", "-c"], project, env)
    seen = _seen(tmp)
    assert seen["nothinking"] == "1"
    assert seen["args"] == "-c"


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
