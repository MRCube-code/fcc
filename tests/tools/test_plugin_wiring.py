"""The fcc-tools plugin files reference scripts that exist and parse as the plugin expects."""

import json
import re
from pathlib import Path

PLUGIN = Path(__file__).parents[2] / "fcc-pack" / "fcc-tools"


def _script_names(text):
    return set(re.findall(r"scripts/([\w.-]+\.py)", text))


def test_hooks_reference_existing_scripts_with_quoted_root():
    hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text())["hooks"]
    assert set(hooks) == {"PostToolUse", "Stop"}
    for groups in hooks.values():
        for group in groups:
            for hook in group["hooks"]:
                command = hook["command"]
                assert '"${CLAUDE_PLUGIN_ROOT}/' in command
                for name in _script_names(command):
                    assert (PLUGIN / "scripts" / name).is_file()


def test_commands_and_skills_reference_existing_scripts():
    files = [*PLUGIN.glob("commands/*.md"), *PLUGIN.glob("skills/*/*.md")]
    names = set()
    for file in files:
        names |= _script_names(file.read_text())
    assert {"shot.py", "verify.py"} <= names
    for name in names:
        assert (PLUGIN / "scripts" / name).is_file(), name


def test_scout_agent_is_read_only_and_cheap():
    text = (PLUGIN / "agents" / "scout.md").read_text()
    front = text.split("---")[1]
    assert "model: haiku" in front
    assert "tools: Read, Grep, Glob" in front
    for forbidden in ("Edit", "Write", "Bash"):
        assert forbidden not in front


def test_every_skill_has_name_and_description():
    for file in PLUGIN.glob("skills/*/SKILL.md"):
        front = file.read_text().split("---")[1]
        assert f"name: {file.parent.name}" in front
        assert "description:" in front
