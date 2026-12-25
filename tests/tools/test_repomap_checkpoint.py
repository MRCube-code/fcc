"""repomap.py and checkpoint.py (real git in a temp folder), plus their `fcc map|checkpoint` wiring."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
SCRIPTS = ROOT / "fcc-pack" / "fcc-tools" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT))
import checkpoint  # noqa: E402
import repomap  # noqa: E402

import fcc_cli  # noqa: E402


def sh(*args, cwd):
    subprocess.run(args, cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    sh("git", "init", "-q", cwd=tmp_path)
    sh("git", "config", "user.email", "t@t", cwd=tmp_path)
    sh("git", "config", "user.name", "t", cwd=tmp_path)
    (tmp_path / ".gitignore").write_text(".env\n")
    (tmp_path / "app.py").write_text("def start_server(port):\n    return port\n")
    sh("git", "add", "-A", cwd=tmp_path)
    sh("git", "commit", "-qm", "init", cwd=tmp_path)
    monkeypatch.chdir(tmp_path)
    return tmp_path


# ---------- repomap ----------
def make_project(root):
    (root / "core.py").write_text(
        "class Engine:\n    def run(self, speed: int):\n        pass\n\ndef build_engine():\n    return Engine()\n"
    )
    (root / "main.py").write_text("from core import build_engine\nbuild_engine()\n")
    (root / "util.js").write_text(
        "export function slugify(text) {}\nexport const parseDate = (s) => s\nclass Thing {}\n"
    )
    (root / "run.sh").write_text("deploy_site() {\n  echo hi\n}\n")
    (root / "README.md").write_text("# Title\n## Setup\ntext\n")
    (root / "tests").mkdir()
    (root / "tests" / "test_core.py").write_text(
        "from core import build_engine\ndef test_a(): pass\n"
    )
    (root / "node_modules").mkdir()
    (root / "node_modules" / "junk.js").write_text("function junk(){}\n")


def test_map_lists_symbols_and_ranks_used_files_first(tmp_path, capsys):
    make_project(tmp_path)
    assert repomap.main([str(tmp_path)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("core.py [")  # core is imported by main.py
    assert "Engine, build_engine" in out[0]
    assert any(
        line.startswith("util.js") and "slugify" in line and "parseDate" in line
        for line in out
    )
    assert any("deploy_site" in line for line in out)
    assert any(line.startswith("README.md") and "Title" in line for line in out)
    assert not any("junk" in line for line in out)
    assert (
        out.index(next(line for line in out if line.startswith("tests/")))
        == len(out) - 1
    )  # tests last


def test_map_detail_gives_methods_and_signatures(tmp_path, capsys):
    make_project(tmp_path)
    assert repomap.main([str(tmp_path), "--detail", "core.py"]) == 0
    out = capsys.readouterr().out
    assert "  class Engine" in out and "    def run(self, speed: int)" in out
    assert (
        sum(line.startswith("core.py") for line in out.splitlines()) == 1
    )  # not repeated in the summary


def test_map_budget_cuts_the_list_and_says_so(tmp_path, capsys):
    for i in range(80):
        (tmp_path / f"mod{i}.py").write_text(f"def function_number_{i}(): pass\n")
    assert repomap.main([str(tmp_path), "--max-tokens", "100"]) == 0
    out = capsys.readouterr().out
    assert len(out) < 700 and "more file(s) not shown" in out


def test_map_survives_files_that_do_not_parse(tmp_path, capsys):
    (tmp_path / "new.py").write_text(
        "def ok(a):\n    try:\n        pass\n    except A, B:\n        pass\n"
    )
    (tmp_path / "bad.py").write_text("def broken(:\n")
    assert repomap.main([str(tmp_path), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert any(s[2] == "ok" for s in data["new.py"]["symbols"])


@pytest.mark.parametrize(
    "args",
    [
        ["--max-tokens"],
        ["--max-tokens", "x"],
        ["--max-tokens", "5"],
        ["--detail"],
        ["/no/such/folder"],
    ],
)
def test_map_bad_arguments(args, capsys):
    assert repomap.main(args) == 2


def test_map_empty_folder(tmp_path, capsys):
    assert repomap.main([str(tmp_path)]) == 0
    assert "no source files found" in capsys.readouterr().out


# ---------- checkpoint ----------
def test_save_list_and_untracked_files_are_captured(repo, capsys):
    (repo / "new.txt").write_text("untracked")
    (repo / ".env").write_text("SECRET=1")  # ignored: must not be captured
    name = checkpoint.save(str(repo), "before risky change")
    tree = checkpoint.git(["ls-tree", "-r", "--name-only", checkpoint.PREFIX + name])
    assert "new.txt" in tree and "app.py" in tree and ".env" not in tree.split()
    assert checkpoint.main(["list"]) == 0
    assert "before-risky-change" in capsys.readouterr().out


def test_save_does_not_touch_index_branch_or_files(repo):
    (repo / "app.py").write_text("changed\n")
    (repo / "new.txt").write_text("x")
    before = subprocess.run(
        ["git", "status", "--porcelain"], capture_output=True, text=True
    ).stdout
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True
    ).stdout
    checkpoint.save(str(repo), "x")
    assert (
        subprocess.run(
            ["git", "status", "--porcelain"], capture_output=True, text=True
        ).stdout
        == before
    )
    assert (
        subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True
        ).stdout
        == head
    )
    assert (
        subprocess.run(["git", "stash", "list"], capture_output=True, text=True).stdout
        == ""
    )


def test_restore_requires_yes_and_keeps_new_files(repo, capsys):
    (repo / "app.py").write_text("version one\n")
    checkpoint.main(["save", "v1"])
    capsys.readouterr()
    (repo / "app.py").write_text("version two\n")
    (repo / "later.txt").write_text("made after")
    assert checkpoint.main(["restore", "latest"]) == 1  # no --yes: refuses
    assert (repo / "app.py").read_text() == "version two\n"
    assert checkpoint.main(["restore", "latest", "--yes"]) == 0
    out = capsys.readouterr().out
    assert (repo / "app.py").read_text() == "version one\n"
    assert (
        repo / "later.txt"
    ).exists() and "later.txt" in out  # never deleted, but reported
    # the state before the restore was saved, so the restore itself can be undone
    assert checkpoint.main(["restore", "before-restore", "--yes"]) == 0
    assert (repo / "app.py").read_text() == "version two\n"


def test_diff_reports_changes_since_checkpoint(repo, capsys):
    checkpoint.main(["save", "base"])
    capsys.readouterr()
    assert checkpoint.main(["diff"]) == 0
    assert "no changes since" in capsys.readouterr().out
    (repo / "app.py").write_text("def other(): pass\n")
    assert checkpoint.main(["diff"]) == 0
    assert "app.py" in capsys.readouterr().out


def test_names_are_unique_and_ambiguous_names_refused(repo, capsys):
    checkpoint.save(str(repo), "same")
    checkpoint.save(str(repo), "same")
    names = [n for n, _, _ in checkpoint.names()]
    assert len(names) == len(set(names)) == 2
    assert checkpoint.main(["restore", "same", "--yes"]) == 1
    assert "match" in capsys.readouterr().err


def test_errors_outside_git_and_without_checkpoints(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    assert checkpoint.main(["list"]) == 1
    assert "not inside a git repository" in capsys.readouterr().err


def test_empty_repo_without_commits_still_checkpoints(tmp_path, monkeypatch):
    sh("git", "init", "-q", cwd=tmp_path)
    (tmp_path / "a.txt").write_text("hi")
    monkeypatch.chdir(tmp_path)
    assert checkpoint.main(["save", "first"]) == 0


def test_unknown_subcommand_and_missing_restore_name(repo, capsys):
    assert checkpoint.main(["bogus"]) == 2
    assert checkpoint.main(["restore"]) == 1


# ---------- fcc map / fcc checkpoint ----------
def test_fcc_cli_routes_map_and_checkpoint(tmp_path):
    make_project(tmp_path)
    out = subprocess.run(
        [sys.executable, str(ROOT / "fcc_cli.py"), "map", str(tmp_path)],
        capture_output=True,
        text=True,
    )
    assert out.returncode == 0 and "core.py" in out.stdout
    assert {"map", "checkpoint"} <= set(fcc_cli.LOCAL)
    assert "map|checkpoint" in (ROOT / "fcc-start").read_text()


def test_new_commands_exist():
    for name in ("map", "checkpoint", "commit-msg"):
        text = (ROOT / "fcc-pack" / "fcc-tools" / "commands" / f"{name}.md").read_text()
        assert text.startswith("---\ndescription: ")
