#!/usr/bin/env python3
"""Extra `fcc` subcommands that talk to the running gateway or print local info.

    fcc stats [--json]        requests, errors and tokens per free model today
    fcc models [--json]       the model chain behind each tier (haiku/sonnet/opus/fable/default)
    fcc paths                 where fcc keeps its files (existence only, never contents)
    fcc completion SHELL      bash, zsh or powershell tab-completion script
    fcc map [FOLDER] [--max-tokens N] [--detail FILE]   outline of a repo for small context windows
    fcc checkpoint save|list|diff|restore               undo points for the working tree (git)
    fcc run PROMPT...         one-shot, non-interactive answer (claude -p)
    fcc resume / continue     reopen a previous Claude Code session
    fcc update [--check | --force | --undo]             update without reinstalling

Idea borrowed from OpenCode (`stats`, `run`, `debug paths`) and Codex (`exec`, `resume`,
`completion`); this is a fresh implementation. Standard library only; parses on Python 3.9+.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent
BASE_URL = "http://127.0.0.1:8082"
LOCAL = ("stats", "models", "paths", "completion", "map", "checkpoint", "update")
SCRIPTS = {"map": "repomap.py", "checkpoint": "checkpoint.py"}
REWRITES = {"run": ["-p"], "resume": ["--resume"], "continue": ["--continue"]}
SUBCOMMANDS = (*LOCAL, *REWRITES)


# Claude Code's full tool list costs about 8,000 tokens on every request and confuses
# small models. Lite mode (the default) keeps the tools needed to write code.
LITE_TOOLS = "Bash,Read,Edit,Write,Glob,Grep"
CLAUDE_SUBCOMMANDS = ("mcp", "plugin", "doctor", "update", "config", "auth", "install")


def lite_flags(args: list[str], full: bool) -> list[str]:
    """Flags that keep requests small; none when the full tool set is wanted."""
    if full or (args[:1] and args[0] in CLAUDE_SUBCOMMANDS):
        return []
    if any(a == "--tools" or a.startswith("--tools=") for a in args):
        return []
    # --strict-mcp-config also ends the list, so --tools cannot swallow a typed prompt
    return ["--tools", LITE_TOOLS, "--strict-mcp-config"]


def rewrite(args: list[str]) -> list[str]:
    """`run x` -> `-p x`, `resume` -> `--resume`, `continue` -> `--continue`."""
    if args and args[0] in REWRITES:
        return [*REWRITES[args[0]], *args[1:]]
    return args


def short(count: float) -> str:
    if count >= 1_000_000:
        return f"{count / 1_000_000:.1f}M"
    if count >= 1000:
        return f"{count / 1000:.1f}k"
    return str(int(count))


def env_value(raw: str) -> str:
    """The value of a .env line the way python-dotenv reads it: quotes and ` # comment` handled."""
    raw = raw.strip()
    if raw[:1] in ("'", '"'):
        end = raw.find(raw[0], 1)
        return raw[1:end] if end > 0 else raw[1:]
    return re.split(r"\s+#", raw, maxsplit=1)[0].strip()


def token() -> str:
    for name in ("ANTHROPIC_AUTH_TOKEN", "PROXY_AUTH_TOKEN"):
        value = os.environ.get(name, "").partition(":")[0]
        if value:
            return value
    try:
        for line in (REPO / ".env").read_text(encoding="utf-8").splitlines():
            match = re.match(r"\s*(?:export\s+)?PROXY_AUTH_TOKEN\s*=\s*(.*)", line)
            if match:
                value = env_value(match.group(1))
                if value:
                    return value
    except OSError:
        pass
    return "freecc"


def fetch(path: str, base: str | None = None) -> dict:
    url = (base or os.environ.get("FCC_BASE_URL") or BASE_URL).rstrip("/") + path
    request = urllib.request.Request(url, headers={"x-api-key": token()})
    with urllib.request.urlopen(request, timeout=5) as response:
        return json.load(response)


def _table(rows: list[list[str]]) -> str:
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    return "\n".join(
        "  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)).rstrip()
        for row in rows
    )


def render_stats(usage: dict) -> str:
    models = usage.get("models") or {}
    lines = [f"Usage today (UTC day {usage.get('day')}, this gateway only)"]
    if not models:
        return "\n".join([*lines, "No requests yet."])
    rows = [["model", "req", "err", "err%", "tokens"]]
    total_req = total_err = total_tok = 0
    for name, row in sorted(models.items(), key=lambda kv: -kv[1].get("requests", 0)):
        req, err, tok = (
            row.get("requests", 0),
            row.get("errors", 0),
            row.get("tokens", 0),
        )
        total_req, total_err, total_tok = (
            total_req + req,
            total_err + err,
            total_tok + tok,
        )
        pct = f"{100 * err / req:.0f}%" if req else "-"
        rows.append([name, str(req), str(err), pct, short(tok)])
    pct = f"{100 * total_err / total_req:.0f}%" if total_req else "-"
    rows.append(["TOTAL", str(total_req), str(total_err), pct, short(total_tok)])
    return "\n".join([*lines, _table(rows)])


def render_models(data: dict) -> str:
    lines = []
    for tier, entries in (data.get("tiers") or {}).items():
        if not isinstance(entries, list):
            continue
        lines.append(f"{tier}:")
        for entry in entries:
            if not isinstance(entry, dict):
                lines.append(f"  {entry}")
                continue
            notes = []
            if not entry.get("free", True):
                notes.append("REFUSED: not free")
            if entry.get("keys") == 0:
                notes.append("no key")
            if entry.get("cooldown_seconds"):
                notes.append(f"cooling down {entry['cooldown_seconds']}s")
            suffix = f"  ({', '.join(notes)})" if notes else ""
            lines.append(f"  {entry.get('model', '?')}{suffix}")
    return "\n".join(lines) or "No models configured."


def paths() -> str:
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "fcc"
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "fcc"
    claude = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    items = [
        ("repo", REPO),
        (".env", REPO / ".env"),
        ("keys (secrets.env)", config / "secrets.env"),
        ("models (models.env)", config / "models.env"),
        ("gateway pid", cache / "gateway.pid"),
        ("claude settings", cache / "claude-settings.json"),
        ("agents", claude / "agents"),
        ("commands", claude / "commands"),
    ]
    rows = [["what", "exists", "path"]]
    rows += [
        [label, "yes" if path.exists() else "no", str(path)] for label, path in items
    ]
    return _table(rows)


BASH = """_fcc() {
    local cur=${COMP_WORDS[COMP_CWORD]}
    if [ "$COMP_CWORD" -eq 1 ]; then
        COMPREPLY=($(compgen -W "%(words)s --restart --gateway --mode --fast" -- "$cur"))
    fi
}
complete -F _fcc fcc
"""
ZSH = """#compdef fcc
_arguments '1: :(%(words)s --restart --gateway --mode --fast)' '*::claude arguments:_files'
"""
POWERSHELL = """Register-ArgumentCompleter -Native -CommandName fcc -ScriptBlock {
    param($wordToComplete)
    '%(words)s --restart --gateway --mode --fast'.Split(' ') |
        Where-Object { $_ -like "$wordToComplete*" } |
        ForEach-Object { [System.Management.Automation.CompletionResult]::new($_, $_, 'ParameterValue', $_) }
}
"""


def completion(shell: str) -> str | None:
    template = {"bash": BASH, "zsh": ZSH, "powershell": POWERSHELL}.get(shell)
    if template is None:
        return None
    return template % {"words": " ".join(SUBCOMMANDS)}


def main(argv: list[str]) -> int:
    command, rest = (argv[0], argv[1:]) if argv else ("", [])
    as_json = "--json" in rest
    if command == "completion":
        script = completion(rest[0] if rest else "")
        if script is None:
            print("usage: fcc completion bash|zsh|powershell", file=sys.stderr)
            return 2
        print(script, end="")
        return 0
    if command == "update":
        import fcc_update

        return fcc_update.main(rest)
    if command in SCRIPTS:
        script = REPO / "fcc-pack" / "fcc-tools" / "scripts" / SCRIPTS[command]
        return subprocess.run(
            [sys.executable, str(script), *rest], check=False
        ).returncode
    if command == "paths":
        print(paths())
        return 0
    if command in ("stats", "models"):
        try:
            data = fetch("/fcc/usage" if command == "stats" else "/fcc/models")
        except (OSError, ValueError) as error:
            print(f"Gateway not reachable or token refused: {error}", file=sys.stderr)
            print("Start it with: fcc   (or fcc --gateway)", file=sys.stderr)
            return 1
        if as_json:
            print(json.dumps(data, indent=2))
        else:
            print(render_stats(data) if command == "stats" else render_models(data))
        return 0
    print(
        "usage: fcc stats|models|paths|map|checkpoint|completion SHELL", file=sys.stderr
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
