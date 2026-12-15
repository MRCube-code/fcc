"""Safety rules for the phone tools. Pure functions, no device access.

Works with Python 3.9 or newer (Debian's python3 may be older than the project's).
"""

import hashlib
import hmac
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from urllib.parse import urlsplit

# Substrings of Android package names. The tools refuse to launch these apps, and
# refuse to tap or type while one of them is in the foreground.
DEFAULT_BLOCKED = (
    # money and wallets
    "wallet", "bank", "paisa", "paypal", "payoneer", "wise", "bkash", "nagad",
    "rocket", "upay", "binance", "coinbase", "metamask", "trustwallet",
    # passwords and logins
    "authenticator", "authy", "keepass", "bitwarden", "lastpass", "1password",
    "dashlane", "password", "vault",
    # the phone itself
    "com.android.settings", "packageinstaller", "permissioncontroller",
    "com.android.systemui", "securitycenter", "com.miui.securitycenter",
    "com.android.vending", "dialer", "telecom", "contacts", "mms",
    # messages and mail: anything that sends as the owner
    "messaging", "messenger", "whatsapp", "telegram", "discord", "signal",
    "viber", "gmail", "android.gm", "outlook", "mail", "securesms", "facebook",
    "instagram", "twitter", "snapchat",
)  # fmt: skip

DEFAULT_HOSTS = (
    "github.com",
    "raw.githubusercontent.com",
    "objects.githubusercontent.com",
    "pypi.org",
    "files.pythonhosted.org",
    "registry.npmjs.org",
    "huggingface.co",
)

MAX_ARM_MINUTES = 60


def is_blocked(package, extra=()):
    name = (package or "").lower()
    return any(part.lower() in name for part in tuple(DEFAULT_BLOCKED) + tuple(extra))


_FOCUS = re.compile(r"\b([A-Za-z][\w.]*)/[\w.$]+")


def parse_foreground(dumpsys_text):
    """Package of the app in front, from `dumpsys window` or `dumpsys activity`."""
    for marker in ("mCurrentFocus", "topResumedActivity", "mResumedActivity"):
        for line in dumpsys_text.splitlines():
            if marker in line and "null" not in line:
                found = _FOCUS.search(line)
                if found:
                    return found.group(1)
    return None


def host_allowed(url, allowed=DEFAULT_HOSTS):
    """https only, host must match the allow list exactly, no credentials in the URL."""
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.username or parts.password:
        return False
    return (parts.hostname or "").lower() in {host.lower() for host in allowed}


def is_armed(path, now=None):
    """Device control is on only while the arm file says so and has not expired."""
    try:
        with open(path) as handle:
            until = float(json.load(handle)["until"])
    except (OSError, ValueError, KeyError, TypeError):
        return False
    return (time.time() if now is None else now) < until


def arm_until(minutes, now=None):
    minutes = max(1, min(int(minutes), MAX_ARM_MINUTES))
    return (time.time() if now is None else now) + minutes * 60


_BOUNDS = re.compile(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]")


def compact_ui(xml_text, limit=60):
    """Turn a uiautomator dump into short lines a text-only model can act on."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return ["(screen could not be read)"]
    lines = []
    for node in root.iter("node"):
        label = (node.get("text") or node.get("content-desc") or "").strip()
        clickable = node.get("clickable") == "true"
        if node.get("password") == "true":
            label = "[password field]"
        if not label and not clickable:
            continue
        found = _BOUNDS.search(node.get("bounds") or "")
        if not found:
            continue
        x1, y1, x2, y2 = (int(v) for v in found.groups())
        kind = "tap" if clickable else "text"
        lines.append(
            "%d. %s %s at (%d,%d)"
            % (
                len(lines) + 1,
                kind,
                label[:40] or node.get("class", "?"),
                (x1 + x2) // 2,
                (y1 + y2) // 2,
            )
        )
        if len(lines) >= limit:
            lines.append("... more elements not shown")
            break
    return lines or ["(nothing readable on screen)"]


def _scrypt(pin, salt):
    return hashlib.scrypt(pin.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)


def make_pin_record(pin):
    """Salted scrypt hash of the owner's passphrase; the model never learns the passphrase."""
    if len(pin) < 8:
        raise ValueError("use at least 8 characters")
    salt = os.urandom(16)
    return {"salt": salt.hex(), "hash": _scrypt(pin, salt).hex()}


def check_pin(pin, record):
    try:
        salt = bytes.fromhex(record["salt"])
        expected = bytes.fromhex(record["hash"])
    except (KeyError, TypeError, ValueError):
        return False
    return hmac.compare_digest(_scrypt(pin, salt), expected)
