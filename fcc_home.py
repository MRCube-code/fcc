#!/usr/bin/env python3
"""Make the fcc agents, commands, status line and safety rules work in EVERY folder.

Claude Code only sees a project's own `.claude/` folder, and plugin items carry a
`fcc-tools:` prefix. `python3 fcc_home.py prepare` (run by fcc / fcc-start / the launcher):

* copies the fcc agents and slash commands into the user-level Claude folder
  (`$CLAUDE_CONFIG_DIR` or `~/.claude`) so `/parallel-build`, `/bughunt`, ... and the
  agents work everywhere. Copies carry a marker; a file you wrote yourself is never touched.
* writes a settings file (status line + deny rules for fcc's key files) and prints its path
  for `claude --settings`. It never enables bypassPermissions.

Standard library only, and parses on Python 3.9+ so any `python3` can run it.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

from fcc_cli import env_value

REPO = Path(__file__).resolve().parent
PLUGIN = REPO / "fcc-pack" / "fcc-tools"
MARKER = "<!-- fcc-managed: copied from the fcc repo, edits are overwritten -->"
KINDS = ("agents", "commands")


def config_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "fcc"


def _render(source: Path) -> str:
    text = source.read_text(encoding="utf-8").replace(
        "${CLAUDE_PLUGIN_ROOT}", PLUGIN.as_posix()
    )
    match = re.match(r"---\r?\n.*?\r?\n---[ \t]*(\r?\n|$)", text, re.S)
    if match:
        end = match.end()
        glue = "" if text[:end].endswith("\n") else "\n"
        return text[:end] + glue + MARKER + "\n" + text[end:]
    return MARKER + "\n" + text


def sync_items(target: Path | None = None) -> dict[str, list[str]]:
    """Copy agents and commands. Returns {"written", "kept", "removed", "failed"} lists."""
    root = target or config_dir()
    result: dict[str, list[str]] = {
        "written": [],
        "kept": [],
        "removed": [],
        "failed": [],
    }
    for kind in KINDS:
        folder = root / kind
        wanted = {p.name: p for p in sorted((PLUGIN / kind).glob("*.md"))}
        folder.mkdir(parents=True, exist_ok=True)
        for name, source in wanted.items():
            dest = folder / name
            label = f"{kind}/{name}"
            try:
                if dest.exists() and MARKER not in dest.read_text(
                    encoding="utf-8", errors="ignore"
                ):
                    result["kept"].append(label)
                    continue
                content = _render(source)
                if not dest.exists() or dest.read_text(encoding="utf-8") != content:
                    dest.write_text(content, encoding="utf-8")
                result["written"].append(label)
            except OSError:
                result["failed"].append(label)  # one bad file must not stop the rest
        for old in folder.glob("*.md"):
            try:
                if old.name not in wanted and MARKER in old.read_text(
                    encoding="utf-8", errors="ignore"
                ):
                    old.unlink()
                    result["removed"].append(f"{kind}/{old.name}")
            except OSError:
                result["failed"].append(f"{kind}/{old.name}")
    return result


TIERS = ("OPUS", "FABLE", "SONNET", "HAIKU")


def _read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except Exception:  # unreadable or not UTF-8
        return values
    for line in lines:
        match = re.match(r"\s*(?:export\s+)?(MODEL\w*)\s*=\s*(.*)", line)
        if match:
            values[match.group(1)] = env_value(match.group(2))
    return values


def configured_models() -> dict[str, str]:
    """MODEL* values with the gateway's precedence: environment, models.env, .env."""
    models_env = os.environ.get("FCC_MODELS_FILE") or Path.home().joinpath(
        ".config", "fcc", "models.env"
    )
    values = _read_env_file(REPO / ".env")
    values.update(_read_env_file(Path(models_env).expanduser()))
    values.update({k: v for k, v in os.environ.items() if k.startswith("MODEL")})
    return values


def _user_settings() -> dict:
    try:
        data = json.loads((config_dir() / "settings.json").read_text(encoding="utf-8"))
    except Exception:  # missing or not JSON
        return {}
    return data if isinstance(data, dict) else {}


def _is_auto(value: object) -> bool:
    """A leftover `auto` model name from another router: nothing here serves it."""
    return isinstance(value, str) and value.lower().replace("[1m]", "") == "auto"


def model_settings() -> dict:
    """Keep /model's Opus/Fable/Sonnet/Haiku rows named and routed by fcc's tiers.

    Claude Code renames those rows from ANTHROPIC_DEFAULT_*_MODEL, which another tool may
    have left as `auto` in the user's settings or shell. --settings outranks both.
    """
    models = configured_models()
    user = _user_settings()
    user_env = user.get("env") if isinstance(user.get("env"), dict) else {}
    env: dict[str, str] = {}
    for tier in TIERS:
        chain = models.get("MODEL_" + tier) or models.get("MODEL") or ""
        first = chain.split(",")[0].strip()
        name = f"ANTHROPIC_DEFAULT_{tier}_MODEL"
        env[name] = "fcc-" + tier.lower()
        env[name + "_NAME"] = tier.title()
        env[name + "_DESCRIPTION"] = "fcc: " + (first.rsplit("/", 1)[-1] or "default")
    # Free models have far smaller windows than the 1M Claude Code would assume.
    for name, value in (
        ("CLAUDE_CODE_DISABLE_1M_CONTEXT", "1"),
        ("CLAUDE_CODE_MAX_CONTEXT_TOKENS", "128000"),
    ):
        env[name] = str(os.environ.get(name) or user_env.get(name) or value)
    for name in ("ANTHROPIC_MODEL", "CLAUDE_CODE_SUBAGENT_MODEL"):
        if _is_auto(user_env.get(name)) or _is_auto(os.environ.get(name)):
            env[name] = "sonnet"
    settings: dict = {"env": env}
    if _is_auto(user.get("model")):
        settings["model"] = "sonnet"
    return settings


def runtime_settings() -> dict:
    status = REPO / ".claude" / "statusline.py"
    settings: dict = {
        **model_settings(),
        "permissions": {
            "deny": [
                "Read(~/.config/fcc/**)",
                "Edit(~/.config/fcc/**)",
                "Write(~/.config/fcc/**)",
            ]
        },
    }
    if status.is_file():
        command = '"{}" "{}"'.format(sys.executable or "python3", status.as_posix())
        settings["statusLine"] = {"type": "command", "command": command}
    return settings


def write_settings() -> Path:
    folder = cache_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "claude-settings.json"
    path.write_text(json.dumps(runtime_settings(), indent=2) + "\n", encoding="utf-8")
    return path


def claude_flags() -> list[str]:
    """Arguments that make claude load the fcc plugin (skills, hooks) and settings."""
    return ["--settings", str(write_settings()), "--plugin-dir", str(PLUGIN)]


def main(argv: list[str]) -> int:
    action = argv[0] if argv else "prepare"
    if action == "prepare":
        try:
            failed = sync_items()["failed"]
            if failed:
                print("fcc: could not update: " + ", ".join(failed), file=sys.stderr)
        except OSError as error:
            print(f"fcc: could not sync agents/commands: {error}", file=sys.stderr)
        print(write_settings())
        return 0
    if action == "sync":
        for key, names in sync_items().items():
            print(f"{key}: {', '.join(names) or '-'}")
        return 0
    print("usage: fcc_home.py prepare | sync", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
