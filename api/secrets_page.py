"""A local page to paste API keys and tokens without editing files by hand.

Open http://127.0.0.1:8082/fcc/secrets on the same device. Values are written to
~/.config/fcc/secrets.env (mode 600), the file `fcc-start` loads before the gateway
starts, so a restart applies them. The page never shows a saved value, only how many
keys a variable holds. Only the variables listed in SECRETS can be written, and none
of them is a provider that this gateway refuses as paid.
"""

import html
import os
import re
from dataclasses import dataclass
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse

from config.settings import Settings
from providers.common.keys import split_keys

from .dependencies import get_settings
from .local_page import (
    STYLE,
    check_local,
    env_file_path,
    new_token,
    page_response,
    read_env_file,
    read_form,
    redirect,
    remove_env_value,
    restart_form,
    save_env_value,
    use_token,
)

read_secrets = read_env_file
save_secret = save_env_value
remove_secret = remove_env_value

router = APIRouter()

_MAX_KEYS = 20
# Keys are sourced by a shell, so only plain key characters are accepted.
_KEY_RE = re.compile(r"^[A-Za-z0-9._~+/=:@-]{8,512}$")


@dataclass(frozen=True)
class Secret:
    name: str
    label: str
    url: str
    field: str | None  # Settings attribute holding the current value, if any
    multi: bool  # several comma-separated keys may rotate


SECRETS = (
    Secret(
        "GROQ_API_KEY", "Groq", "https://console.groq.com/keys", "groq_api_key", True
    ),
    Secret(
        "GEMINI_API_KEY",
        "Google AI Studio (Gemini)",
        "https://aistudio.google.com/apikey",
        "gemini_api_key",
        True,
    ),
    Secret(
        "OPENROUTER_API_KEY",
        "OpenRouter",
        "https://openrouter.ai/keys",
        "open_router_api_key",
        True,
    ),
    Secret(
        "COHERE_API_KEY",
        "Cohere (trial key)",
        "https://dashboard.cohere.com/api-keys",
        "cohere_api_key",
        True,
    ),
    Secret(
        "NVIDIA_NIM_API_KEY",
        "NVIDIA NIM",
        "https://build.nvidia.com/settings/api-keys",
        "nvidia_nim_api_key",
        True,
    ),
    Secret(
        "GITHUB_PERSONAL_ACCESS_TOKEN",
        "GitHub token (fine-grained, read-only)",
        "https://github.com/settings/personal-access-tokens/new",
        None,
        False,
    ),
    Secret(
        "JINA_API_KEY", "Jina Reader (optional)", "https://jina.ai/reader", None, False
    ),
)
_BY_NAME = {s.name: s for s in SECRETS}


def secrets_path() -> Path:
    return env_file_path("FCC_SECRETS_FILE", "~/.config/fcc/secrets.env")


def parse_value(secret: Secret, raw: str) -> list[str] | None:
    """The cleaned keys, or None when the input is not a plain key."""
    parts = split_keys(raw) if secret.multi else [raw.strip()]
    if not parts or len(parts) > _MAX_KEYS:
        return None
    if not all(_KEY_RE.fullmatch(part) for part in parts):
        return None
    return parts


def current_keys(
    secret: Secret, settings: Settings, stored: dict[str, str]
) -> list[str]:
    """Keys in force now: the secrets file wins, as it does once the gateway restarts."""
    if secret.name in stored:
        return split_keys(stored[secret.name])
    field = secret.field
    value = getattr(settings, field, "") if field else ""
    return split_keys(value or os.environ.get(secret.name, ""))


_MESSAGES = {
    "added": "Saved. Press Restart gateway below to use it.",
    "replaced": "Saved. Press Restart gateway below to use it.",
    "removed": "Removed from the secrets file. Press Restart gateway below to apply.",
    "bad_value": "That does not look like a key: use 8 or more letters, digits or . _ ~ + / = : @ -",
    "bad_token": "The page was too old. Try again.",
    "unknown": "Unknown setting.",
}


def _card(secret: Secret, count: int, token: str) -> str:
    status = f"set ({count} key{'s' if count != 1 else ''})" if count else "not set"
    buttons = (
        '<button name="action" value="add">Add another key</button>'
        '<button name="action" value="replace">Replace</button>'
        if secret.multi and count
        else '<button name="action" value="replace">Save</button>'
    )
    remove = (
        '<button class="x" name="action" value="remove">Remove</button>'
        if count
        else ""
    )
    name = html.escape(secret.name)
    return (
        f'<form class="card" method="post" action="/fcc/secrets" autocomplete="off">'
        f"<b>{html.escape(secret.label)}</b> <small>{name}: {status}</small><br>"
        f'<small><a href="{html.escape(secret.url)}" target="_blank" rel="noreferrer">'
        f"Get one here</a></small>"
        f'<input type="hidden" name="token" value="{token}">'
        f'<input type="hidden" name="name" value="{name}">'
        f'<div class="row"><input type="password" name="value" placeholder="Paste here" '
        f'autocomplete="off" autocapitalize="off" spellcheck="false">'
        f"{buttons}{remove}</div></form>"
    )


def render_page(counts: dict[str, int], message: str, is_error: bool) -> str:
    token = new_token()
    cards = "".join(_card(s, counts[s.name], token) for s in SECRETS)
    note = (
        f'<p class="{"err" if is_error else "note"}">{html.escape(message)}</p>'
        if message
        else ""
    )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>Add keys</title><style>{STYLE}</style></head><body>"
        "<h1>Add keys and tokens</h1>"
        "<p><small>Saved values are never shown again. Paste a key, tap a button, "
        "then press Restart gateway at the bottom. Free providers only.</small></p>"
        f"{note}{cards}{restart_form()}</body></html>"
    )


@router.get("/fcc/secrets")
async def secrets_page(
    request: Request,
    done: str = "",
    err: str = "",
    settings: Settings = Depends(get_settings),
):
    check_local(request)
    stored = read_secrets(secrets_path())
    counts = {s.name: len(current_keys(s, settings, stored)) for s in SECRETS}
    code = err or done
    return page_response(render_page(counts, _MESSAGES.get(code, ""), bool(err)))


@router.post("/fcc/secrets")
async def secrets_save(request: Request, settings: Settings = Depends(get_settings)):
    check_local(request)
    form = await read_form(request)
    if not use_token(form.get("token", "")):
        return _redirect(err="bad_token")
    secret = _BY_NAME.get(form.get("name", ""))
    if secret is None:
        return _redirect(err="unknown")
    path = secrets_path()
    action = form.get("action", "replace")
    if action == "remove":
        remove_secret(path, secret.name)
        return _redirect(done="removed")
    parts = parse_value(secret, form.get("value", ""))
    if parts is None:
        return _redirect(err="bad_value")
    if action == "add" and secret.multi:
        merged = [*current_keys(secret, settings, read_secrets(path)), *parts]
        parts = split_keys(",".join(merged))[:_MAX_KEYS]
    save_secret(path, secret.name, ",".join(parts))
    return _redirect(done="added" if action == "add" else "replaced")


def _redirect(**query: str) -> RedirectResponse:
    return redirect("/fcc/secrets", **query)
