"""get.sh, run for real with stand-in git / curl / uv / claude / apt-get programs."""

import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")

SYSTEM_TOOLS = ("bash", "sh", "env", "uname", "id", "ls", "mkdir", "cp", "cat", "git")
REPO_INSTALL = '#!/bin/sh\necho "INSTALL RAN in $PWD" >> "$FAKE_LOG"\n'
STUB = '#!/bin/sh\necho "{name} $*" >> "$FAKE_LOG"\n'
CURL = """#!/bin/sh
echo "curl $*" >> "$FAKE_LOG"
for last; do :; done
case "$last" in
  *astral.sh*) name=uv ;;
  *claude.ai*) name=claude ;;
  *) exit 0 ;;
esac
printf '#!/bin/sh\\nmkdir -p "$HOME/.local/bin"\\ncp "%s/%s" "$HOME/.local/bin/%s"\\n' \\
  "$FAKE_STUBS" "$name" "$name"
"""
APT = """#!/bin/sh
echo "apt-get $*" >> "$FAKE_LOG"
if [ "$1" = install ]; then
  for pkg; do
    if [ "$pkg" = git ]; then cp "$FAKE_REALGIT" "$FAKE_BIN/git"; fi
  done
fi
"""


def _script(path: Path, body: str) -> None:
    # never write through a symlink: the shared tools in the test PATH point at real programs
    path.unlink(missing_ok=True)
    path.write_text(body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        env={
            **os.environ,
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.com",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.com",
        },
    )


class World:
    def __init__(self, tmp_path: Path):
        self.tmp = tmp_path
        self.bin = tmp_path / "bin"
        self.stubs = tmp_path / "stubs"
        self.home = tmp_path / "home"
        for folder in (self.bin, self.stubs, self.home):
            folder.mkdir()
        for tool in SYSTEM_TOOLS:
            found = shutil.which(tool)
            if tool == "git" and Path("/usr/bin/git").exists():
                found = "/usr/bin/git"
            if found:
                (self.bin / tool).symlink_to(found)
        self.realgit = str((self.bin / "git").resolve())
        for name in ("uv", "claude"):
            _script(self.stubs / name, STUB.format(name=name))
        _script(self.stubs / "curl", CURL)
        self.repo = tmp_path / "upstream"
        self.repo.mkdir()
        _script(self.repo / "install.sh", REPO_INSTALL)
        _git(self.repo, "init", "-q", "-b", "main")
        _git(self.repo, "add", ".")
        _git(self.repo, "commit", "-q", "-m", "x")
        self.log = tmp_path / "log.txt"
        self.target = tmp_path / "fcc"

    def have(self, *names: str) -> None:
        for name in names:
            _script(self.bin / name, STUB.format(name=name))

    def have_curl(self) -> None:
        shutil.copy(self.stubs / "curl", self.bin / "curl")

    def run(self, *args: str, **extra: str):
        env = {
            "PATH": str(self.bin),
            "HOME": str(self.home),
            "FAKE_LOG": str(self.log),
            "FAKE_STUBS": str(self.stubs),
            "FAKE_BIN": str(self.bin),
            "FAKE_REALGIT": self.realgit,
            "FCC_REPO": str(self.repo),
            "FCC_DIR": str(self.target),
            **extra,
        }
        # no controlling terminal, so the script cannot prompt
        return subprocess.run(
            [str(self.bin / "bash"), str(ROOT / "get.sh"), *args],
            env=env,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
            timeout=60,
        )

    def calls(self) -> str:
        return self.log.read_text() if self.log.exists() else ""


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def test_check_with_everything_installed(world):
    world.have("curl", "uv", "claude")
    result = world.run("--check")
    assert result.returncode == 0
    assert "Everything needed is installed." in result.stdout
    assert "MISSING" not in result.stdout
    assert "Python 3.14" in result.stdout


def test_check_lists_what_is_missing_and_changes_nothing(world):
    world.have("curl", "uv")
    result = world.run("--check")
    assert result.returncode == 1
    assert "claude" in result.stdout.split("MISSING")[1]
    assert "Missing: claude" in result.stdout
    assert world.calls() == ""
    assert not world.target.exists()


def test_without_yes_and_without_a_terminal_nothing_is_installed(world):
    world.have("curl", "uv")
    result = world.run()
    assert result.returncode == 1
    assert "--yes" in result.stderr
    assert "curl" not in world.calls()
    assert not world.target.exists()


def test_yes_installs_missing_programs_downloads_and_runs_install_sh(world):
    world.have_curl()
    result = world.run("--yes")
    assert result.returncode == 0, result.stderr
    calls = world.calls()
    assert "astral.sh/uv/install.sh" in calls
    assert "claude.ai/install.sh" in calls
    assert (world.home / ".local/bin/uv").exists()
    assert (world.home / ".local/bin/claude").exists()
    assert f"INSTALL RAN in {world.target}" in calls
    assert (world.target / ".git").is_dir()
    assert "NEW terminal" in result.stdout


def test_missing_git_is_installed_with_apt_as_root(world):
    if os.geteuid() != 0:
        pytest.skip("the apt path needs root or sudo")
    world.have("uv", "claude")
    world.have_curl()
    _script(world.bin / "apt-get", APT)
    (world.bin / "git").unlink()
    result = world.run("--yes")
    assert result.returncode == 0, result.stderr
    assert "apt-get install -y git" in world.calls()


def test_existing_checkout_is_updated_but_local_changes_are_left_alone(world):
    world.have("curl", "uv", "claude")
    assert world.run("--yes").returncode == 0
    (world.repo / "new.txt").write_text("new")
    _git(world.repo, "add", ".")
    _git(world.repo, "commit", "-q", "-m", "more")
    assert world.run("--yes").returncode == 0
    assert (world.target / "new.txt").exists()

    (world.target / "mine.txt").write_text("keep me")
    (world.repo / "newer.txt").write_text("newer")
    _git(world.repo, "add", ".")
    _git(world.repo, "commit", "-q", "-m", "even more")
    result = world.run("--yes")
    assert result.returncode == 0
    assert "changes of yours" in result.stdout
    assert not (world.target / "newer.txt").exists()
    assert (world.target / "mine.txt").read_text() == "keep me"


def test_a_non_empty_folder_that_is_not_a_checkout_is_never_touched(world):
    world.have("curl", "uv", "claude")
    world.target.mkdir()
    (world.target / "notes.txt").write_text("mine")
    result = world.run("--yes")
    assert result.returncode == 1
    assert "--dir" in result.stderr
    assert sorted(p.name for p in world.target.iterdir()) == ["notes.txt"]


def test_termux_itself_is_pointed_at_debian(world):
    result = world.run(
        "--check", TERMUX_VERSION="0.118", FCC_DEBIAN_FILE="/nonexistent"
    )
    assert result.returncode == 1
    assert "proot-distro login debian" in result.stderr


def test_unknown_option_is_refused(world):
    result = world.run("--nope")
    assert result.returncode == 2


def test_windows_is_pointed_at_install_cmd(world):
    _script(world.bin / "uname", "#!/bin/sh\necho MINGW64_NT-10.0\n")
    result = world.run("--check")
    assert result.returncode == 1
    assert "install.cmd" in result.stderr
    assert "winget install Anthropic.ClaudeCode" in result.stderr
