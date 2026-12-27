#!/usr/bin/env python3
"""Cheap design checks for a project that has chosen its colours and fonts.

Active only when .claude/design.json exists in the project. Example:

    {
      "tokens_file": "src/tokens.css",
      "fonts": ["Bricolage Grotesque", "Source Serif 4"],
      "allow_hex": ["#000000", "#ffffff"],
      "contrast": [["--text", "--bg"], ["--muted", "--bg"]],
      "min_contrast": 4.5
    }

Checks
  1. a raw hex colour outside the tokens file (use a variable from the tokens file)
  2. a font-family whose first font is not in "fonts"
  3. text/background pairs in the tokens file below the WCAG contrast ratio

Usage: design_lint.py FILE [FILE...]   check those files (and the tokens contrast)
       design_lint.py --all            check the whole project
Exit 0 when clean or not configured, 2 when something is wrong (messages on stderr).
Standard library only, Python 3.9+.
"""

import json
import re
import sys
from pathlib import Path

CONFIG = Path(".claude") / "design.json"
EXTENSIONS = {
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
}
GENERIC_FONTS = {
    "serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui",
    "ui-serif", "ui-sans-serif", "ui-monospace", "ui-rounded", "inherit",
    "initial", "unset", "revert", "-apple-system", "blinkmacsystemfont",
}  # fmt: skip
MAX_REPORTED = 20
HEX = re.compile(
    r"(?<![&\w])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{4}|[0-9a-fA-F]{3})(?![\w-])"
)
NOT_A_COLOUR_BEFORE = re.compile(
    r"(?:href|id|for|to|from|xlink:href)\s*=\s*[\"']$|url\($|url\([\"']$", re.I
)
FONT_CSS = re.compile(r"font-family\s*:\s*([^;}\n]+)", re.I)
FONT_JS = re.compile(r"fontFamily\s*:\s*[\"']([^\"']+)[\"']")
TOKEN = re.compile(r"(--[\w-]+)\s*:\s*(#[0-9a-fA-F]{3}|#[0-9a-fA-F]{6})\b")
BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)


def load_config(root=None):
    path = Path(root or ".") / CONFIG
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def normal_hex(value):
    value = value.lower().lstrip("#")
    if len(value) == 3:
        value = "".join(ch * 2 for ch in value)
    return "#" + value


def luminance(hex_value):
    value = normal_hex(hex_value).lstrip("#")
    channels = []
    for i in (0, 2, 4):
        c = int(value[i : i + 2], 16) / 255
        channels.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast_ratio(a, b):
    la, lb = luminance(a), luminance(b)
    high, low = max(la, lb), min(la, lb)
    return (high + 0.05) / (low + 0.05)


def first_font(value):
    first = value.split(",")[0].strip().strip("\"'").strip()
    return first


def check_text(name, text, config, is_tokens_file):
    """Problems found in one file's text, as 'name:line: message' strings."""
    problems = []
    allowed_hex = {normal_hex(h) for h in config.get("allow_hex", [])}
    fonts = {f.lower() for f in config.get("fonts", [])}
    text = BLOCK_COMMENT.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)
    for number, line in enumerate(text.splitlines(), start=1):
        if not is_tokens_file:
            for match in HEX.finditer(line):
                if NOT_A_COLOUR_BEFORE.search(line[: match.start()]):
                    continue
                if normal_hex(match.group(0)) in allowed_hex:
                    continue
                problems.append(
                    f"{name}:{number}: raw colour {match.group(0)}; use a variable from "
                    f"{config.get('tokens_file', 'the tokens file')}"
                )
        if fonts:
            for pattern in (FONT_CSS, FONT_JS):
                for match in pattern.finditer(line):
                    font = first_font(match.group(1))
                    low = font.lower()
                    if (
                        not font
                        or low in GENERIC_FONTS
                        or low.startswith(("var(", "$", "{"))
                    ):
                        continue
                    if low not in fonts:
                        problems.append(
                            f"{name}:{number}: font '{font}' is not an approved font "
                            f"({', '.join(config.get('fonts', []))})"
                        )
    return problems


def check_contrast(tokens_text, config):
    pairs = config.get("contrast") or []
    minimum = float(config.get("min_contrast", 4.5))
    problems = []
    for values in themes(tokens_text):
        for problem in _check_pairs(values, pairs, minimum):
            if problem not in problems:
                problems.append(problem)
    return problems


def themes(tokens_text):
    """The tokens of each theme: the first block, then every later block on top of it.

    Reading the whole file at once would let a dark theme hide an unreadable light one.
    """
    text = BLOCK_COMMENT.sub("", tokens_text)
    blocks = [dict(TOKEN.findall(body)) for body in re.findall(r"\{([^{}]*)\}", text)]
    blocks = [block for block in blocks if block]
    if not blocks:
        return [dict(TOKEN.findall(text))]
    return [blocks[0]] + [{**blocks[0], **block} for block in blocks[1:]]


def _check_pairs(values, pairs, minimum):
    problems = []
    for pair in pairs:
        if not (isinstance(pair, list) and len(pair) == 2):
            continue
        foreground, background = pair
        if foreground not in values or background not in values:
            problems.append(
                f"contrast: {foreground} or {background} not found as a hex token"
            )
            continue
        ratio = contrast_ratio(values[foreground], values[background])
        if ratio < minimum:
            problems.append(
                f"contrast: {foreground} on {background} is {ratio:.2f}:1, needs {minimum:g}:1"
            )
    return problems


def project_files(root):
    found = []
    for path in sorted(Path(root).rglob("*")):
        if path.suffix.lower() not in EXTENSIONS or not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        found.append(path)
    return found


def lint(files, config, root="."):
    root = Path(root).resolve()
    tokens = config.get("tokens_file")
    tokens_path = (root / tokens).resolve() if tokens else None
    problems = []
    for file in files:
        path = Path(file)
        path = (root / path).resolve() if not path.is_absolute() else path.resolve()
        if path.suffix.lower() not in EXTENSIONS or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        try:
            name = str(path.relative_to(root))
        except ValueError:
            name = str(path)
        problems.extend(check_text(name, text, config, path == tokens_path))
    if tokens_path and tokens_path.is_file():
        try:
            problems.extend(
                check_contrast(tokens_path.read_text(encoding="utf-8"), config)
            )
        except OSError:
            pass
    return problems


def main(argv):
    config = load_config()
    if config is None:
        return 0
    args = argv[1:]
    files = project_files(".") if args == ["--all"] else args
    problems = lint(files, config)
    if not problems:
        return 0
    shown = problems[:MAX_REPORTED]
    if len(problems) > MAX_REPORTED:
        shown.append(f"... and {len(problems) - MAX_REPORTED} more")
    print(
        "Design check failed (project rules in .claude/design.json):", file=sys.stderr
    )
    for line in shown:
        print("  " + line, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
