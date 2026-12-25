#!/usr/bin/env python3
"""A compact map of a code repository: files and their classes/functions, most-used files first.

    python3 repomap.py [FOLDER] [--max-tokens N] [--detail FILE ...] [--json]

Small free models have small context windows and tight tokens-per-minute limits. Reading a whole repo
wastes them; this prints just the outline (names and signatures, not bodies) so the model can decide
which files to open. Files whose names are used by many other files are listed first, and the list is
cut to fit the token budget (default 2000, about 4 characters per token). One line per file;
`--detail FILE` prints the full outline (methods and signatures) of the files you name. Idea from Aider's repo map;
this is a fresh, much simpler implementation (reference counts, no graph ranking).
Python 3.9 or newer, standard library only.
"""

import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path

SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".mypy_cache", ".next"}
CODE = {".py", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".sh", ".md", ".go", ".rs", ".java", ".kt", ".c", ".h", ".cpp", ".cs", ".rb", ".php"}
MAX_FILE_BYTES = 1_000_000
JS_DEF = re.compile(
    r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:(function\*?|class)\s+([A-Za-z_$][\w$]*)"
    r"|(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>)"
)
GENERIC_DEF = re.compile(
    r"^\s*(?:pub\s+|public\s+|private\s+|protected\s+|static\s+|async\s+)*"
    r"(?:func|fn|def|class|struct|interface|enum|trait|impl)\s+(?:\([^)]*\)\s*)?([A-Za-z_][\w]*)"
)
SH_DEF = re.compile(r"^\s*(?:function\s+)?([A-Za-z_][\w-]*)\s*\(\)\s*\{?")
PY_DEF = re.compile(r"^(\s*)(class|async def|def)\s+([A-Za-z_]\w*)\s*(\([^)]*\)?)?")


def list_files(root):
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            capture_output=True, text=True, timeout=30, check=True,
        ).stdout
        names = [n for n in out.split("\0") if n]
    except (OSError, subprocess.SubprocessError):
        names = []
        for base, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for name in files:
                names.append(os.path.relpath(os.path.join(base, name), root))
    return sorted(n for n in names if Path(n).suffix.lower() in CODE and not set(Path(n).parts) & SKIP_DIRS)


def is_test(rel):
    parts = Path(rel).parts
    return "tests" in parts or "test" in parts or Path(rel).name.startswith("test_")


def python_symbols(text):
    """(indent, kind, name, signature) per class/function; ast first, regex if the file will not parse."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return [
            (len(m.group(1)) // 4, "class" if m.group(2) == "class" else "def", m.group(3), m.group(4) or "")
            for m in map(PY_DEF.match, text.splitlines())
            if m
        ]
    symbols = []

    def walk(body, depth):
        for node in body:
            if isinstance(node, ast.ClassDef):
                symbols.append((depth, "class", node.name, ""))
                walk(node.body, depth + 1)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                kind = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
                symbols.append((depth, kind, node.name, "(" + ast.unparse(node.args) + ")"))

    walk(tree.body, 0)
    return symbols


def other_symbols(text, suffix):
    symbols = []
    for line in text.splitlines():
        if suffix == ".md":
            match = re.match(r"(#{1,3})\s+(.+)", line)
            if match:
                symbols.append((len(match.group(1)) - 1, "#", match.group(2).strip()[:60], ""))
        elif suffix == ".sh":
            match = SH_DEF.match(line)
            if match:
                symbols.append((0, "fn", match.group(1), "()"))
        elif suffix in (".js", ".mjs", ".ts", ".tsx", ".jsx"):
            match = JS_DEF.match(line)
            if match:
                symbols.append((0, match.group(1) or "const", match.group(2) or match.group(3), ""))
        else:
            match = GENERIC_DEF.match(line)
            if match:
                symbols.append((0, "def", match.group(1), ""))
    return symbols


def analyse(root, names):
    files = {}
    for rel in names:
        path = Path(root) / rel
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        suffix = path.suffix.lower()
        symbols = python_symbols(text) if suffix == ".py" else other_symbols(text, suffix)
        files[rel] = {"lines": text.count("\n") + 1, "symbols": symbols, "text": text}
    # a file ranks higher the more OTHER non-test files mention its top-level names.
    # word -> files index: one pass over the words instead of comparing every pair of files.
    used_in = {}
    for rel, info in files.items():
        if is_test(rel):
            continue
        for word in set(re.findall(r"[A-Za-z_$][\w$]*", info["text"])):
            used_in.setdefault(word, set()).add(rel)
    for rel, info in files.items():
        # only top-level names count: method names like render/text/append appear everywhere
        defined = {s[2] for s in info["symbols"] if s[0] == 0 and s[1] != "#" and not s[2].startswith("_") and len(s[2]) > 4}
        users = set()
        for name in defined:
            users |= used_in.get(name, set())
        users.discard(rel)
        info["score"] = -1 if is_test(rel) else len(users)  # tests last: they describe behaviour
        del info["text"]
    return files


def summary_line(rel, info):
    names = [s[2] for s in info["symbols"] if s[0] == 0 and s[1] != "#" and not s[2].startswith("_")]
    heads = [s[2] for s in info["symbols"] if s[1] == "#" and s[0] == 0]
    shown = (names or heads)[:12]
    extra = len(names or heads) - len(shown)
    tail = ": " + ", ".join(shown) + (" (+{})".format(extra) if extra > 0 else "") if shown else ""
    return "{} [{}]{}".format(rel, info["lines"], tail)


def outline(rel, info):
    lines = ["{} ({} lines)".format(rel, info["lines"])]
    for depth, kind, name, signature in info["symbols"][:200]:
        lines.append("{}{} {}{}".format("  " * (depth + 1), kind, name, signature[:100]))
    return lines


def render(files, max_tokens, detail=()):
    """One line per file (top-level names), ranked, cut to the budget; --detail files get a full outline."""
    budget = max_tokens * 4
    lines, used, shown = [], 0, 0
    for rel in detail:
        if rel in files:
            block = outline(rel, files[rel])
            lines.extend(block)
            used += sum(len(x) + 1 for x in block)
    ordered = sorted(files.items(), key=lambda kv: (-kv[1]["score"], kv[0]))
    for rel, info in ordered:
        if rel in detail:
            continue
        line = summary_line(rel, info)
        if used + len(line) + 1 > budget and shown:
            break
        lines.append(line)
        used += len(line) + 1
        shown += 1
    rest = len(ordered) - shown - len([d for d in detail if d in files])
    if rest > 0:
        lines.append("... {} more file(s) not shown (raise --max-tokens, or ask for a folder)".format(rest))
    return "\n".join(lines), shown


def main(argv):
    args = list(argv)
    as_json = "--json" in args
    args = [a for a in args if a != "--json"]
    max_tokens = 2000
    if "--max-tokens" in args:
        index = args.index("--max-tokens")
        try:
            max_tokens = int(args[index + 1])
            if max_tokens < 50:
                raise ValueError
        except (IndexError, ValueError):
            print("--max-tokens needs a whole number of at least 50", file=sys.stderr)
            return 2
        del args[index : index + 2]
    detail = []
    while "--detail" in args:
        index = args.index("--detail")
        if index + 1 >= len(args):
            print("--detail needs a file path (relative to the folder)", file=sys.stderr)
            return 2
        detail.append(args[index + 1].replace(os.sep, "/"))
        del args[index : index + 2]
    root = Path(args[0]) if args else Path(".")
    if not root.is_dir():
        print("not a folder: {}".format(root), file=sys.stderr)
        return 2
    files = analyse(root, list_files(root))
    if as_json:
        print(json.dumps({rel: {k: v for k, v in info.items()} for rel, info in files.items()}, indent=2))
        return 0
    text, shown = render(files, max_tokens, tuple(detail))
    print(text if files else "no source files found")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
