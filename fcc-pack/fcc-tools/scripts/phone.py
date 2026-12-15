#!/usr/bin/env python3
"""Phone tools for Claude Code on Android (Termux). Python 3.9 or newer, stdlib only.

Level 2, phone-assist (Termux:API, no ADB):  doctor status files notify open clip fetch
Level 3, device control (ADB wireless debugging, needs `phone arm` typed by the owner):
    connect screen shot tap swipe text key launch apps install disarm

Every device action is checked by phone_guard.py and logged to ~/.fcc/phone-actions.log
(the verb and sizes only, never typed text). Fixed verbs only: there is no raw shell.
"""

import getpass
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import phone_guard as guard  # noqa: E402

HOME_DIR = Path(os.environ.get("FCC_HOME", str(Path.home() / ".fcc")))
CONFIG = HOME_DIR / "phone.json"
ARM_FILE = HOME_DIR / "device-control"
LOG_FILE = HOME_DIR / "phone-actions.log"
DOWNLOADS = Path(os.environ.get("FCC_DOWNLOADS", "/sdcard/Download/fcc"))
TERMUX_BIN = "/data/data/com.termux/files/usr/bin"
MAX_DOWNLOAD_BYTES = 200 * 1024 * 1024


class PhoneError(Exception):
    pass


def load_config():
    try:
        return json.loads(CONFIG.read_text())
    except (OSError, ValueError):
        return {}


def log(verb, detail=""):
    HOME_DIR.mkdir(parents=True, exist_ok=True)
    with open(LOG_FILE, "a") as handle:
        handle.write(
            "{} {} {}\n".format(time.strftime("%Y-%m-%d %H:%M:%S"), verb, detail)
        )


def find_tool(name):
    found = shutil.which(name)
    if found:
        return found
    candidate = os.path.join(TERMUX_BIN, name)
    return candidate if os.access(candidate, os.X_OK) else None


def run(args, timeout=30):
    env = dict(os.environ)
    env["PATH"] = env.get("PATH", "") + os.pathsep + TERMUX_BIN
    try:
        done = subprocess.run(
            args, capture_output=True, text=True, timeout=timeout, env=env
        )
    except subprocess.TimeoutExpired:
        raise PhoneError("{} timed out after {}s".format(args[0], timeout))
    except OSError as error:
        raise PhoneError("could not run {}: {}".format(args[0], error))
    return done


def need_termux_api(name):
    path = find_tool(name)
    if not path:
        raise PhoneError(
            "{} not found. Install the Termux:API app, then in Termux run "
            "`pkg install termux-api`. Run `phone doctor` to see what works.".format(
                name
            )
        )
    return path


# ---- level 2: phone-assist -------------------------------------------------


def cmd_doctor(_args):
    checks = []
    for name in ("termux-notification", "termux-open", "termux-clipboard-get", "adb"):
        checks.append((name, find_tool(name)))
    for label, path in checks:
        print("%-22s %s" % (label, path or "NOT FOUND"))
    print(
        "%-22s %s"
        % (
            "downloads folder",
            "writable" if os.access("/sdcard/Download", os.W_OK) else "NOT writable",
        )
    )
    print(
        "%-22s %s" % ("device control", "ARMED" if guard.is_armed(ARM_FILE) else "off")
    )
    cfg = load_config()
    print("%-22s %s" % ("adb port saved", cfg.get("adb_port", "none")))
    probe = find_tool("termux-notification")
    if probe:
        print(
            "Termux:API tools found; if `phone notify hi hi` shows nothing, open the "
            "Termux:API app once and allow notifications."
        )


def cmd_status(_args):
    cmd_doctor(_args)


def cmd_files(args):
    folder = DOWNLOADS if not args else DOWNLOADS / args[0]
    folder = folder.resolve()
    if DOWNLOADS.resolve() not in (folder, *folder.parents):
        raise PhoneError("only the {} folder can be listed".format(DOWNLOADS))
    if not folder.is_dir():
        raise PhoneError("no such folder: {}".format(folder))
    for entry in sorted(folder.iterdir())[:200]:
        size = entry.stat().st_size if entry.is_file() else 0
        print("%s%s  %d bytes" % (entry.name, "/" if entry.is_dir() else "", size))


def cmd_notify(args):
    if len(args) < 2:
        raise PhoneError("usage: phone notify <title> <text>")
    done = run(
        [
            need_termux_api("termux-notification"),
            "--title",
            args[0],
            "--content",
            " ".join(args[1:]),
        ]
    )
    log("notify", "len=%d" % len(" ".join(args)))
    print("sent" if done.returncode == 0 else done.stderr.strip() or "failed")


def cmd_open(args):
    if len(args) != 1:
        raise PhoneError("usage: phone open <https url | file inside Downloads/fcc>")
    target = args[0]
    if target.startswith("https://") or target.startswith("http://"):
        host = urlsplit(target).hostname or ""
        if guard.is_blocked(host):
            raise PhoneError("refused: {} looks like a protected service".format(host))
    else:
        path = Path(target).resolve()
        if DOWNLOADS.resolve() not in path.parents:
            raise PhoneError("files can only be opened from {}".format(DOWNLOADS))
    done = run([need_termux_api("termux-open"), target])
    log("open", target)
    print("opened" if done.returncode == 0 else done.stderr.strip() or "failed")


def cmd_clip(args):
    if args[:1] == ["get"]:
        done = run([need_termux_api("termux-clipboard-get")])
        log("clip-get", "len=%d" % len(done.stdout))
        print(done.stdout)
    elif args[:1] == ["set"] and len(args) > 1:
        done = run([need_termux_api("termux-clipboard-set"), " ".join(args[1:])])
        log("clip-set", "len=%d" % len(" ".join(args[1:])))
        print("copied" if done.returncode == 0 else done.stderr.strip())
    else:
        raise PhoneError("usage: phone clip get | phone clip set <text>")


def cmd_fetch(args):
    if len(args) != 2:
        raise PhoneError("usage: phone fetch <https url> <file name>")
    url, name = args
    cfg = load_config()
    allowed = tuple(guard.DEFAULT_HOSTS) + tuple(cfg.get("extra_hosts", []))
    if not guard.host_allowed(url, allowed):
        raise PhoneError(
            "refused: only https downloads from {}. Add a host to extra_hosts in {} if you trust it.".format(
                ", ".join(allowed), CONFIG
            )
        )
    if "/" in name or name.startswith("."):
        raise PhoneError("file name must be a plain name")
    DOWNLOADS.mkdir(parents=True, exist_ok=True)
    target = DOWNLOADS / name
    digest = hashlib.sha256()
    total = 0
    with urllib.request.urlopen(url, timeout=30) as response, open(target, "wb") as out:
        while True:
            chunk = response.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_DOWNLOAD_BYTES:
                out.close()
                target.unlink()
                raise PhoneError("download is larger than 200 MB; stopped")
            digest.update(chunk)
            out.write(chunk)
    log("fetch", "%s -> %s (%d bytes)" % (urlsplit(url).hostname, name, total))
    print("saved %s (%d bytes) sha256=%s" % (target, total, digest.hexdigest()))
    print("Downloaded files are not run or installed by this tool.")


# ---- level 3: device control ------------------------------------------------


def adb(*args, timeout=30):
    path = find_tool("adb")
    if not path:
        raise PhoneError(
            "adb not found. In Debian: `apt install adb`; see the phone-assist skill."
        )
    serial = load_config().get("adb_serial")
    full = [path] + (["-s", serial] if serial else []) + list(args)
    done = run(full, timeout)
    if done.returncode != 0:
        raise PhoneError((done.stderr or done.stdout).strip() or "adb failed")
    return done.stdout


def require_armed():
    if not guard.is_armed(ARM_FILE):
        raise PhoneError(
            "device control is off. The owner must run `phone arm 30` in a separate "
            "terminal and enter their passphrase (it cannot be done from here)."
        )


def foreground():
    text = adb("shell", "dumpsys", "window")
    package = guard.parse_foreground(text)
    if not package:
        raise PhoneError("cannot tell which app is open; refusing to act")
    if guard.is_blocked(package, load_config().get("extra_blocked", [])):
        raise PhoneError("refused: {} is on the protected list".format(package))
    return package


def need_terminal():
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise PhoneError(
            "this needs a person at a terminal; it is not possible from a script or agent"
        )


def cmd_setpin(_args):
    need_terminal()
    first = getpass.getpass("New arm passphrase (8+ characters, not stored in clear): ")
    if first != getpass.getpass("Again: "):
        raise PhoneError("the two entries differ")
    try:
        record = guard.make_pin_record(first)
    except ValueError as error:
        raise PhoneError(str(error))
    HOME_DIR.mkdir(parents=True, exist_ok=True)
    cfg = load_config()
    cfg["pin"] = record
    CONFIG.write_text(json.dumps(cfg))
    log("setpin")
    print("passphrase saved")


def cmd_arm(args):
    need_terminal()
    record = load_config().get("pin")
    if not record:
        raise PhoneError("set a passphrase first with `phone setpin`")
    minutes = min(int(args[0]) if args else 30, guard.MAX_ARM_MINUTES)
    if not guard.check_pin(getpass.getpass("Arm passphrase: "), record):
        log("arm-refused")
        raise PhoneError("wrong passphrase")
    HOME_DIR.mkdir(parents=True, exist_ok=True)
    ARM_FILE.write_text(json.dumps({"until": guard.arm_until(minutes)}))
    log("arm", "%d min" % minutes)
    print("armed for %d minutes; `phone disarm` stops it earlier" % minutes)


def cmd_disarm(_args):
    if ARM_FILE.exists():
        ARM_FILE.unlink()
    log("disarm")
    print("device control off")


def cmd_connect(args):
    if len(args) != 1 or not args[0].isdigit():
        raise PhoneError("usage: phone connect <wireless debugging port>")
    HOME_DIR.mkdir(parents=True, exist_ok=True)
    cfg = load_config()
    cfg["adb_port"] = int(args[0])
    cfg["adb_serial"] = "localhost:{}".format(args[0])
    CONFIG.write_text(json.dumps(cfg))
    path = find_tool("adb")
    if not path:
        raise PhoneError("adb not found. In Debian: `apt install adb`.")
    done = run([path, "connect", "localhost:{}".format(args[0])])
    log("connect", args[0])
    print((done.stdout or done.stderr).strip())


def cmd_screen(_args):
    require_armed()
    foreground()
    adb("shell", "uiautomator", "dump", "/sdcard/fcc-ui.xml")
    xml_text = adb("shell", "cat", "/sdcard/fcc-ui.xml")
    log("screen")
    print("\n".join(guard.compact_ui(xml_text)))


def cmd_shot(_args):
    require_armed()
    foreground()
    HOME_DIR.mkdir(parents=True, exist_ok=True)
    out = HOME_DIR / ("shot-%d.png" % int(time.time()))
    path = find_tool("adb")
    serial = load_config().get("adb_serial")
    full = [path] + (["-s", serial] if serial else []) + ["exec-out", "screencap", "-p"]
    done = subprocess.run(full, capture_output=True, timeout=30)
    if done.returncode != 0 or not done.stdout:
        raise PhoneError("screenshot failed")
    out.write_bytes(done.stdout)
    log("shot")
    print(out)


def _ints(args, count, usage):
    if len(args) != count or not all(a.lstrip("-").isdigit() for a in args):
        raise PhoneError("usage: " + usage)
    return args


def cmd_tap(args):
    require_armed()
    x, y = _ints(args, 2, "phone tap <x> <y>")
    foreground()
    adb("shell", "input", "tap", x, y)
    log("tap", "{},{}".format(x, y))
    print("tapped")


def cmd_swipe(args):
    require_armed()
    values = _ints(args, 4, "phone swipe <x1> <y1> <x2> <y2>")
    foreground()
    adb("shell", "input", "swipe", *values)
    log("swipe")
    print("swiped")


def cmd_text(args):
    require_armed()
    if not args:
        raise PhoneError("usage: phone text <text>")
    foreground()
    text = " ".join(args).replace(" ", "%s")
    if any(ch in text for ch in "&|;<>()$`\\\"'\n"):
        raise PhoneError("refused: text contains shell characters")
    adb("shell", "input", "text", text)
    log("text", "len=%d" % len(text))
    print("typed")


KEYS = {
    "back": "4",
    "home": "3",
    "enter": "66",
    "recent": "187",
    "up": "19",
    "down": "20",
}


def cmd_key(args):
    require_armed()
    if len(args) != 1 or args[0] not in KEYS:
        raise PhoneError("usage: phone key <{}>".format("|".join(KEYS)))
    foreground()
    adb("shell", "input", "keyevent", KEYS[args[0]])
    log("key", args[0])
    print("ok")


def cmd_apps(_args):
    require_armed()
    names = adb("shell", "pm", "list", "packages", "-3").split()
    extra = load_config().get("extra_blocked", [])
    for line in sorted(names):
        package = line.removeprefix("package:")
        print(
            "{}{}".format(
                package, "  (protected)" if guard.is_blocked(package, extra) else ""
            )
        )


def cmd_launch(args):
    require_armed()
    if len(args) != 1:
        raise PhoneError("usage: phone launch <package name>")
    package = args[0]
    if guard.is_blocked(package, load_config().get("extra_blocked", [])):
        raise PhoneError("refused: {} is on the protected list".format(package))
    adb("shell", "monkey", "-p", package, "-c", "android.intent.category.LAUNCHER", "1")
    log("launch", package)
    print("launched {}".format(package))


def cmd_install(args):
    require_armed()
    if len(args) != 1:
        raise PhoneError("usage: phone install <file name inside Downloads/fcc>")
    apk = (DOWNLOADS / args[0]).resolve()
    if (
        DOWNLOADS.resolve() not in apk.parents
        or apk.suffix != ".apk"
        or not apk.is_file()
    ):
        raise PhoneError("only .apk files inside {} can be installed".format(DOWNLOADS))
    digest = hashlib.sha256(apk.read_bytes()).hexdigest()
    adb("install", "-r", str(apk), timeout=180)
    log("install", "{} sha256={}".format(apk.name, digest))
    print("installed {} sha256={}".format(apk.name, digest))


COMMANDS = {
    "doctor": cmd_doctor, "status": cmd_status, "files": cmd_files, "notify": cmd_notify,
    "open": cmd_open, "clip": cmd_clip, "fetch": cmd_fetch, "arm": cmd_arm,
    "disarm": cmd_disarm, "setpin": cmd_setpin, "connect": cmd_connect, "screen": cmd_screen, "shot": cmd_shot,
    "tap": cmd_tap, "swipe": cmd_swipe, "text": cmd_text, "key": cmd_key,
    "apps": cmd_apps, "launch": cmd_launch, "install": cmd_install,
}  # fmt: skip


def main(argv):
    if not argv or argv[0] not in COMMANDS:
        print("usage: phone <{}> ...".format("|".join(COMMANDS)))
        return 2
    try:
        COMMANDS[argv[0]](argv[1:])
    except PhoneError as error:
        print("phone: {}".format(error))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
