"""Requests and tokens used per model today, for the status line and /fcc/usage.

Counts are the gateway's own (this gateway only, not other apps using the same key)
and reset at 00:00 UTC. Limits are shown only where a provider's limit is known.
"""

import atexit
import contextlib
import json
import os
import time
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

WINDOW_SECONDS = 60.0
SAVE_INTERVAL = 2.0  # seconds; counts are informational, so writes are batched


@dataclass(frozen=True)
class Limit:
    """A provider's free-plan limit. scope: `model` counts per model, `account` all."""

    requests_per_day: int | None = None
    tokens_per_minute: int | None = None
    scope: str = "model"


class UsageTracker:
    def __init__(self, path: str | Path | None = None) -> None:
        self._path = Path(path) if path else None
        self._day = self._today()
        self._models: dict[str, dict[str, int]] = {}
        self._recent: dict[str, deque[tuple[float, int]]] = {}
        self._dirty = False
        self._last_save = float("-inf")
        self._load()

    @staticmethod
    def _today() -> str:
        return datetime.now(UTC).strftime("%Y-%m-%d")

    def attach(self, path: str | Path) -> None:
        """Keep today's counts in a file so they survive a restart."""
        self._path = Path(path)
        self._load()
        atexit.register(self.flush)

    def _load(self) -> None:
        if not self._path or not self._path.exists():
            return
        try:
            saved = json.loads(self._path.read_text())
        except OSError, ValueError:
            return
        if isinstance(saved, dict) and saved.get("day") == self._day:
            models = saved.get("models")
            if isinstance(models, dict):
                self._models = models

    def _save(self) -> None:
        """Write at most every SAVE_INTERVAL seconds; flush() writes what is pending."""
        if not self._path:
            return
        self._dirty = True
        if time.monotonic() - self._last_save >= SAVE_INTERVAL:
            self.flush()

    def flush(self) -> None:
        """Write the counts now (atomically, so a crash never leaves a half file)."""
        if not self._path or not self._dirty:
            return
        self._dirty = False
        self._last_save = time.monotonic()
        # usage numbers are informational; never fail a request over them
        with contextlib.suppress(OSError):
            temp = self._path.with_name(self._path.name + ".tmp")
            temp.write_text(json.dumps({"day": self._day, "models": self._models}))
            os.replace(temp, self._path)

    def _roll_day(self) -> None:
        today = self._today()
        if today != self._day:
            self._day = today
            self._models = {}

    def record(
        self,
        model: str,
        input_tokens: int = 0,
        output_tokens: int = 0,
        *,
        failed: bool = False,
    ) -> None:
        """Count one finished request (or one failed attempt) for `provider/model`."""
        self._roll_day()
        entry = self._models.setdefault(
            model, {"requests": 0, "errors": 0, "input_tokens": 0, "output_tokens": 0}
        )
        if failed:
            entry["errors"] += 1
        else:
            entry["requests"] += 1
            entry["input_tokens"] += input_tokens
            entry["output_tokens"] += output_tokens
            window = self._recent.setdefault(model, deque())
            window.append((time.monotonic(), input_tokens + output_tokens))
        self._save()

    def _tokens_last_minute(self, model: str) -> int:
        window = self._recent.get(model)
        if not window:
            return 0
        cutoff = time.monotonic() - WINDOW_SECONDS
        while window and window[0][0] < cutoff:
            window.popleft()
        return sum(tokens for _, tokens in window)

    def snapshot(self, limits: dict[str, Limit]) -> dict[str, Any]:
        """Usage per model and per provider, with `left` where the limit is known."""
        self._roll_day()
        models: dict[str, Any] = {}
        providers: dict[str, dict[str, Any]] = {}
        for name, entry in sorted(self._models.items()):
            provider = name.split("/", 1)[0]
            limit = limits.get(provider)
            row: dict[str, Any] = {
                **entry,
                "tokens": entry["input_tokens"] + entry["output_tokens"],
            }
            minute = self._tokens_last_minute(name)
            row["tokens_last_minute"] = minute
            if limit and limit.tokens_per_minute:
                row["tokens_per_minute_left"] = max(limit.tokens_per_minute - minute, 0)
            if limit and limit.requests_per_day and limit.scope == "model":
                row["requests_left"] = max(
                    limit.requests_per_day - entry["requests"], 0
                )
            models[name] = row
            total = providers.setdefault(
                provider, {"requests": 0, "errors": 0, "tokens": 0}
            )
            total["requests"] += entry["requests"]
            total["errors"] += entry["errors"]
            total["tokens"] += row["tokens"]
        for provider, total in providers.items():
            limit = limits.get(provider)
            if limit and limit.requests_per_day and limit.scope == "account":
                total["requests_left"] = max(
                    limit.requests_per_day - total["requests"], 0
                )
        return {"day": self._day, "models": models, "providers": providers}


USAGE = UsageTracker()
