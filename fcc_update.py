#!/usr/bin/env python3
"""Update fcc in place from its GitHub repository, without reinstalling.

    fcc update            download and apply the latest version
    fcc update --check    only say whether there is one
    fcc update --force    also replace files you changed yourself (they are backed up)
    fcc update --undo     put back what the last update replaced

Also run by /update inside Claude Code. fcc only *checks* by itself (every 12 hours);
nothing is installed until you ask. It works for git clones and unzipped copies alike:
it downloads the repository's zip and replaces the files that differ. Keys, `.env` and
your settings are never touched, and every replaced file is kept in a backup folder.

Standard library only, and parses on Python 3.9+.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

REPO = Path(__file__).resolve().parent
CHECK_EVERY = 12 * 3600
MAX_BYTES = 50 * 1024 * 1024
# yours: never written, never removed
PRIVATE = (".env", ".claude/settings.local.json", ".claude/fcc-mode.json")
# shipped once, then yours (`fcc --mode` edits this one)
KEEP_IF_PRESENT = (".claude/settings.json",)


def source() -> str:
    return os.environ.get("FCC_UPDATE_REPO") or "MRCube-code/fcc"


def cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    # one state per install, so two copies of fcc do not confuse each other
    key = hashlib.sha256(str(REPO).encode()).hexdigest()[:8]
    return Path(base) / "fcc" / ("update-" + key)


def load_state() -> dict:
    try:
        data = json.loads((cache_dir() / "state.json").read_text(encoding="utf-8"))
    except Exception:  # missing or damaged: start again
        return {}
    return data if isinstance(data, dict) else {}


def save_state(state: dict) -> None:
    cache_dir().mkdir(parents=True, exist_ok=True)
    tmp = cache_dir() / "state.tmp"
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    os.replace(tmp, cache_dir() / "state.json")


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "fcc-update"})
    with urllib.request.urlopen(request, timeout=30) as response:
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("download is larger than expected")
    return data


def latest_sha() -> str:
    """The newest commit. The API has an hourly limit (shared on mobile networks), so
    ask git when it refuses."""
    url = f"https://api.github.com/repos/{source()}/commits/main"
    try:
        sha = str(json.loads(fetch(url))["sha"])
    except Exception:  # limit reached, blocked or offline
        try:
            remote = f"https://github.com/{source()}.git"
            out = subprocess.run(
                ["git", "ls-remote", remote, "refs/heads/main"],
                capture_output=True,
                timeout=30,
                check=True,
                env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
            ).stdout.decode()
            sha = out.split()[0]
        except Exception:
            raise OSError("could not reach GitHub") from None
    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError("unexpected answer from GitHub")
    return sha


def read_archive(data: bytes) -> dict:
    """{relative path: (content, executable)} of a GitHub zip (one top folder)."""
    files = {}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if sum(i.file_size for i in archive.infolist()) > MAX_BYTES:
            raise ValueError("download is larger than expected")
        for info in archive.infolist():
            parts = PurePosixPath(info.filename).parts[1:]
            mode = info.external_attr >> 16
            if info.is_dir() or not parts or (mode & 0o170000) == 0o120000:
                continue  # folders and links
            if any(p in ("..", ".git") or ":" in p or "\\" in p for p in parts):
                raise ValueError("unsafe path in download: " + info.filename)
            files["/".join(parts)] = (archive.read(info), bool(mode & 0o111))
    if "fcc_update.py" not in files or "server.py" not in files:
        raise ValueError("download does not look like fcc")
    return files


def digest(data: bytes) -> str:
    # line endings differ between a Windows checkout and the zip; that is not a change
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def git_changed() -> set:
    """Tracked files with local edits, for a clone that was never updated by us."""
    if not (REPO / ".git").exists():
        return set()
    try:
        out = subprocess.run(
            ["git", "-C", str(REPO), "diff", "--name-only", "-z", "HEAD"],
            capture_output=True,
            timeout=30,
            check=True,
        ).stdout
    except Exception:  # no git, broken checkout
        return set()
    return set(out.decode("utf-8", "replace").split("\0")) - {""}


def plan(files: dict, manifest: dict) -> tuple:
    """(to write, to remove, of those the ones you edited)."""
    write, remove, edited = [], [], []
    dirty = None if manifest else git_changed()
    for name, (content, _) in sorted(files.items()):
        if name in PRIVATE:
            continue
        path = REPO / name
        if not path.is_file():
            write.append(name)
            continue
        local = digest(path.read_bytes())
        if local == digest(content) or name in KEEP_IF_PRESENT:
            continue
        write.append(name)
        if (manifest.get(name, local) != local) if manifest else (name in dirty):
            edited.append(name)
    for name, known in sorted(manifest.items()):
        path = REPO / name
        if name in files or name in PRIVATE or name in KEEP_IF_PRESENT:
            continue
        # only remove what we installed and you did not change
        if path.is_file() and digest(path.read_bytes()) == known:
            remove.append(name)
    return write, remove, edited


def replace(path: Path, content: bytes, executable: bool) -> None:
    """Atomic, so a running script (fcc-start is read while it runs) is not cut up."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".fcc-new")
    tmp.write_bytes(content)
    if executable and os.name != "nt":
        tmp.chmod(0o755)
    os.replace(tmp, path)


def apply(files: dict, write: list, remove: list) -> Path:
    backup = cache_dir() / "backups" / time.strftime("%Y%m%d-%H%M%S")
    created = []
    backup.mkdir(parents=True, exist_ok=True)
    try:
        for name in write + remove:
            path = REPO / name
            if path.is_file():
                replace(backup / "files" / name, path.read_bytes(), os.access(path, 1))
            else:
                created.append(name)
        (backup / "created.json").write_text(json.dumps(created), encoding="utf-8")
        for name in write:
            replace(REPO / name, *files[name])
        for name in remove:
            (REPO / name).unlink()
    except BaseException:
        restore(backup)  # half an update is worse than none
        raise
    return backup


def restore(backup: Path) -> int:
    count = 0
    saved = backup / "files"
    for path in saved.rglob("*"):
        if path.is_file():
            name = path.relative_to(saved)
            replace(REPO / name, path.read_bytes(), os.access(path, 1))
            count += 1
    with contextlib.suppress(Exception):
        for name in json.loads((backup / "created.json").read_text(encoding="utf-8")):
            with contextlib.suppress(FileNotFoundError):
                (REPO / name).unlink()
                count += 1
    return count


def look() -> dict:
    """Ask GitHub for the newest version and record the answer."""
    state = load_state()
    state["checked"] = time.time()
    save_state(state)  # also throttles retries while offline
    latest = latest_sha()
    if latest != state.get("installed"):
        files = read_archive(fetch(archive_url(latest)))
        write, remove, _ = plan(files, state.get("files") or {})
        if write or remove:
            state["available"] = latest
            state["count"] = len(write) + len(remove)
        else:  # already identical (fresh install)
            remember(state, latest, files)
    else:
        state.pop("available", None)
    save_state(state)
    return state


def archive_url(sha: str) -> str:
    return f"https://github.com/{source()}/archive/{sha}.zip"


def remember(state: dict, sha: str, files: dict) -> None:
    state["installed"] = sha
    state["files"] = {n: digest(c) for n, (c, _) in files.items() if n not in PRIVATE}
    state.pop("available", None)
    state.pop("count", None)


def update(force: bool = False) -> int:
    latest = latest_sha()
    files = read_archive(fetch(archive_url(latest)))
    state = load_state()
    write, remove, edited = plan(files, state.get("files") or {})
    if edited and not force:
        print("You changed these files, so nothing was updated:")
        print("\n".join("  " + name for name in edited))
        print("`fcc update --force` replaces them and keeps your versions as a backup.")
        return 1
    state["checked"] = time.time()
    if write or remove:
        backup = apply(files, write, remove)
        state["backup"] = str(backup)
        state["previous"] = {
            k: state.get(k) for k in ("installed", "files") if state.get(k)
        }
        print(f"Updated {len(write + remove)} file(s). Old versions: {backup}")
        print("Close and reopen fcc (fcc --restart) to use the new version.")
    else:
        print("fcc is up to date.")
    remember(state, latest, files)
    save_state(state)
    return 0


def undo() -> int:
    state = load_state()
    backup = Path(state.get("backup") or "")
    if not state.get("backup") or not backup.is_dir():
        print("There is no update to undo.")
        return 1
    print(f"Restored {restore(backup)} file(s).")
    previous = state.pop("previous", {})
    state.pop("backup", None)
    for key in ("installed", "files"):
        state.pop(key, None)
    state.update(previous)
    save_state(state)
    return 0


def enabled() -> bool:
    return os.environ.get("FCC_UPDATE_CHECK", "1").lower() not in ("0", "false", "no")


def due(state: dict) -> bool:
    age = time.time() - float(state.get("checked") or 0)
    return enabled() and not 0 <= age < CHECK_EVERY


def message(state: dict) -> str:
    if not state.get("available"):
        return ""
    return "An fcc update is available. Type /update in Claude Code, or run: fcc update"


def notify() -> None:
    """At start: show the last answer and, every 12 hours, ask again in the background."""
    state = load_state()
    if message(state):
        print(message(state))
    if due(state):
        kwargs = {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }
        if os.name == "nt":
            kwargs["creationflags"] = 0x00000008 | 0x00000200  # detached
        else:
            kwargs["start_new_session"] = True
        with contextlib.suppress(OSError):
            subprocess.Popen([sys.executable, str(__file__), "--background"], **kwargs)


def watch() -> None:
    """For a gateway that stays up for days: check again when 12 hours have passed."""

    def loop() -> None:
        while True:
            time.sleep(600)
            with contextlib.suppress(Exception):
                if due(load_state()):
                    look()

    if enabled():
        threading.Thread(target=loop, name="fcc-update-check", daemon=True).start()


def main(argv: list) -> int:
    action = argv[0] if argv else ""
    try:
        if action in ("", "--force"):
            return update(force=action == "--force")
        if action == "--check":
            state = look()
            print(message(state) or "fcc is up to date.")
            return 0
        if action == "--undo":
            return undo()
        if action == "--notify":
            notify()
            return 0
        if action == "--background":
            with contextlib.suppress(Exception):
                look()
            return 0
    except Exception as error:  # offline, GitHub limit, disk full
        print(f"fcc update failed: {error}", file=sys.stderr)
        return 1
    print("usage: fcc update [--check | --force | --undo]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
