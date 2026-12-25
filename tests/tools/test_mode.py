import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / ".claude" / "mode.py"


def _load():
    spec = importlib.util.spec_from_file_location("fcc_mode", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def mode(tmp_path, monkeypatch):
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "settings.json").write_text(
        json.dumps(
            {
                "env": {"A": "1"},
                "permissions": {
                    "defaultMode": "acceptEdits",
                    "allow": ["Bash(uv sync *)", "Bash(my-own-tool *)"],
                    "ask": ["Bash(rm *)", "Bash(my-risky *)"],
                    "deny": ["Read(./.env)"],
                },
            }
        )
    )
    monkeypatch.chdir(tmp_path)
    return _load()


def _local(tmp_path) -> dict:
    return json.loads((tmp_path / ".claude" / "settings.local.json").read_text())


def _project(tmp_path) -> dict:
    return json.loads((tmp_path / ".claude" / "settings.json").read_text())


def test_first_run_moves_lists_out_of_the_project_file_and_backs_it_up(mode, tmp_path):
    assert mode.main(["normal"]) == 0
    project = _project(tmp_path)
    assert "allow" not in project["permissions"]
    assert "ask" not in project["permissions"]
    assert "Read(./.env)" in project["permissions"]["deny"]
    assert "Edit(./.claude/settings*.json)" in project["permissions"]["deny"]
    assert project["env"] == {"A": "1"}
    assert (tmp_path / ".claude" / "settings.json.pre-mode").is_file()


def test_the_users_own_rules_are_kept(mode, tmp_path):
    mode.main(["normal"])
    permissions = _local(tmp_path)["permissions"]
    assert "Bash(my-own-tool *)" in permissions["allow"]
    assert "Bash(my-risky *)" in permissions["ask"]


def test_each_level_sets_a_mode_and_the_mode_script_always_asks(mode, tmp_path):
    for level in mode.ORDER:
        argv = [level, "yes"] if level == "dangerous" else [level]
        assert mode.main(argv) == 0
        permissions = _local(tmp_path)["permissions"]
        assert mode.MODE_RULE in permissions["ask"]
        assert permissions["defaultMode"] == mode.LEVELS[level][0]


def test_easy_asks_for_edits_and_drops_project_commands(mode, tmp_path):
    mode.main(["easy"])
    permissions = _local(tmp_path)["permissions"]
    assert permissions["defaultMode"] == "default"
    assert "Bash(uv run pytest *)" not in permissions["allow"]
    assert "Bash(ls *)" in permissions["allow"]
    assert "Bash(my-own-tool *)" not in permissions["allow"]


def test_levels_grow_in_what_they_allow(mode, tmp_path):
    sizes = []
    for level in ("easy", "normal", "medium", "auto"):
        mode.main([level])
        sizes.append(len(_local(tmp_path)["permissions"]["allow"]))
    assert sizes == sorted(sizes)
    assert len(set(sizes)) == len(sizes)


def test_switching_removes_the_previous_levels_rules_only(mode, tmp_path):
    local = tmp_path / ".claude" / "settings.local.json"
    local.write_text(json.dumps({"permissions": {"allow": ["Bash(mine *)"]}}))
    mode.main(["auto"])
    mode.main(["easy"])
    allow = _local(tmp_path)["permissions"]["allow"]
    assert "Bash(mine *)" in allow
    assert "Bash(git *)" not in allow


def test_auto_still_asks_for_risky_commands(mode, tmp_path):
    mode.main(["auto"])
    ask = _local(tmp_path)["permissions"]["ask"]
    for risky in ("Bash(sudo *)", "Bash(git push *)", "Bash(rm *)", "Bash(adb *)"):
        assert risky in ask


def test_dangerous_needs_yes_and_changes_nothing_without_it(mode, tmp_path, capsys):
    mode.main(["normal"])
    before = _local(tmp_path)
    assert mode.main(["dangerous"]) == 1
    assert "/mode dangerous yes" in capsys.readouterr().out
    assert _local(tmp_path) == before


def test_dangerous_allows_everything_but_keeps_secret_rules(mode, tmp_path):
    mode.main(["dangerous", "yes"])
    permissions = _local(tmp_path)["permissions"]
    assert "Bash" in permissions["allow"]
    assert permissions["ask"] == [mode.MODE_RULE]
    assert "Read(./.env)" in _project(tmp_path)["permissions"]["deny"]


def test_dangerous_does_not_survive_reset(mode, tmp_path):
    mode.main(["dangerous", "yes"])
    assert mode.main(["reset-danger"]) == 0
    assert "Bash" not in _local(tmp_path)["permissions"]["allow"]
    assert (
        json.loads((tmp_path / ".claude" / "fcc-mode.json").read_text())["level"]
        == "normal"
    )


def test_reset_leaves_other_levels_alone(mode, tmp_path):
    mode.main(["auto"])
    mode.main(["reset-danger"])
    assert (
        json.loads((tmp_path / ".claude" / "fcc-mode.json").read_text())["level"]
        == "auto"
    )


def test_status_and_unknown_level(mode, capsys):
    assert mode.main([]) == 0
    assert "Current level: normal" in capsys.readouterr().out
    assert mode.main(["turbo"]) == 1
    assert "Unknown level" in capsys.readouterr().out


def test_invalid_json_is_never_overwritten(mode, tmp_path):
    local = tmp_path / ".claude" / "settings.local.json"
    local.write_text("{not json")
    with pytest.raises(SystemExit):
        mode.main(["auto"])
    assert local.read_text() == "{not json"


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ({"permissions": "oops"}, '"permissions" is not an object'),
        ({"permissions": {"allow": "Bash(ls)"}}, '"permissions.allow" is not a list'),
        ({"permissions": {"deny": 5}}, '"permissions.deny" is not a list'),
    ],
)
def test_malformed_permissions_stop_cleanly_and_change_nothing(
    mode, tmp_path, body, message
):
    path = tmp_path / ".claude" / "settings.json"
    path.write_text(json.dumps(body))
    with pytest.raises(SystemExit) as stop:
        mode.apply("easy")
    assert message in str(stop.value)
    assert json.loads(path.read_text()) == body
    assert not (tmp_path / ".claude" / "settings.local.json").exists()
