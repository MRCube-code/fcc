#!/usr/bin/env python3
"""Claude Code status line: model, context used, and today's free-tier usage.

Claude Code pipes a JSON description of the session to stdin; the usage numbers come
from the gateway's /fcc/usage. If the gateway can't be reached the line still prints.
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
import tempfile
import time
import urllib.request


def short(count: float) -> str:
    if count >= 1_000_000:
        return f"{count / 1_000_000:.1f}M"
    if count >= 1000:
        return f"{count / 1000:.1f}k"
    return str(int(count))


CACHE = os.path.join(tempfile.gettempdir(), "fcc-usage-cache.json")
CACHE_SECONDS = 5


def read_cache() -> tuple[float, dict] | None:
    try:
        with open(CACHE) as handle:
            saved = json.load(handle)
        return float(saved["time"]), dict(saved["usage"])
    except Exception:  # a missing or damaged cache just means: fetch again
        return None


def fetch_usage() -> tuple[dict | None, bool]:
    """Return (usage, stale). Recent numbers are reused; old ones cover a slow gateway."""
    cached = read_cache()
    if cached and time.time() - cached[0] < CACHE_SECONDS:
        return cached[1], False
    usage = fetch_live()
    if usage is not None:
        with contextlib.suppress(OSError), open(CACHE, "w") as handle:
            json.dump({"time": time.time(), "usage": usage}, handle)
        return usage, False
    return (cached[1], True) if cached else (None, False)


def fetch_live() -> dict | None:
    base = os.environ.get("ANTHROPIC_BASE_URL", "http://127.0.0.1:8082").rstrip("/")
    token = os.environ.get("ANTHROPIC_AUTH_TOKEN", "")
    request = urllib.request.Request(f"{base}/fcc/usage")
    request.add_header("x-api-key", token.partition(":")[0])
    try:
        with urllib.request.urlopen(request, timeout=3) as response:
            data = json.load(response)
    except OSError:
        return None
    except ValueError:  # not JSON
        return None
    return data if isinstance(data, dict) else None


def model_label(model: dict) -> str:
    name = str(model.get("display_name") or model.get("id") or "?")
    return name.removeprefix("claude-fcc/")


def provider_part(name: str, row: dict) -> str:
    part = f"{name} {row['requests']}req {short(row['tokens'])}tok"
    if "requests_left" in row:
        part += f" ({row['requests_left']} left)"
    return part


def current_model_part(model_id: str, usage: dict) -> str | None:
    """Per-minute budget for the model picked by name, where a limit is known."""
    prefix = "claude-fcc/"
    if not model_id.startswith(prefix):
        return None
    provider, _, rest = model_id.removeprefix(prefix).partition("/")
    row = usage.get("models", {}).get(f"{provider.replace('_', '')}/{rest}")
    if not row or "tokens_per_minute_left" not in row:
        return None
    return f"{short(row['tokens_per_minute_left'])} tok/min left"


def update_note() -> str:
    """Says so when the last background check found a newer fcc."""
    try:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        sys.path.insert(0, root)
        import fcc_update

        return "update: /update" if fcc_update.load_state().get("available") else ""
    except Exception:  # the status line must print either way
        return ""


def main() -> None:
    try:
        session = json.load(sys.stdin)
    except ValueError:
        session = {}
    if not isinstance(session, dict):
        session = {}
    model = session.get("model")
    model = model if isinstance(model, dict) else {}
    first = [model_label(model)]
    context = session.get("context_window")
    context = context if isinstance(context, dict) else {}
    if isinstance(context.get("used_percentage"), (int, float)):
        first.append(f"ctx {context['used_percentage']:.0f}%")
    note = update_note()
    if note:
        first.append(note)
    print(" · ".join(first))

    usage, stale = fetch_usage()
    if usage is None:
        print("usage unavailable (gateway down or wrong token)")
        return
    providers = usage.get("providers") or {}
    parts = [provider_part(name, row) for name, row in providers.items()]
    extra = current_model_part(str(model.get("id", "")), usage)
    if extra:
        parts.append(extra)
    suffix = " (old)" if stale else ""
    print("today " + (" | ".join(parts) if parts else "no requests yet") + suffix)


if __name__ == "__main__":
    main()
