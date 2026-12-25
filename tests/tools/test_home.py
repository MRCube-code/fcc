"""fcc_home.py: agents/commands copied to the user's Claude folder, runtime settings."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2]))
import fcc_home as home

ROOT = Path(__file__).parents[2]


def test_sync_copies_every_agent_and_command_with_the_plugin_path(tmp_path):
    home.sync_items(tmp_path)
    for kind in ("agents", "commands"):
        names = {p.name for p in (home.PLUGIN / kind).glob("*.md")}
        assert names <= {p.name for p in (tmp_path / kind).glob("*.md")}
    text = (tmp_path / "commands" / "verify.md").read_text()
    assert "${CLAUDE_PLUGIN_ROOT}" not in text
    assert home.PLUGIN.as_posix() in text
    assert text.startswith("---\n") and home.MARKER in text
    assert (tmp_path / "commands" / "parallel-build.md").is_file()


def test_sync_never_overwrites_a_file_the_user_wrote(tmp_path):
    (tmp_path / "agents").mkdir()
    mine = tmp_path / "agents" / "scout.md"
    mine.write_text("my own scout")
    result = home.sync_items(tmp_path)
    assert mine.read_text() == "my own scout"
    assert "agents/scout.md" in result["kept"]


def test_sync_removes_only_stale_managed_files(tmp_path):
    home.sync_items(tmp_path)
    stale = tmp_path / "commands" / "old.md"
    stale.write_text(home.MARKER + "\nold")
    user = tmp_path / "commands" / "mine.md"
    user.write_text("mine")
    result = home.sync_items(tmp_path)
    assert not stale.exists() and user.exists()
    assert result["removed"] == ["commands/old.md"]


def test_sync_is_idempotent(tmp_path):
    home.sync_items(tmp_path)
    before = {p: p.read_text() for p in tmp_path.rglob("*.md")}
    home.sync_items(tmp_path)
    assert before == {p: p.read_text() for p in tmp_path.rglob("*.md")}


def test_settings_have_status_line_and_deny_rules_but_no_bypass(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    path = home.write_settings()
    data = json.loads(path.read_text())
    assert data["statusLine"]["type"] == "command"
    assert "statusline.py" in data["statusLine"]["command"]
    assert "Read(~/.config/fcc/**)" in data["permissions"]["deny"]
    assert "bypass" not in json.dumps(data).lower()


def test_prepare_prints_the_settings_path(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "c"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cc"))
    assert home.main(["prepare"]) == 0
    assert Path(capsys.readouterr().out.strip().splitlines()[-1]).is_file()


def test_discovery_is_switched_on_everywhere():
    assert (
        "CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY=1"
        in (ROOT / "fcc-start").read_text()
    )
    vs = json.loads((ROOT / ".vscode" / "settings.json").read_text())
    names = {e["name"]: e["value"] for e in vs["claudeCode.environmentVariables"]}
    assert names["CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY"] == "1"
    for key in ("linux", "osx", "windows"):
        assert (
            vs[f"terminal.integrated.env.{key}"][
                "CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY"
            ]
            == "1"
        )


def test_parallel_build_follows_the_protocol():
    text = (home.PLUGIN / "commands" / "parallel-build.md").read_text()
    for needle in (
        "git status --short",
        "THREE",
        "run_in_background: true",
        "integration-reviewer",
    ):
        assert needle in text


def test_marker_goes_after_the_frontmatter_even_without_a_body(tmp_path):
    for text in (
        "---\nname: x\n---\n",
        "---\nname: x\n---",
        "---\nname: x\n---\nbody\n",
    ):
        source = tmp_path / "a.md"
        source.write_text(text)
        out = home._render(source)
        assert out.startswith("---\nname: x\n---\n")
        assert out.index(home.MARKER) > out.rindex("---")
    source.write_text("plain\n")
    assert home._render(source).startswith(home.MARKER)


def test_one_unwritable_item_does_not_stop_the_rest(tmp_path):
    (tmp_path / "commands" / "verify.md").mkdir(
        parents=True
    )  # a directory where a file belongs
    result = home.sync_items(tmp_path)
    assert result["failed"] == ["commands/verify.md"]
    assert (tmp_path / "commands" / "parallel-build.md").is_file()
    assert (tmp_path / "agents" / "scout.md").is_file()
