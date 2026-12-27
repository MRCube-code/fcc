#!/usr/bin/env python3
"""Create a GitHub repository and push a folder to it, in one step.

Usage: publish.py NAME [--dir DIR] [--public] [--description TEXT]

The repository is PRIVATE unless you pass --public. The token comes from
GITHUB_PERSONAL_ACCESS_TOKEN, or from ~/.config/fcc/secrets.env (the file the /fcc/secrets
page writes); this script reads it itself, so the model never has to see it. The token is
passed to git through a temporary askpass helper, never written into a remote URL or a
command line, and it is never printed.

Before anything is created, the files that would be committed are checked for secret-looking
names (.env, private keys) and for key-like text; if any is found nothing is published.
Standard library only, Python 3.9+.
"""

import argparse
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.github.com"
GIT_HOST = "https://github.com"
SECRETS_FILE = "~/.config/fcc/secrets.env"
TOKEN_NAME = "GITHUB_PERSONAL_ACCESS_TOKEN"

NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
BAD_NAMES = re.compile(
    r"(^|/)(\.env(\.(?!(example|sample|template)$).*)?|id_rsa|id_ed25519|id_ecdsa|id_dsa"
    r"|.*\.pem|.*\.key|.*\.p12|.*\.pfx|.*\.keystore|secrets\.env|models\.env|\.netrc|\.npmrc"
    r"|\.pypirc|\.htpasswd|credentials(\.json)?)$"
)
KEY_TEXT = re.compile(
    r"github_pat_[A-Za-z0-9_]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|gsk_[A-Za-z0-9]{30,}"
    r"|AIza[0-9A-Za-z_-]{30,}|sk-[A-Za-z0-9_-]{32,}|-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"|nvapi-[A-Za-z0-9_-]{30,}|hf_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16}|xox[abprs]-[A-Za-z0-9-]{10,}"
    r"|xai-[A-Za-z0-9]{40,}|pplx-[A-Za-z0-9]{40,}|csk-[A-Za-z0-9]{40,}"
)
MAX_SCAN_BYTES = 1_000_000


def read_token(environ=None):
    environ = os.environ if environ is None else environ
    if environ.get(TOKEN_NAME):
        return environ[TOKEN_NAME].split(",")[0].strip()
    path = Path(environ.get("FCC_SECRETS_FILE") or SECRETS_FILE).expanduser()
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            name, sep, value = line.strip().removeprefix("export ").lstrip().partition("=")
            if sep and name == TOKEN_NAME:
                return value.strip().strip("'\"").split(",")[0].strip()
    return ""


def api(method, path, token, body=None):
    """(status, json) for one GitHub API call. The token is only sent as a header."""
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(API + path, data=data, method=method)
    request.add_header("Authorization", "Bearer " + token)
    request.add_header("Accept", "application/vnd.github+json")
    request.add_header("User-Agent", "fcc-tools/1")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        try:
            return error.code, json.load(error)
        except ValueError:
            return error.code, {}


def git(args, cwd, env=None, check=True):
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=env,
        check=check,
        capture_output=True,
        text=True,
    )


def files_to_commit(folder):
    """Paths git would add: tracked and untracked files that are not ignored."""
    if not (folder / ".git").exists():
        git(["init", "-q", "-b", "main"], folder)
    out = git(
        ["ls-files", "--cached", "--others", "--exclude-standard", "-z"], folder
    ).stdout
    return [p for p in out.split("\0") if p]


def find_secrets(folder, files):
    """Problems that must stop a publish: (path, reason) pairs."""
    problems = []
    for rel in files:
        if BAD_NAMES.search(rel):
            problems.append((rel, "looks like a secret file"))
            continue
        path = folder / rel
        try:
            if not path.is_file() or path.stat().st_size > MAX_SCAN_BYTES:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if KEY_TEXT.search(text):
            problems.append((rel, "contains key-like text"))
    return problems


def commit_all(folder):
    git(["add", "-A"], folder)
    if git(["status", "--porcelain"], folder).stdout.strip():
        identity = [
            "-c",
            "user.name="
            + (
                git(["config", "user.name"], folder, check=False).stdout.strip()
                or "fcc"
            ),
            "-c",
            "user.email="
            + (
                git(["config", "user.email"], folder, check=False).stdout.strip()
                or "fcc@localhost"
            ),
        ]
        git([*identity, "commit", "-q", "-m", "Initial commit"], folder)
    return git(["rev-parse", "--short", "HEAD"], folder).stdout.strip()


def push(folder, owner, name, token, force=False):
    """Push HEAD to main with the token supplied by a temporary askpass helper."""
    url = f"{GIT_HOST}/{owner}/{name}.git"
    with tempfile.TemporaryDirectory() as tmp:
        askpass = Path(tmp) / "askpass.sh"
        askpass.write_text('#!/bin/sh\nprintf "%s" "$FCC_GH_TOKEN"\n')
        askpass.chmod(stat.S_IRWXU)
        env = {
            **os.environ,
            "GIT_ASKPASS": str(askpass),
            "GIT_TERMINAL_PROMPT": "0",
            "FCC_GH_TOKEN": token,
        }
        auth_url = url.replace("https://", "https://x-access-token@", 1)
        command = ["push", "-q", *(["--force"] if force else []), auth_url]
        result = git([*command, "HEAD:refs/heads/main"], folder, env, check=False)
    if result.returncode:
        message = (result.stderr or "").replace(token, "***")
        raise RuntimeError("git push failed: " + message.strip()[-300:])
    has_origin = git(["remote"], folder).stdout.split()
    if "origin" not in has_origin:
        git(["remote", "add", "origin", url], folder)  # a clean URL, no token


def main(argv):
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("name")
    parser.add_argument("--dir", default=".")
    parser.add_argument("--public", action="store_true")
    parser.add_argument("--description", default="")
    parser.add_argument(
        "--force",
        action="store_true",
        help="replace what is already on main (only for a repo whose history you do not need)",
    )
    args = parser.parse_args(argv[1:])

    if not NAME_RE.fullmatch(args.name) or args.name in (".", ".."):
        print("refused: the repository name may only use letters, digits, . _ -")
        return 1
    folder = Path(args.dir).resolve()
    if not folder.is_dir():
        print(f"refused: {folder} is not a folder")
        return 1
    token = read_token()
    if not token:
        print(
            "No GitHub token. Open http://127.0.0.1:8082/fcc/secrets on this device and "
            "add GITHUB_PERSONAL_ACCESS_TOKEN (it must be allowed to create repositories and write "
            "contents; a classic token with the repo scope works)."
        )
        return 1

    files = files_to_commit(folder)
    if not files:
        print("refused: there is nothing to publish in " + str(folder))
        return 1
    problems = find_secrets(folder, files)
    if problems:
        print("refused: possible secrets, nothing was created or pushed:")
        for rel, reason in problems[:10]:
            print(f"  {rel}: {reason}")
        print("Remove them or add them to .gitignore, then run this again.")
        return 1

    status, me = api("GET", "/user", token)
    if status != 200:
        print(f"GitHub rejected the token (HTTP {status}): {me.get('message', '')}")
        return 1
    owner = me["login"]
    status, repo = api(
        "POST",
        "/user/repos",
        token,
        {
            "name": args.name,
            "private": not args.public,
            "description": args.description,
        },
    )
    if status == 201:
        created = "created"
    elif status == 422:
        created = "already existed"
        status, repo = api("GET", f"/repos/{owner}/{args.name}", token)
        if status != 200:
            print(f"could not use the existing repository (HTTP {status})")
            return 1
    else:
        print(
            f"could not create the repository (HTTP {status}): {repo.get('message', '')}"
        )
        return 1

    sha = commit_all(folder)
    try:
        push(folder, owner, args.name, token, args.force)
    except RuntimeError as error:
        print(str(error))
        return 1
    visibility = "private" if repo.get("private", not args.public) else "public"
    print(
        f"{created}: https://github.com/{owner}/{args.name} ({visibility}), "
        f"{len(files)} files, commit {sha}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
