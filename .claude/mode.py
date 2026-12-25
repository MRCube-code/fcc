#!/usr/bin/env python3
"""Permission levels for Claude Code, switchable with /mode (no Shift+Tab needed).

    mode.py                      show the current level and what each level does
    mode.py LEVEL                switch to easy, normal, medium or auto
    mode.py dangerous yes        everything runs without asking (never survives `fcc`)
    mode.py reset-danger         back to normal if the level is dangerous (used by fcc-start)

Levels only change the permission rules in .claude/settings.local.json. The secret
and deny rules in .claude/settings.json are never touched, so keys stay protected at
every level. The first run moves the allow/ask lists out of .claude/settings.json
(backup: settings.json.pre-mode) so that this script owns them.
"""

import json
import os
import sys
from pathlib import Path

PROJECT = Path(".claude/settings.json")
LOCAL = Path(".claude/settings.local.json")
STATE = Path(".claude/fcc-mode.json")

MODE_RULE = "Bash(*mode.py*)"  # always asks, so the model cannot raise its own level
GUARD_DENY = [
    "Edit(./.claude/settings*.json)",
    "Write(./.claude/settings*.json)",
    "Edit(./.claude/fcc-mode.json)",
    "Write(./.claude/fcc-mode.json)",
    "Edit(./.claude/mode.py)",
    "Write(./.claude/mode.py)",
]

READ_ONLY = [
    "ls *",
    "cat *",
    "grep *",
    "find *",
    "head *",
    "tail *",
    "wc *",
    "pwd",
    "git status *",
    "git diff *",
    "git log *",
    "git show *",
    "git branch *",
]
PROJECT_WORK = [
    "uv sync *",
    "uv add *",
    "uv run pytest *",
    "uv run ruff *",
    "uv run ty *",
    "pytest *",
    "npm install *",
    "npm test *",
    "npm run *",
    "git add *",
    "git commit *",
    "git switch -c *",
    "git cherry-pick *",
    "git worktree list *",
    "python3 *scripts/phone.py doctor*",
    "python3 *scripts/phone.py status*",
    "python3 *scripts/usage.py*",
    "python3 *scripts/search.py *",
    "python3 *scripts/read.py *",
]
COMMON = [
    "python3 *",
    "python *",
    "uv run *",
    "cd *",
    "mkdir *",
    "touch *",
    "cp *",
    "mv *",
    "echo *",
    "sed -n *",
    "node *",
    "npx *",
    "git switch *",
    "git worktree *",
]
BROAD = ["git *", "npm *", "uv *", "curl *", "wget *"]
RISKY = [
    "sudo *",
    "apt *",
    "apt-get *",
    "pip install *",
    "npm publish *",
    "git push *",
    "git reset *",
    "git clean *",
    "git stash *",
    "rm *",
    "curl *",
    "wget *",
    "scp *",
    "ssh *",
    "python3 *scripts/phone.py *",
    "adb *",
    "termux-*",
]
ALL_TOOLS = [
    "Bash",
    "Edit",
    "Write",
    "WebFetch",
    "mcp__plugin_github_github",
    "mcp__plugin_fcc-github_github",
    "mcp__github",
]


def _bash(rules):
    return [f"Bash({rule})" for rule in rules]


# level -> (defaultMode, allow rules, ask rules, one line for the table)
LEVELS = {
    "easy": (
        "default",
        _bash(READ_ONLY),
        _bash(RISKY),
        "asks before every edit and almost every command; only reading is automatic",
    ),
    "normal": (
        "acceptEdits",
        _bash(PROJECT_WORK + READ_ONLY),
        _bash(RISKY),
        "edits and project commands (tests, lint, git add/commit) run alone",
    ),
    "medium": (
        "acceptEdits",
        _bash(PROJECT_WORK + READ_ONLY + COMMON),
        _bash(RISKY),
        "normal plus python, uv run, file copy/move, node and similar",
    ),
    "auto": (
        "acceptEdits",
        _bash(PROJECT_WORK + READ_ONLY + COMMON + BROAD),
        [
            rule
            for rule in _bash(RISKY)
            if rule not in _bash(["curl *", "wget *", "git stash *"])
        ],
        "also git, npm, uv, curl; still asks for sudo, apt, pip install, git push, rm, ssh, adb",
    ),
    "dangerous": (
        "acceptEdits",
        ALL_TOOLS,
        [],
        "everything runs without asking; secret deny rules still apply",
    ),
}
ORDER = ["easy", "normal", "medium", "auto", "dangerous"]


def load(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise SystemExit(
            f"{path} is not valid JSON ({error}); nothing was changed"
        ) from error
    if not isinstance(data, dict):
        raise SystemExit(f"{path} is not a JSON object; nothing was changed")
    return data


def section(data: dict, path: Path) -> dict:
    """data["permissions"] as an object whose allow/ask/deny entries are lists, else stop."""
    permissions = data.setdefault("permissions", {})
    if not isinstance(permissions, dict):
        raise SystemExit(f'{path}: "permissions" is not an object; nothing was changed')
    for key in ("allow", "ask", "deny"):
        if not isinstance(permissions.get(key, []), list):
            raise SystemExit(
                f'{path}: "permissions.{key}" is not a list; nothing was changed'
            )
    return permissions


def save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _backup(path: Path, suffix: str) -> None:
    backup = path.with_name(path.name + suffix)
    if path.is_file() and not backup.exists():
        backup.write_bytes(path.read_bytes())


def _unique(items):
    return list(dict.fromkeys(items))


def migrate(state: dict) -> dict:
    """Move the allow/ask lists out of the project file once; keep unknown entries."""
    if state.get("migrated"):
        return state
    project = load(PROJECT)
    permissions = section(project, PROJECT)
    known = set()
    for _, allow, ask, _ in LEVELS.values():
        known.update(allow, ask)
    state["extra_allow"] = [r for r in permissions.pop("allow", []) if r not in known]
    state["extra_ask"] = [r for r in permissions.pop("ask", []) if r not in known]
    permissions["deny"] = _unique([*permissions.get("deny", []), *GUARD_DENY])
    if PROJECT.is_file():
        _backup(PROJECT, ".pre-mode")
    save(PROJECT, project)
    state["migrated"] = True
    return state


def apply(level: str) -> None:
    state = migrate(load(STATE))
    default_mode, allow, ask, _ = LEVELS[level]
    local = load(LOCAL)
    _backup(LOCAL, ".pre-mode")
    permissions = section(local, LOCAL)
    old = state.get("owned", {})
    for key in ("allow", "ask"):
        kept = [r for r in permissions.get(key, []) if r not in old.get(key, [])]
        permissions[key] = kept
    extra_allow = [] if level == "easy" else state.get("extra_allow", [])
    extra_ask = [] if level == "dangerous" else state.get("extra_ask", [])
    new_allow = _unique([*allow, *extra_allow])
    new_ask = _unique([*ask, *extra_ask, MODE_RULE])
    permissions["allow"] = _unique([*permissions["allow"], *new_allow])
    permissions["ask"] = _unique([*permissions["ask"], *new_ask])
    permissions["defaultMode"] = default_mode
    state["owned"] = {"allow": new_allow, "ask": new_ask}
    state["level"] = level
    save(LOCAL, local)
    save(STATE, state)


def table(current: str) -> str:
    lines = [f"Current level: {current}", ""]
    for name in ORDER:
        marker = "*" if name == current else " "
        lines.append(f"{marker} {name:<9} {LEVELS[name][3]}")
    lines += [
        "",
        "Switch with: /mode easy | normal | medium | auto | dangerous yes",
        "The mode.py rule always asks, so the model cannot raise its own level.",
    ]
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    state = load(STATE)
    current = state.get("level", "normal")
    args = [a.lower() for a in argv]
    if not args or args[0] in ("status", "list"):
        print(table(current))
        return 0
    if args[0] == "reset-danger":
        if current == "dangerous":
            apply("normal")
            print("Level reset to normal (dangerous never survives a restart).")
        return 0
    level = args[0]
    if level not in LEVELS:
        print(f"Unknown level '{argv[0]}'.\n\n{table(current)}")
        return 1
    if level == "dangerous" and args[1:2] != ["yes"]:
        print(
            "DANGEROUS lets the model run ANY command and edit ANY file without asking,\n"
            "including deleting files and pushing code. Secret deny rules still apply.\n"
            "It resets to normal the next time you start with fcc.\n"
            "To turn it on, type exactly: /mode dangerous yes"
        )
        return 1
    apply(level)
    print(f"Level set to {level}: {LEVELS[level][3]}.")
    print(
        "If the next action still asks the old way, close Claude and start fcc again."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
