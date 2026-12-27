#!/usr/bin/env python3
"""Defensive audit of YOUR OWN project folder: leaked secrets and risky code patterns.

    python3 secaudit.py [FOLDER] [--json] [--min high|med|low]

Looks for key-like text, secret files tracked by git or readable by other users, and code
patterns that commonly cause vulnerabilities (shell=True, eval, pickle, TLS verification off,
innerHTML, ...). Secret values are never printed, only their first four characters.
Exit code 1 when something HIGH is found. Reads files only; changes nothing.
Python 3.9 or newer, standard library only.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".mypy_cache"}
SKIP_SUFFIX = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".zip", ".gz", ".pdf", ".woff", ".woff2", ".lock", ".so"}
MAX_BYTES = 2 * 1024 * 1024
SECRET_NAMES = re.compile(r"(^|/)(\.env(\..*)?|secrets?\.env|id_rsa|id_ed25519|.*\.pem|.*\.p12|credentials(\.json)?)$")
SAFE_NAMES = re.compile(r"\.(example|sample|template)$")
RANK = {"high": 3, "med": 2, "low": 1}

SECRET_PATTERNS = [
    ("AWS access key id", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b")),
    ("GitHub fine-grained token", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{40,}\b")),
    ("NVIDIA key", re.compile(r"\bnvapi-[A-Za-z0-9_-]{30,}")),
    ("Hugging Face token", re.compile(r"\bhf_[A-Za-z0-9]{30,}\b")),
    ("Groq key", re.compile(r"\bgsk_[A-Za-z0-9]{30,}\b")),
    ("OpenAI-style key", re.compile(r"\bsk-[A-Za-z0-9_-]{30,}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b")),
    ("private key block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----")),
    (
        "hard-coded password",
        re.compile(r"""(?i)\b(?:password|passwd|secret|api_?key)\b\s*[:=]\s*["'][^"'\s$<{][^"']{5,}["']"""),
    ),
]

CODE_PATTERNS = [
    ("shell=True (command injection if input reaches it)", "high", re.compile(r"shell\s*=\s*True"), {".py"}),
    ("eval()/exec() of dynamic text", "high", re.compile(r"(?<![\w.])(eval|exec)\s*\("), {".py", ".js", ".mjs", ".ts"}),
    ("pickle.load(s) on untrusted data runs code", "high", re.compile(r"pickle\.loads?\("), {".py"}),
    ("yaml.load without SafeLoader", "high", re.compile(r"yaml\.load\((?![^)]*Safe)"), {".py"}),
    ("TLS verification disabled", "high", re.compile(r"verify\s*=\s*False|rejectUnauthorized\s*:\s*false|NODE_TLS_REJECT_UNAUTHORIZED\s*=\s*['\"]?0|--insecure|curl\s+-k\b"), None),
    ("innerHTML / document.write with data (XSS)", "med", re.compile(r"\.innerHTML\s*[+]?=|document\.write\("), {".js", ".mjs", ".ts", ".html"}),
    ("weak hash (md5/sha1) if used for security", "low", re.compile(r"hashlib\.(md5|sha1)\(|createHash\(['\"](md5|sha1)"), {".py", ".js", ".ts"}),
    ("world-writable permissions", "med", re.compile(r"chmod\s+(-R\s+)?0?777|0o777"), None),
    ("pipe from network into a shell", "med", re.compile(r"(curl|wget)[^\n|]*\|\s*(sudo\s+)?(ba|z)?sh\b"), {".sh", ".md", ".py", ".yml", ".yaml", ".cmd"}),
    ("SQL built with string formatting", "high", re.compile(r"""(?i)execute\(\s*f?["'](select|insert|update|delete)[^"']*(%s|\{|"\s*\+|%\s)"""), {".py"}),
    ("debug mode on", "low", re.compile(r"(?i)\bdebug\s*=\s*True\b"), {".py"}),
]


def redact(text):
    return text[:4] + "****" if len(text) > 4 else "****"


def list_files(root):
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            capture_output=True, text=True, timeout=30, check=True,
        ).stdout
        names = [n for n in out.split("\0") if n]
        return names, True
    except (OSError, subprocess.SubprocessError):
        names = []
        for base, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for name in files:
                names.append(os.path.relpath(os.path.join(base, name), root))
        return names, False


def tracked(root):
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z"], capture_output=True, text=True, timeout=30, check=True
        ).stdout
        return {n for n in out.split("\0") if n}
    except (OSError, subprocess.SubprocessError):
        return set()


def audit(root):
    root = Path(root)
    names, is_git = list_files(root)
    in_git = tracked(root) if is_git else set()
    findings = []

    def add(file, line, severity, what, detail=""):
        findings.append({"file": file, "line": line, "severity": severity, "what": what, "detail": detail})

    for rel in names:
        parts = Path(rel).parts
        if any(p in SKIP_DIRS for p in parts):
            continue
        path = root / rel
        if not path.is_file() or path.is_symlink():
            continue
        is_secret_file = bool(SECRET_NAMES.search(rel)) and not SAFE_NAMES.search(rel)
        if is_secret_file:
            if rel in in_git:
                add(rel, 0, "high", "secret file is tracked by git", "remove it from git and rotate the keys")
            try:
                mode = path.stat().st_mode & 0o777
            except OSError:
                mode = 0
            if os.name == "posix" and mode & 0o077:
                add(rel, 0, "med", "secret file readable by other users", "mode {:o}, use chmod 600".format(mode))
        if path.suffix.lower() in SKIP_SUFFIX or rel.endswith("scripts/secaudit.py"):
            continue
        try:
            if path.stat().st_size > MAX_BYTES:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        is_example = bool(SAFE_NAMES.search(rel)) or "/tests/" in "/" + rel or rel.startswith("tests/")
        for number, line in enumerate(text.splitlines(), 1):
            if len(line) > 2000:
                continue
            for label, regex in SECRET_PATTERNS:
                match = regex.search(line)
                if match and not is_example:
                    value = match.group(0)
                    add(rel, number, "high", "possible secret: " + label, redact(value.split("=")[-1].strip(" \"':")) if "=" in value or ":" in value else redact(value))
            for label, severity, regex, suffixes in CODE_PATTERNS:
                if suffixes is not None and path.suffix.lower() not in suffixes:
                    continue
                if regex.search(line) and "audit-ok" not in line:
                    add(rel, number, "low" if rel.startswith("tests/") else severity, label)
    return findings


def main(argv):
    args = list(argv)
    as_json = "--json" in args
    minimum = "low"
    if "--min" in args:
        index = args.index("--min")
        if index + 1 >= len(args) or args[index + 1] not in RANK:
            print("--min must be high, med or low", file=sys.stderr)
            return 2
        minimum = args[index + 1]
        del args[index : index + 2]
    args = [a for a in args if a != "--json"]
    root = Path(args[0]) if args else Path(".")
    if not root.is_dir():
        print("not a folder: {}".format(root), file=sys.stderr)
        return 2
    findings = [f for f in audit(root) if RANK[f["severity"]] >= RANK[minimum]]
    findings.sort(key=lambda f: (-RANK[f["severity"]], f["file"], f["line"]))
    if as_json:
        print(json.dumps(findings, indent=2))
    else:
        for f in findings:
            where = "{}:{}".format(f["file"], f["line"]) if f["line"] else f["file"]
            tail = "  [{}]".format(f["detail"]) if f["detail"] else ""
            print("{:<4} {}  {}{}".format(f["severity"].upper(), where, f["what"], tail))
        print("{} finding(s). Add `audit-ok` on a line to silence a reviewed false alarm.".format(len(findings)))
    return 1 if any(f["severity"] == "high" for f in findings) else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
