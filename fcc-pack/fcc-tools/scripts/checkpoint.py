#!/usr/bin/env python3
"""Cheap undo points for a git project, including untracked files, without touching your branch.

    python3 checkpoint.py save [MESSAGE]       snapshot the working tree (refs/fcc/checkpoints/...)
    python3 checkpoint.py list                 newest first
    python3 checkpoint.py diff [NAME]          what changed since a checkpoint (default: latest)
    python3 checkpoint.py restore NAME --yes   put the checkpoint's files back

A snapshot is built in a temporary index, so your real index, branch, stash and working tree are not
changed by `save`. `restore` first saves the current state as a new checkpoint (so it can be undone),
then rewrites files that exist in the checkpoint; it never deletes files, and lists the ones created
since. Ignored files (.gitignore, so .env and keys) are never captured. Idea from Cline checkpoints and
Aider's /undo, written from scratch. Python 3.9 or newer, standard library only.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import time

PREFIX = "refs/fcc/checkpoints/"


def git(args, env=None, check=True):
    result = subprocess.run(["git", *args], capture_output=True, text=True, env=env)
    if check and result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "git {} failed".format(args[0]))
    return result.stdout


def top():
    try:
        return git(["rev-parse", "--show-toplevel"]).strip()
    except (RuntimeError, OSError):
        raise RuntimeError("not inside a git repository (run `git init` first)")


def temp_env():
    handle = tempfile.NamedTemporaryFile(prefix="fcc-index-", delete=False)
    handle.close()
    os.unlink(handle.name)  # git wants to create the index itself
    return dict(os.environ, GIT_INDEX_FILE=handle.name), handle.name


def snapshot_tree(root):
    """Tree id of the working tree (tracked + untracked, minus ignored) via a throwaway index."""
    env, index = temp_env()
    try:
        # Start from a copy of the real index, so a tracked file that .gitignore also
        # matches is captured. copy2 keeps the time git uses to spot changed files.
        real = os.path.join(root, git(["-C", root, "rev-parse", "--git-path", "index"]).strip())
        if os.path.exists(real):
            shutil.copy2(real, index)
        git(["-C", root, "add", "-A"], env=env)
        return git(["-C", root, "write-tree"], env=env).strip()
    finally:
        if os.path.exists(index):
            os.unlink(index)


def names():
    out = git(["for-each-ref", "--sort=-committerdate", "--format=%(refname)|%(committerdate:iso8601)|%(subject)", PREFIX])
    rows = []
    for line in out.splitlines():
        ref, date, subject = line.split("|", 2)
        rows.append((ref[len(PREFIX):], date, subject))
    return rows


def slug(message):
    cleaned = "".join(c if c.isalnum() else "-" for c in message.lower()).strip("-")
    return "-".join(part for part in cleaned.split("-") if part)[:40] or "checkpoint"


def save(root, message):
    tree = snapshot_tree(root)
    env = dict(os.environ, GIT_AUTHOR_NAME="fcc", GIT_AUTHOR_EMAIL="fcc@localhost",
               GIT_COMMITTER_NAME="fcc", GIT_COMMITTER_EMAIL="fcc@localhost")
    commit = git(["-C", root, "commit-tree", tree, "-m", message], env=env).strip()
    base = "{}-{}".format(time.strftime("%Y%m%d-%H%M%S"), slug(message))
    name, count = base, 1
    existing = {n for n, _, _ in names()}
    while name in existing:
        count += 1
        name = "{}-{}".format(base, count)
    git(["update-ref", PREFIX + name, commit])
    return name


def resolve(name):
    rows = names()
    if not rows:
        raise RuntimeError("no checkpoints yet (save one with: checkpoint.py save)")
    if not name or name == "latest":
        return rows[0][0]
    matches = [n for n, _, _ in rows if n == name] or [n for n, _, _ in rows if name in n]
    if len(matches) != 1:
        raise RuntimeError("{} checkpoint(s) match {!r}; use `list` for exact names".format(len(matches), name))
    return matches[0]


def restore(root, name):
    target = resolve(name)
    backup = save(root, "before restore of " + target)
    env, index = temp_env()
    try:
        git(["-C", root, "read-tree", PREFIX + target], env=env)
        git(["-C", root, "checkout-index", "-a", "-f"], env=env)
    finally:
        if os.path.exists(index):
            os.unlink(index)
    out = git(["-C", root, "diff", "--name-only", "-z", "--diff-filter=A", PREFIX + target, PREFIX + backup])
    added = [name for name in out.split("\0") if name]
    return target, backup, added


def main(argv):
    args = list(argv)
    command = args.pop(0) if args else "list"
    try:
        root = top()
        if command == "save":
            name = save(root, " ".join(args) or "checkpoint")
            print("saved checkpoint {}".format(name))
        elif command == "list":
            rows = names()
            for name, date, subject in rows:
                print("{}  {}  {}".format(name, date[:19], subject))
            if not rows:
                print("no checkpoints yet")
        elif command == "diff":
            target = resolve(args[0] if args else None)
            current = snapshot_tree(root)
            out = git(["-C", root, "diff", "--stat", PREFIX + target, current])
            print(out.rstrip() or "no changes since {}".format(target))
        elif command == "restore":
            if not args or args[0].startswith("-"):
                raise RuntimeError("usage: checkpoint.py restore NAME --yes")
            if "--yes" not in args:
                target = resolve(args[0])
                print("This rewrites files in the working tree from {}.".format(target))
                print("Nothing is deleted, and the current state is saved first. Add --yes to go ahead.")
                return 1
            target, backup, added = restore(root, args[0])
            print("restored {}; previous state saved as {}".format(target, backup))
            if added:
                print("files created since the checkpoint were left in place:")
                for path in added:
                    print("  " + path)
        else:
            print("usage: checkpoint.py save [MESSAGE] | list | diff [NAME] | restore NAME --yes", file=sys.stderr)
            return 2
    except RuntimeError as error:
        print("checkpoint: {}".format(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
