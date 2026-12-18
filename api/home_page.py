"""The home page at `/` and a chat page at `/fcc/chat`.

Open http://127.0.0.1:8082 in a browser on the same device. The home page shows the
state of the gateway and links to every other local page. The chat page talks to the
free models through the gateway itself, so routing, fallback and the free-only check
apply exactly as for Claude Code.

Both pages only answer the same device (see `local_page`). A browser that does not ask
for HTML (Claude Code, curl, health probes) still gets the small JSON status at `/`.
The chat endpoint needs the token embedded in the chat page, which a web page from
another origin cannot read; the gateway's own proxy token never reaches the browser.
"""

import hmac
import html
import json
import secrets as token_lib
from pathlib import Path

import anyio
import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response, StreamingResponse

from config.settings import Settings
from providers.common.keys import split_keys

from .dependencies import get_settings
from .fcc_page import _usage_table
from .fcc_tools import page_buttons
from .local_page import PAGE_CSP, STYLE, check_local, page_response
from .routes import models_summary_data
from .secrets_page import SECRETS

router = APIRouter()

CHAT_TOKEN = token_lib.token_urlsafe(24)
CHAT_JS = Path(__file__).with_name("chat.js").read_text(encoding="utf-8")
CHAT_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'self'; "
    "connect-src 'self'; img-src data:; form-action 'none'; base-uri 'none'"
)
CHAT_TIERS = ("haiku", "sonnet", "opus")
MAX_CHAT_MESSAGES = 60
MAX_CHAT_CHARS = 120_000
MAX_MESSAGE_CHARS = 20_000
CHAT_MAX_TOKENS = 4096
CHAT_TIMEOUT_SECONDS = 300.0

HOME_STYLE = """
body{max-width:900px;margin:0 auto}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}
.tile{display:block;text-decoration:none;color:inherit}.tile h2{color:var(--btn)}
code{background:var(--card);border:1px solid var(--line);border-radius:6px;padding:1px 5px;word-break:break-all}
"""

CHAT_STYLE = """
[hidden]{display:none!important}
body{max-width:none;height:100dvh;box-sizing:border-box;display:flex;flex-direction:column;gap:8px}
header{display:flex;gap:8px;align-items:center;flex-wrap:wrap}header select{flex:1 1 220px}
#log{flex:1;overflow:auto;display:flex;flex-direction:column;gap:8px;padding:4px 0}
.msg{max-width:92%;min-width:0;padding:8px 12px;border-radius:12px;background:var(--card);border:1px solid var(--line);align-self:flex-start;overflow-wrap:anywhere}
.msg.assistant{width:92%}.msg.user{align-self:flex-end;background:var(--btn);color:#fff;border-color:var(--btn)}
.msg.busy:after{content:"\\2026";opacity:.6}
.text{white-space:pre-wrap}.hint{opacity:.7;text-align:center;margin-top:20px}
.code{margin:6px 0}.code pre{margin:0;padding:10px;overflow:auto;background:var(--bg);color:var(--fg);border:1px solid var(--line);border-radius:8px;font-size:.85rem}
.code .copy{display:block;margin:0 0 2px auto;padding:2px 8px;font-size:.75rem;background:var(--line);color:var(--fg)}
form#form{display:flex;gap:8px;align-items:flex-end}form#form textarea{flex:1;font:inherit;padding:10px;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--fg);resize:vertical;min-height:44px;max-height:30vh}
form#form .row{flex-direction:column;flex-wrap:nowrap}
"""


def _is_local(request: Request) -> bool:
    try:
        check_local(request)
    except HTTPException:
        return False
    return True


def _page(title: str, style: str, body: str) -> str:
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{html.escape(title)}</title><style>{STYLE}{style}</style></head>"
        f"<body>{body}</body></html>"
    )


def _key_rows(settings: Settings) -> tuple[str, int]:
    rows = []
    total = 0
    for secret in SECRETS:
        if not secret.field:
            continue
        count = len(split_keys(getattr(settings, secret.field, "") or ""))
        if count:
            total += count
            plural = "s" if count != 1 else ""
            rows.append(f"<li>{html.escape(secret.label)}: {count} key{plural}</li>")
    return "".join(rows), total


def render_home(settings: Settings) -> str:
    summary = models_summary_data(settings)
    rows, total = _key_rows(settings)
    if total:
        keys = f"<ul>{rows}</ul>"
    else:
        keys = (
            "<p class='err'>No API key yet.</p><p>Paste one free key (Groq, "
            "OpenRouter or Gemini) on the <a href='/fcc/secrets'>keys page</a>, "
            "press Save, then Restart gateway below.</p>"
        )
    free_only = "on" if summary["free_models_only"] else "OFF"
    token_hint = "your PROXY_AUTH_TOKEN" if settings.proxy_auth_token else "freecc"
    base = f"http://127.0.0.1:{settings.port}"
    body = (
        "<h1>Free Claude Code</h1>"
        f"<p><small>Gateway running on port {settings.port}. "
        f"Free-only mode: {free_only}.</small></p>"
        '<div class="tiles">'
        '<a class="card tile" href="/fcc/chat"><h2>Chat</h2><small>Talk to any free '
        "model here in the browser.</small></a>"
        '<a class="card tile" href="/fcc"><h2>Models and settings</h2><small>What each '
        "tier uses, change it, usage today.</small></a>"
        '<a class="card tile" href="/fcc/secrets"><h2>API keys</h2><small>Add or remove '
        "free keys. Values are never shown.</small></a>"
        '<a class="card tile" href="/fcc/models"><h2>Model chains (JSON)</h2><small>Free '
        "or refused, keys, cooldowns.</small></a>"
        '<a class="card tile" href="/fcc/usage"><h2>Usage (JSON)</h2><small>Requests and '
        "tokens today.</small></a>"
        '<a class="card tile" href="https://github.com/MRCube-code/fcc"><h2>Docs</h2>'
        "<small>README, issues, updates.</small></a></div>"
        f'<div class="card"><h2>Your keys</h2>{keys}</div>'
        f'<div class="card"><h2>Today</h2>{_usage_table(settings)}</div>'
        f"{page_buttons()}"
        '<div class="card"><h2>Use it from other places</h2>'
        "<ul><li>Terminal or VS Code terminal: type <code>fcc</code></li>"
        f"<li>Any app that speaks the Anthropic API: base URL <code>{base}</code>, "
        f"API key <code>{html.escape(token_hint)}</code></li>"
        f"<li>Pick a model: use the key <code>{html.escape(token_hint)}:provider/model"
        "</code></li></ul></div>"
    )
    return _page("Free Claude Code", HOME_STYLE, body)


def chat_choices(settings: Settings) -> list[tuple[str, str]]:
    """(option value, label): three automatic tiers, then every free configured model."""
    choices = [
        ("tier:haiku", "Automatic: fast (haiku tier)"),
        ("tier:sonnet", "Automatic: balanced (sonnet tier)"),
        ("tier:opus", "Automatic: strongest (opus tier)"),
    ]
    seen: set[str] = set()
    for entries in models_summary_data(settings)["tiers"].values():
        for entry in entries:
            if entry["free"] and entry["model"] not in seen:
                seen.add(entry["model"])
                choices.append((f"model:{entry['model']}", entry["model"]))
    return choices


def render_chat(settings: Settings) -> str:
    options = "".join(
        f'<option value="{html.escape(value)}"'
        f"{' selected' if value == 'tier:sonnet' else ''}>{html.escape(label)}</option>"
        for value, label in chat_choices(settings)
    )
    body = (
        f'<meta name="fcc-token" content="{CHAT_TOKEN}">'
        '<header><a href="/">Home</a>'
        f'<select id="model" aria-label="Model">{options}</select>'
        '<button id="clear" class="x" type="button">Clear</button>'
        '<button id="download" class="x" type="button">Download</button></header>'
        '<main id="log"></main>'
        '<form id="form"><textarea id="input" rows="2" placeholder="Message"></textarea>'
        '<div class="row"><button id="send">Send</button>'
        '<button id="stop" class="x" type="button" hidden>Stop</button></div></form>'
        '<script src="/fcc/chat.js"></script>'
    )
    return _page("Chat", CHAT_STYLE, body)


def parse_chat(data: object, settings: Settings) -> tuple[list[dict], str, str | None]:
    """(messages, Claude model name, pinned provider/model or None); 400 on bad input."""
    if not isinstance(data, dict):
        raise HTTPException(400, "Bad request")
    raw = data.get("messages")
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_CHAT_MESSAGES:
        raise HTTPException(400, "Bad messages")
    messages = []
    total = 0
    for item in raw:
        if not isinstance(item, dict) or item.get("role") not in ("user", "assistant"):
            raise HTTPException(400, "Bad message")
        content = item.get("content")
        if not isinstance(content, str) or not content.strip():
            raise HTTPException(400, "Bad message")
        total += len(content)
        if len(content) > MAX_MESSAGE_CHARS or total > MAX_CHAT_CHARS:
            raise HTTPException(400, "The conversation is too long, press Clear")
        messages.append({"role": item["role"], "content": content})
    if messages[-1]["role"] != "user":
        raise HTTPException(400, "The last message must be yours")
    choice = data.get("model") or "tier:sonnet"
    if not isinstance(choice, str):
        raise HTTPException(400, "Bad model")
    kind, _, name = choice.partition(":")
    if kind == "tier" and name in CHAT_TIERS:
        return messages, f"claude-{name}", None
    if kind == "model" and (f"model:{name}", name) in chat_choices(settings):
        return messages, "claude-sonnet", name
    raise HTTPException(400, "Unknown model")


def new_client(base_url: str) -> httpx.AsyncClient:
    # trust_env off: never send a request to this very machine through a proxy
    return httpx.AsyncClient(
        base_url=base_url,
        timeout=httpx.Timeout(CHAT_TIMEOUT_SECONDS, connect=5.0),
        trust_env=False,
    )


def _error_event(message: str) -> bytes:
    event = {"type": "error", "error": {"message": message}}
    return f"event: error\ndata: {json.dumps(event)}\n\n".encode()


@router.get("/")
async def root(request: Request, settings: Settings = Depends(get_settings)):
    """The home page for a browser on this device, a small JSON status for anyone else."""
    if "text/html" in request.headers.get("accept", "") and _is_local(request):
        return page_response(render_home(settings), PAGE_CSP)
    return {
        "status": "ok",
        "provider": settings.provider_type,
        "model": settings.model,
    }


@router.get("/favicon.ico")
async def favicon():
    return Response(status_code=204)


@router.get("/fcc/chat")
async def chat_page(request: Request, settings: Settings = Depends(get_settings)):
    check_local(request)
    return page_response(render_chat(settings), CHAT_CSP)


@router.get("/fcc/chat.js")
async def chat_script(request: Request):
    check_local(request)
    return Response(
        CHAT_JS,
        media_type="application/javascript",
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.post("/fcc/chat/send")
async def chat_send(request: Request, settings: Settings = Depends(get_settings)):
    check_local(request)
    sent = request.headers.get("x-fcc-chat", "")
    if not hmac.compare_digest(sent.encode(), CHAT_TOKEN.encode()):
        raise HTTPException(403, "Reload the chat page")
    try:
        data = await request.json()
    except ValueError:
        raise HTTPException(400, "Bad request") from None
    messages, claude_model, pinned = parse_chat(data, settings)

    token = settings.proxy_auth_token or "freecc"
    headers = {
        "x-api-key": f"{token}:{pinned}" if pinned else token,
        "anthropic-version": "2023-06-01",
    }
    if pinned:
        # a chosen model answers, or fails visibly; it is never swapped for another
        headers["x-fcc-no-fallback"] = "1"
    payload = {
        "model": claude_model,
        "max_tokens": CHAT_MAX_TOKENS,
        "stream": True,
        "messages": messages,
    }

    client = new_client(f"http://127.0.0.1:{request.url.port or settings.port}")
    try:
        upstream = await client.send(
            client.build_request("POST", "/v1/messages", headers=headers, json=payload),
            stream=True,
        )
    except httpx.HTTPError as error:
        await client.aclose()
        raise HTTPException(502, f"Could not reach the gateway: {error}") from None
    if upstream.status_code != 200:
        body = await upstream.aread()
        await upstream.aclose()
        await client.aclose()
        return Response(
            body,
            status_code=upstream.status_code,
            media_type=upstream.headers.get("content-type", "application/json"),
        )

    async def relay():
        try:
            async for chunk in upstream.aiter_bytes():
                yield chunk
        except httpx.HTTPError as error:
            yield _error_event(f"Connection lost: {error}")
        finally:
            with anyio.CancelScope(shield=True):
                await upstream.aclose()
                await client.aclose()

    return StreamingResponse(
        relay(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
