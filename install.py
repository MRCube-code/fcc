"""Windows setup (run by install.cmd): the same job as install.sh, with no bash and no WSL.

1. installs the Python packages (uv sync), 2. creates .env, 3. puts this folder on your
user PATH so `fcc` works in any new terminal (cmd, PowerShell, Git Bash, VS Code),
4. adds the fcc-tools plugin to Claude Code. Safe to run again. Needs no administrator rights.
Uses only the standard library, so it runs under any Python that `uv run` provides.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent

NEED = {
    "uv": "winget install --id=astral-sh.uv -e   (or: pip install uv)",
    "claude": "winget install Anthropic.ClaudeCode   (https://code.claude.com/docs/en/setup)",
}


def merge_path(current: str, folder: str) -> str | None:
    """`current` with `folder` appended, or None when it is already listed."""
    wanted = os.path.normcase(folder).rstrip("\\/")
    parts = [part for part in current.split(";") if part]
    for part in parts:
        if os.path.normcase(os.path.expandvars(part)).rstrip("\\/") == wanted:
            return None
    return ";".join([*parts, folder])


def add_to_user_path(folder: str) -> bool:
    """Append `folder` to the user's PATH in the registry (no administrator rights needed)."""
    import ctypes
    import winreg

    with winreg.OpenKey(
        winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_READ | winreg.KEY_WRITE
    ) as key:
        try:
            current, kind = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            current, kind = "", winreg.REG_EXPAND_SZ
        merged = merge_path(current, folder)
        if merged is None:
            return False
        winreg.SetValueEx(key, "Path", 0, kind, merged)
    # tell running programs (Explorer, new terminals) that the environment changed
    ctypes.windll.user32.SendMessageTimeoutW(
        0xFFFF, 0x001A, 0, "Environment", 0x2, 5000, ctypes.byref(ctypes.c_ulong())
    )
    return True


def main() -> int:
    missing = [name for name in NEED if shutil.which(name) is None]
    if missing:
        print("Missing programs:", ", ".join(missing), file=sys.stderr)
        for name in missing:
            print(f"  {name}: {NEED[name]}", file=sys.stderr)
        print(
            "Install them, open a new terminal and run install.cmd again.",
            file=sys.stderr,
        )
        return 1

    print("1/4 Python packages (uv sync)...")
    if subprocess.run(["uv", "sync"], cwd=REPO, check=False).returncode != 0:
        print("uv sync failed, see the messages above.", file=sys.stderr)
        return 1

    print("2/4 Settings file...")
    env_file = REPO / ".env"
    if env_file.exists():
        print("    .env already exists, left alone.")
    else:
        shutil.copy(REPO / ".env.example", env_file)
        print(
            "    .env created. Add keys at http://127.0.0.1:8082/fcc/secrets after the first start."
        )

    print("3/4 The fcc command...")
    if os.name == "nt":
        try:
            changed = add_to_user_path(str(REPO))
        except OSError as error:
            changed = False
            print(
                f"    could not change PATH ({error}). Add this folder to PATH yourself:"
            )
            print(f"    {REPO}")
        print(
            "    this folder was added to your PATH."
            if changed
            else "    PATH already has this folder."
        )
    else:
        print("    not Windows: use ./install.sh instead.")

    print("4/4 Claude Code plugin (fcc-tools)...")
    for command, done in (
        (["marketplace", "add", str(REPO / "fcc-pack")], "marketplace added."),
        (["install", "fcc-tools@fcc-local"], "fcc-tools installed."),
    ):
        result = subprocess.run(
            ["claude", "plugin", *command], capture_output=True, check=False
        )
        print(
            "    "
            + (
                done
                if result.returncode == 0
                else "skipped (already done, or run it yourself later)."
            )
        )

    print()
    print("Done. Close this terminal (and VS Code) and open a new one, then type:  fcc")
    return 0


if __name__ == "__main__":
    sys.exit(main())
