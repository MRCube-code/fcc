#!/usr/bin/env python3
"""Take screenshots of a page with headless Chromium, at phone and desktop widths.

Usage: shot.py URL [--widths 390,1280] [--out DIR] [--wait SECONDS]

URL is an http(s) address (a local dev server such as http://localhost:5173 is fine) or a
path to a local .html file inside the current folder. Prints one line per image; then read
each PNG with the Read tool so a vision model can look at it.

The browser is found as: $CHROMIUM, chromium, chromium-browser, google-chrome. On this
phone setup `apt install chromium` gives /usr/bin/chromium. The gateway's own pages
(port 8082) and URLs with a user name or password are refused.
Standard library only, Python 3.9+.
"""

import argparse
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

BLOCKED_PORTS = {8082}
HEIGHTS = {390: 844}  # a phone is tall; other widths use DEFAULT_HEIGHT
DEFAULT_HEIGHT = 800
TIMEOUT_SECONDS = 90


def find_browser(environ=None):
    environ = os.environ if environ is None else environ
    if environ.get("CHROMIUM"):
        return environ["CHROMIUM"]
    for name in ("chromium", "chromium-browser", "google-chrome", "chrome"):
        found = shutil.which(name)
        if found:
            return found
    return None


def check_target(target, cwd=None):
    """(url, None) for a target that may be photographed, or (None, reason)."""
    cwd = Path(cwd or os.getcwd()).resolve()
    if target.startswith("-"):
        return None, "that does not look like a URL or a file"
    parsed = urlparse(target)
    if parsed.scheme in ("http", "https"):
        if parsed.username or parsed.password:
            return None, "URLs with a user name or password are refused"
        if not parsed.hostname:
            return None, "the URL has no host name"
        try:
            port = parsed.port
        except ValueError:
            return None, "the URL has a bad port"
        if port in BLOCKED_PORTS:
            return None, f"port {port} is the gateway; its pages are not photographed"
        return target, None
    if parsed.scheme in ("", "file"):
        path = Path(parsed.path if parsed.scheme == "file" else target)
        path = (cwd / path).resolve() if not path.is_absolute() else path.resolve()
        if cwd != path and cwd not in path.parents:
            return None, "local files must be inside the current folder"
        if not path.is_file():
            return None, f"{path} is not a file"
        return path.as_uri(), None
    return None, "only http, https and local .html files are allowed"


def height_for(width):
    return HEIGHTS.get(width, DEFAULT_HEIGHT)


def shoot(browser, url, width, out_file, wait):
    """Run the browser once; returns None on success or a message."""
    command = [
        browser,
        "--headless",
        "--no-sandbox",
        "--disable-gpu",
        "--hide-scrollbars",
        f"--window-size={width},{height_for(width)}",
        f"--virtual-time-budget={int(wait * 1000)}",
        f"--screenshot={out_file}",
        url,
    ]
    try:
        run = subprocess.run(
            command, capture_output=True, text=True, timeout=TIMEOUT_SECONDS
        )
    except subprocess.TimeoutExpired:
        return f"timed out after {TIMEOUT_SECONDS}s"
    except OSError as error:
        return str(error)
    if not Path(out_file).is_file() or Path(out_file).stat().st_size == 0:
        tail = (run.stderr or "").strip().splitlines()[-3:]
        return "no screenshot was written. " + " | ".join(tail)
    return None


def main(argv):
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("target")
    parser.add_argument("--widths", default="390,1280")
    parser.add_argument("--out", default=".fcc-shots")
    parser.add_argument("--wait", type=float, default=3.0)
    args = parser.parse_args(argv[1:])

    if not math.isfinite(args.wait) or not 0 <= args.wait <= 60:
        print("refused: --wait must be between 0 and 60 seconds")
        return 1
    try:
        widths = [int(w) for w in args.widths.split(",") if w.strip()]
    except ValueError:
        print("refused: --widths must be numbers like 390,1280")
        return 1
    if not widths or any(not 200 <= w <= 3000 for w in widths) or len(widths) > 4:
        print("refused: give 1 to 4 widths between 200 and 3000")
        return 1
    url, problem = check_target(args.target)
    if problem:
        print("refused: " + problem)
        return 1
    browser = find_browser()
    if not browser:
        print(
            "No Chromium found. Install one (Debian: apt install chromium) or set "
            "CHROMIUM to its path."
        )
        return 1

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    failed = 0
    for width in widths:
        file = out / f"shot-{width}.png"
        file.unlink(missing_ok=True)
        problem = shoot(browser, url, width, str(file), args.wait)
        if problem:
            failed += 1
            print(f"{width}px: failed: {problem}")
        else:
            print(f"{width}px: {file} ({file.stat().st_size // 1024} KB)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
