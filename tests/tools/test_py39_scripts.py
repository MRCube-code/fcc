"""Scripts that run under the user's own python3 (maybe 3.9) must not use 3.10+ runtime syntax."""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parents[2]
SCRIPTS = [
    *sorted((ROOT / "fcc-pack" / "fcc-tools" / "scripts").glob("*.py")),
    ROOT / ".claude" / "statusline.py",
    ROOT / ".claude" / "mode.py",
    ROOT / "fcc_home.py",
    ROOT / "fcc_cli.py",
    ROOT / "fcc_update.py",
]
UNION_ANNOTATION = re.compile(r"(->|:)\s*[A-Za-z_\[\], .]+\s\|\s[A-Za-z_]")
ISINSTANCE_UNION = re.compile(r"isinstance\(.*\b\w+ \| \w+\)")


def test_every_script_is_listed():
    assert len(SCRIPTS) >= 14 and all(p.is_file() for p in SCRIPTS)


def test_union_annotations_come_with_the_future_import():
    for path in SCRIPTS:
        text = path.read_text()
        header = text.split("def ", 1)[0]
        for line in text.splitlines():
            code = line.split("#")[0]
            if code.lstrip().startswith("def ") and UNION_ANNOTATION.search(code):
                assert "from __future__ import annotations" in header, path.name


def test_no_union_types_inside_isinstance():
    for path in SCRIPTS:
        assert not ISINSTANCE_UNION.search(path.read_text()), path.name


def test_statusline_survives_odd_input():
    for body in ("", "null", "[]", '{"model":"x","context_window":7}', "{}"):
        run = subprocess.run(
            [sys.executable, str(ROOT / ".claude" / "statusline.py")],
            input=body,
            capture_output=True,
            text=True,
            env={"HOME": "/nonexistent", "PATH": "/usr/bin:/bin"},
        )
        assert run.returncode == 0 and "Traceback" not in run.stderr, body


def test_agents_md_and_claude_md_stay_identical():
    """Codex/OpenCode read AGENTS.md, Claude Code reads CLAUDE.md: both must carry the same rules."""
    assert (ROOT / "AGENTS.md").read_text() == (ROOT / "CLAUDE.md").read_text()
