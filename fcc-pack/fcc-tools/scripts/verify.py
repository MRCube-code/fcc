#!/usr/bin/env python3
"""Self-testing hooks for Claude Code, opt-in per project.

    verify.py on [COMMAND...]   turn it on here (optionally with your own test command)
    verify.py off               turn it off here
    verify.py status            show whether it is on and what the test command is
    verify.py post              PostToolUse hook: quick check of the file just edited
    verify.py stop              Stop hook: run the tests; if they fail, make Claude fix them

It does nothing in a project that has not run `verify.py on` (the flag file is
.claude/fcc-verify), so installing the plugin changes nothing by itself.

The Stop hook blocks at most 2 times in a row (counter file .claude/.fcc-verify-blocks), so a
test that cannot be fixed never traps the session in a loop. It only runs when a source file
is newer than the last passing run (.claude/.fcc-verify-stamp), so a chat-only turn costs
nothing. No shell is used: commands are split with shlex and run directly.
Standard library only, Python 3.9+.
"""

import importlib.util
import json
import os
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

FLAG = Path(".claude") / "fcc-verify"
COUNTER = Path(".claude") / ".fcc-verify-blocks"
STAMP = Path(".claude") / ".fcc-verify-stamp"
MAX_BLOCKS = 2
COUNTER_MAX_AGE = 30 * 60
TEST_TIMEOUT = 120
POST_TIMEOUT = 30
TAIL_LINES = 40
SOURCE_EXTENSIONS = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".css", ".scss", ".html", ".vue", ".svelte", ".json",
}  # fmt: skip
SKIP_DIRS = {
    "node_modules",
    ".git",
    ".fcc-shots",
    "dist",
    "build",
    ".next",
    ".venv",
    "venv",
    "__pycache__",
    ".claude",
}
DESIGN_EXTENSIONS = {
    ".css",
    ".scss",
    ".html",
    ".htm",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".vue",
    ".svelte",
}
MAX_SCAN = 5000
HERE = Path(__file__).resolve().parent


def settings():
    """The flag file's JSON, or None when verify is off in this project."""
    if not FLAG.is_file():
        return None
    try:
        data = json.loads(FLAG.read_text(encoding="utf-8") or "{}")
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def looks_like_pytest_project(root):
    """pytest is configured, or the project has test_*.py files, at the top or in tests/."""
    for name in ("pyproject.toml", "pytest.ini", "tox.ini", "setup.cfg"):
        file = root / name
        if file.is_file() and (
            name == "pytest.ini"
            or "pytest" in file.read_text(encoding="utf-8", errors="ignore")
        ):
            return True
    if (root / "conftest.py").is_file():
        return True
    for folder in (root, root / "tests", root / "test"):
        if folder.is_dir() and any(
            True for pattern in ("test_*.py", "*_test.py") for _ in folder.glob(pattern)
        ):
            return True
    return False


def detect_command(root="."):
    """The test command as a list, or None when the project has no tests we recognise."""
    root = Path(root)
    config = settings() or {}
    custom = config.get("command")
    if isinstance(custom, str) and custom.strip():
        return shlex.split(custom)
    if isinstance(custom, list) and custom and all(isinstance(c, str) for c in custom):
        return custom
    if looks_like_pytest_project(root):
        pyproject = root / "pyproject.toml"
        declared = pyproject.is_file() and "pytest" in pyproject.read_text(
            encoding="utf-8", errors="ignore"
        )
        if declared and shutil.which("uv"):
            return ["uv", "run", "pytest", "-x", "-q"]
        if importlib.util.find_spec("pytest") is not None:
            return [sys.executable, "-m", "pytest", "-x", "-q"]
        return None  # pytest is not installed for this python: do not block on "No module"
    package = root / "package.json"
    if package.is_file():
        try:
            scripts = json.loads(package.read_text(encoding="utf-8")).get("scripts", {})
        except (OSError, ValueError, AttributeError):
            scripts = {}
        test = scripts.get("test") if isinstance(scripts, dict) else None
        if isinstance(test, str) and "no test specified" not in test:
            return ["npm", "test", "--silent"]
        tsc = root / "node_modules" / ".bin" / "tsc"
        if (root / "tsconfig.json").is_file() and tsc.is_file():
            return [str(tsc), "--noEmit"]
    return None


def newest_source_time(root="."):
    newest = 0.0
    seen = 0
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in files:
            if Path(name).suffix.lower() not in SOURCE_EXTENSIONS:
                continue
            seen += 1
            if seen > MAX_SCAN:
                return newest
            try:
                newest = max(newest, os.stat(os.path.join(base, name)).st_mtime)
            except OSError:
                continue
    return newest


def tail(text, lines=TAIL_LINES):
    return "\n".join(text.strip().splitlines()[-lines:])


def run(command, timeout):
    """(returncode, output) or (None, message) when it could not run or timed out."""
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, f"timed out after {timeout}s"
    except OSError as error:
        return None, str(error)
    return done.returncode, (done.stdout or "") + (done.stderr or "")


def hook_input():
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def post(data):
    if settings() is None:
        return 0
    tool_input = (
        data.get("tool_input") if isinstance(data.get("tool_input"), dict) else {}
    )
    file = tool_input.get("file_path")
    if not isinstance(file, str) or not file:
        return 0
    path = Path(file)
    if not path.is_file():
        return 0
    suffix = path.suffix.lower()
    problems = []
    if suffix == ".py":
        ruff = shutil.which("ruff")
        command = (
            [ruff, "check", "--quiet", str(path)]
            if ruff
            else [sys.executable, "-m", "py_compile", str(path)]
        )
        code, output = run(command, POST_TIMEOUT)
        if code not in (0, None):
            problems.append(tail(output, 20))
    elif suffix in DESIGN_EXTENSIONS:
        code, output = run(
            [sys.executable, str(HERE / "design_lint.py"), str(path)], POST_TIMEOUT
        )
        if code == 2:
            problems.append(tail(output, 20))
    if not problems:
        return 0
    print(f"Check failed for {file}:\n" + "\n".join(problems), file=sys.stderr)
    return 2


def read_blocks():
    try:
        if time.time() - COUNTER.stat().st_mtime > COUNTER_MAX_AGE:
            return 0
        return int(COUNTER.read_text().strip() or "0")
    except (OSError, ValueError):
        return 0


def stop():
    if settings() is None:
        return 0
    command = detect_command()
    if not command:
        return 0
    try:
        last_pass = STAMP.stat().st_mtime
    except OSError:
        last_pass = 0.0
    if newest_source_time() <= last_pass:
        return 0
    code, output = run(command, TEST_TIMEOUT)
    if code is None:
        return 0  # could not run, or too slow: never trap the session
    if code == 5 and any("pytest" in part for part in command):
        code = 0  # pytest's "no tests collected": there is nothing to fix
    if code == 0:
        STAMP.parent.mkdir(parents=True, exist_ok=True)
        STAMP.write_text("ok")
        COUNTER.unlink(missing_ok=True)
        return 0
    blocks = read_blocks()
    if blocks >= MAX_BLOCKS:
        COUNTER.unlink(missing_ok=True)
        return 0
    COUNTER.parent.mkdir(parents=True, exist_ok=True)
    COUNTER.write_text(str(blocks + 1))
    print(
        f"The tests fail (`{' '.join(command)}`, attempt {blocks + 1} of {MAX_BLOCKS}). "
        "Fix the cause, do not change the tests to make them pass. Last output:\n"
        + tail(output),
        file=sys.stderr,
    )
    return 2


def turn_on(rest):
    FLAG.parent.mkdir(parents=True, exist_ok=True)
    config = {"command": " ".join(shlex.quote(a) for a in rest)} if rest else {}
    FLAG.write_text(json.dumps(config) + "\n")
    shown = detect_command()
    print("verify is ON for this project.")
    print(
        "Test command: "
        + (" ".join(shown) if shown else "none found (edits are still checked)")
    )
    return 0


def turn_off():
    for file in (FLAG, COUNTER, STAMP):
        file.unlink(missing_ok=True)
    print("verify is OFF for this project.")
    return 0


def status():
    if settings() is None:
        print("verify is OFF here. Turn it on with: verify.py on")
        return 0
    command = detect_command()
    print("verify is ON here.")
    print("Test command: " + (" ".join(command) if command else "none found"))
    return 0


def main(argv):
    action = argv[1] if len(argv) > 1 else "status"
    if action == "on":
        return turn_on(argv[2:])
    if action == "off":
        return turn_off()
    if action == "status":
        return status()
    if action in ("post", "stop"):
        # A hook runs in Claude's current folder, which may be below the project.
        project = os.environ.get("CLAUDE_PROJECT_DIR")
        if project and os.path.isdir(project):
            os.chdir(project)
    if action == "post":
        return post(hook_input())
    if action == "stop":
        hook_input()
        return stop()
    print("usage: verify.py on [COMMAND...] | off | status | post | stop")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
