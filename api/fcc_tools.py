"""Two buttons for the /fcc page: test every configured model, and restart the gateway.

Both only answer the same device (see `local_page`) and need the page's one-time token.

* Test: sends one tiny request (about 20 tokens) to each distinct model of the tiers,
  through the gateway itself with that model pinned and fallback off, so a result is
  about that model alone. Models in cooldown or refused as not free are not called.
* Restart: re-reads `~/.config/fcc/secrets.env` and `models.env` into the environment
  and re-executes the same command. The process id stays the same, so `fcc-start`
  keeps supervising it. Requests in flight are dropped.
"""

import asyncio
import base64
import html
import os
import struct
import sys
import time
import zlib
from collections.abc import MutableMapping

import httpx
from fastapi import APIRouter, Depends, Request

from config.settings import Settings

from .dependencies import get_settings
from .local_page import (
    STYLE,
    check_local,
    new_token,
    page_response,
    read_env_file,
    read_form,
    redirect,
    use_token,
)
from .routes import models_summary_data
from .secrets_page import SECRETS, secrets_path

router = APIRouter()

MAX_MODELS = 12
CONCURRENCY = 3
TIMEOUT_SECONDS = 60.0
RESTART_DELAY_SECONDS = 1.0
MANAGED_VARIABLE = "FCC_MANAGED_ENV"

_PROMPT = "Reply with the single word: ok"
_IMAGE_PROMPT = "What colour is this square? Answer with one word."
_IMAGE_COLOUR = "red"
_BY_CODE = {
    401: "key rejected",
    402: "needs payment (not free)",
    403: "key rejected",
    404: "model not found",
    413: "request too large",
    429: "rate limited",
}


def status_for(code: int, message: str) -> str:
    """A short reason for a failed answer."""
    if code in _BY_CODE:
        return _BY_CODE[code]
    if code >= 500:
        return "provider busy or down"
    return "error"


def solid_png(size: int = 32, rgb: tuple[int, int, int] = (220, 20, 20)) -> bytes:
    """A small solid-colour PNG, built without any imaging library."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    row = b"\x00" + bytes(rgb) * size
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(row * size))
        + chunk(b"IEND", b"")
    )


def models_to_test(settings: Settings) -> list[dict]:
    """The distinct models of all tiers, first appearance first."""
    seen: dict[str, dict] = {}
    for entries in models_summary_data(settings)["tiers"].values():
        for entry in entries:
            seen.setdefault(entry["model"], entry)
    return list(seen.values())[:MAX_MODELS]


async def _ping(
    client: httpx.AsyncClient, token: str, entry: dict
) -> tuple[str, str, float]:
    """(result, detail, seconds) for one model."""
    model = entry["model"]
    if not entry["free"]:
        return "skipped", "refused: not a free model", 0.0
    if entry["cooldown_seconds"]:
        return "skipped", f"cooling down {entry['cooldown_seconds']}s", 0.0
    started = time.monotonic()
    try:
        response = await client.post(
            "/v1/messages",
            headers={
                "x-api-key": f"{token}:{model}",
                "x-fcc-no-fallback": "1",
                "anthropic-version": "2023-06-01",
            },
            json={
                "model": "claude-sonnet",
                "max_tokens": 16,
                "stream": False,
                "messages": [{"role": "user", "content": _PROMPT}],
            },
        )
    except httpx.TimeoutException:
        return "failed", "timed out", time.monotonic() - started
    except httpx.HTTPError as error:
        return "failed", str(error)[:120], time.monotonic() - started
    seconds = time.monotonic() - started
    if response.status_code == 200:
        return "works", "", seconds
    try:
        message = str(response.json().get("error", {}).get("message", ""))
    except ValueError:
        message = ""
    reason = status_for(response.status_code, message)
    return "failed", f"{reason}: {message}"[:160], seconds


async def _sees_images(client: httpx.AsyncClient, token: str, model: str) -> str:
    """ "yes" if the model names the colour of a test image, "no" if it cannot see it."""
    image = base64.b64encode(solid_png()).decode()
    try:
        response = await client.post(
            "/v1/messages",
            headers={
                "x-api-key": f"{token}:{model}",
                "x-fcc-no-fallback": "1",
                "anthropic-version": "2023-06-01",
            },
            json={
                "model": "claude-sonnet",
                "max_tokens": 16,
                "stream": False,
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image",
                                "source": {
                                    "type": "base64",
                                    "media_type": "image/png",
                                    "data": image,
                                },
                            },
                            {"type": "text", "text": _IMAGE_PROMPT},
                        ],
                    }
                ],
            },
        )
    except httpx.HTTPError:
        return "error"
    if response.status_code != 200:
        return "error"
    try:
        blocks = response.json().get("content", [])
    except ValueError:
        return "error"
    text = " ".join(str(b.get("text", "")) for b in blocks if isinstance(b, dict))
    return "yes" if _IMAGE_COLOUR in text.lower() else "no"


async def check_models(
    app, settings: Settings
) -> list[tuple[str, str, str, float, str]]:
    """(model, result, detail, seconds, sees images) for every model, in order."""
    entries = models_to_test(settings)
    limit = asyncio.Semaphore(CONCURRENCY)
    transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 1))
    async with httpx.AsyncClient(
        transport=transport, base_url="http://127.0.0.1", timeout=TIMEOUT_SECONDS
    ) as client:

        async def one(entry: dict) -> tuple[str, str, str, float, str]:
            token = settings.proxy_auth_token
            async with limit:
                result, detail, seconds = await _ping(client, token, entry)
                sees = (
                    await _sees_images(client, token, entry["model"])
                    if result == "works"
                    else "-"
                )
            return entry["model"], result, detail, seconds, sees

        return list(await asyncio.gather(*(one(e) for e in entries)))


def render_results(results: list[tuple[str, str, str, float, str]]) -> str:
    rows = "".join(
        f"<tr><td>{html.escape(model)}</td>"
        f'<td class="{"note" if result == "works" else "err" if result == "failed" else ""}">'
        f"{html.escape(result)}</td><td>{seconds:.1f}s</td>"
        f"<td>{html.escape(sees)}</td><td>{html.escape(detail)}</td></tr>"
        for model, result, detail, seconds, sees in results
    )
    table = (
        "<table><tr><th>model</th><th>result</th><th>time</th><th>sees images</th><th>detail</th></tr>"
        f"{rows}</table>"
        if rows
        else "<small>No models are configured.</small>"
    )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>Model test</title><style>{STYLE}</style></head><body>"
        f'<h1>Model test</h1><div class="card">{table}</div>'
        "<p><small>One tiny request per model (plus one with a small test image for "
        "models that work), without fallback. A rate limited model may still work "
        "later. It counts against your free quota.</small></p>"
        '<p><a href="/fcc">Back</a></p></body></html>'
    )


@router.post("/fcc/health")
async def health_check(request: Request, settings: Settings = Depends(get_settings)):
    check_local(request)
    form = await read_form(request)
    if not use_token(form.get("token", "")):
        return redirect("/fcc", err="bad_token")
    return page_response(render_results(await check_models(request.app, settings)))


def _managed() -> tuple[tuple, set[str]]:
    """The two env files and the names the pages may write to them."""
    from .fcc_page import FIELDS, models_path  # fcc_page imports this module

    return (secrets_path(), models_path()), {s.name for s in SECRETS} | {
        f.name for f in FIELDS
    }


def reload_env_files(target: MutableMapping[str, str] | None = None) -> None:
    """Apply the two env files to the environment, like `fcc-start` does at launch.

    A name that was in a file at the last start but is gone now is removed, so the
    value in `.env` applies again. `FCC_MANAGED_ENV` remembers those names.
    """
    environ: MutableMapping[str, str] = os.environ if target is None else target
    files, names = _managed()
    current: dict[str, str] = {}
    for path in files:
        current.update({k: v for k, v in read_env_file(path).items() if k in names})
    previous = {n for n in environ.get(MANAGED_VARIABLE, "").split(",") if n}
    for name in previous - current.keys():
        environ.pop(name, None)
    environ.update(current)
    environ[MANAGED_VARIABLE] = ",".join(sorted(current))


def _exec_self() -> None:
    """Replace this process with a fresh run of the same command."""
    sys.stdout.flush()
    sys.stderr.flush()
    os.execv(sys.executable, [sys.executable, *sys.orig_argv[1:]])


def _restart() -> None:
    reload_env_files()
    _exec_self()


def _schedule(callback) -> None:
    """Run `callback` shortly, after the "restarting" page has been sent."""
    asyncio.get_running_loop().call_later(RESTART_DELAY_SECONDS, callback)


def render_restarting() -> str:
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta http-equiv="refresh" content="8;url=/fcc">'
        f"<title>Restarting</title><style>{STYLE}</style></head><body>"
        '<h1>Restarting</h1><div class="card"><p>The gateway is restarting. '
        "This page reloads in a few seconds.</p>"
        "<small>Claude Code requests running right now are dropped; it retries. "
        "If the page does not come back, close Claude and run fcc again.</small>"
        '</div><p><a href="/fcc">Open the control page</a></p></body></html>'
    )


@router.post("/fcc/restart")
async def restart_gateway(request: Request):
    check_local(request)
    form = await read_form(request)
    if not use_token(form.get("token", "")):
        return redirect("/fcc", err="bad_token")
    _schedule(_restart)
    return page_response(render_restarting())


def page_buttons() -> str:
    """The two forms for the bottom of /fcc."""
    return "".join(
        f'<form class="card" method="post" action="{action}"><h2>{title}</h2>'
        f"<small>{help_text}</small>"
        f'<input type="hidden" name="token" value="{new_token()}">'
        f'<div class="row"><button>{button}</button></div></form>'
        for action, title, help_text, button in (
            (
                "/fcc/health",
                "Test models",
                "Sends a tiny text request, and a tiny test image, to each model in the tiers above.",
                "Test all models",
            ),
            (
                "/fcc/restart",
                "Restart",
                "Applies saved changes and new keys. Running requests are dropped.",
                "Restart gateway",
            ),
        )
    )
