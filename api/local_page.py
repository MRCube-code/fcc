"""Shared parts of the local pages (/fcc and /fcc/secrets).

Those pages change files on this device, so they only answer requests that come from
the same device with a local Host header, and every form carries a one-time token that
only a page the browser was just served can know.
"""

import os
import secrets as token_lib
import time
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

LOCAL_HOSTS = ("127.0.0.1", "::1", "localhost")
TOKEN_TTL_SECONDS = 900.0
MAX_TOKENS = 20

# one-time form tokens: token -> expiry (monotonic)
TOKENS: dict[str, float] = {}

STYLE = """
:root{color-scheme:light dark;--bg:#fff;--fg:#1a1a1a;--card:#f4f4f5;--line:#d4d4d8;--ok:#15803d;--bad:#b91c1c;--btn:#1d4ed8}
@media(prefers-color-scheme:dark){:root{--bg:#111;--fg:#eee;--card:#1c1c1e;--line:#3f3f46;--ok:#4ade80;--bad:#f87171;--btn:#3b82f6}}
body{margin:0;padding:16px;background:var(--bg);color:var(--fg);font:16px/1.4 system-ui,sans-serif;max-width:640px}
h1{font-size:1.3rem}h2{font-size:1.05rem;margin:0 0 6px}.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px;margin:12px 0}
.row{display:flex;gap:8px;flex-wrap:wrap}input[type=password],input[type=text],input[type=number],select{flex:1 1 100%;box-sizing:border-box;font:inherit;padding:10px;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--fg)}
button{font:inherit;padding:10px 14px;border:0;border-radius:8px;background:var(--btn);color:#fff}button.x{background:transparent;color:var(--bad);border:1px solid var(--line)}
.note{color:var(--ok)}.err{color:var(--bad)}small{opacity:.8}a{color:var(--btn)}
.pill{display:inline-block;padding:1px 8px;margin-left:4px;border-radius:99px;border:1px solid var(--line);font-size:.8rem}
.model{margin:4px 0;word-break:break-all}table{border-collapse:collapse;width:100%}td,th{text-align:left;padding:3px 6px;border-bottom:1px solid var(--line);font-size:.9rem}
"""


def check_local(request: Request) -> None:
    client = request.client.host if request.client else ""
    host = urlsplit("//" + request.headers.get("host", "")).hostname
    if client not in LOCAL_HOSTS or host not in LOCAL_HOSTS:
        raise HTTPException(403, "This page only works on the same device")


def new_token() -> str:
    now = time.monotonic()
    for old in [t for t, expiry in TOKENS.items() if expiry < now]:
        del TOKENS[old]
    while len(TOKENS) >= MAX_TOKENS:
        del TOKENS[next(iter(TOKENS))]
    token = token_lib.token_urlsafe(24)
    TOKENS[token] = now + TOKEN_TTL_SECONDS
    return token


def use_token(token: str) -> bool:
    return TOKENS.pop(token, 0.0) > time.monotonic()


PAGE_CSP = "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'"


def page_response(body: str, csp: str = PAGE_CSP) -> HTMLResponse:
    # Referrer-Policy "same-origin": with "no-referrer" browsers send "Origin: null" on
    # the form post, which the app refuses.
    return HTMLResponse(
        body,
        headers={
            "Cache-Control": "no-store",
            "Content-Security-Policy": csp,
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "same-origin",
        },
    )


def redirect(path: str, **query: str) -> RedirectResponse:
    return RedirectResponse(f"{path}?{urlencode(query)}", status_code=303)


async def read_form(request: Request) -> dict[str, str]:
    raw = (await request.body()).decode("utf-8", "replace")
    # keep_blank_values: a cleared text box is sent as an empty value and means "unset"
    return {
        key: values[0] for key, values in parse_qs(raw, keep_blank_values=True).items()
    }


def env_file_path(variable: str, default: str) -> Path:
    return Path(os.environ.get(variable) or default).expanduser()


def _name_of(line: str) -> str:
    """The variable a line sets; hand-edited lines may start with `export`."""
    return line.strip().removeprefix("export ").lstrip().partition("=")[0]


def read_env_file(path: Path) -> dict[str, str]:
    """NAME -> value for the simple NAME='value' lines these pages write."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        name = _name_of(line)
        _, sep, value = line.partition("=")
        if sep and name.isidentifier():
            values[name] = value.strip().strip("'\"")
    return values


def _write_lines(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    os.replace(tmp, path)
    path.chmod(0o600)


def _lines_without(path: Path, name: str) -> list[str]:
    if not path.is_file():
        return []
    return [
        line
        for line in path.read_text(encoding="utf-8").splitlines()
        if _name_of(line) != name
    ]


def save_env_value(path: Path, name: str, value: str) -> None:
    _write_lines(path, [*_lines_without(path, name), f"{name}='{value}'"])


def remove_env_value(path: Path, name: str) -> None:
    if path.is_file():
        _write_lines(path, _lines_without(path, name))


def keep_previous(path: Path) -> None:
    """Copy the file to NAME.prev before it changes, so one save can be undone."""
    if path.is_file():
        prev = path.with_name(path.name + ".prev")
        prev.write_bytes(path.read_bytes())
        prev.chmod(0o600)


def restore_previous(path: Path) -> bool:
    prev = path.with_name(path.name + ".prev")
    if not prev.is_file():
        return False
    current = path.read_bytes() if path.is_file() else b""
    path.write_bytes(prev.read_bytes())
    path.chmod(0o600)
    prev.write_bytes(current)  # undo again to redo
    return True


def form_card(action: str, title: str, help_text: str, button: str) -> str:
    return (
        f'<form class="card" method="post" action="{action}"><h2>{title}</h2>'
        f"<small>{help_text}</small>"
        f'<input type="hidden" name="token" value="{new_token()}">'
        f'<div class="row"><button>{button}</button></div></form>'
    )


def restart_form() -> str:
    """One button that applies saved keys and settings; also shown on /fcc/secrets."""
    return form_card(
        "/fcc/restart",
        "Restart",
        "Applies saved changes and new keys. Running requests are dropped.",
        "Restart gateway",
    )
