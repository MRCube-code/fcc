"""A local control page: what each tier uses right now, and a form to change it.

Open http://127.0.0.1:8082/fcc on the same device. Changes are written to
~/.config/fcc/models.env (mode 600), which `fcc-start` loads before the gateway, so
they apply after a restart and override the same names in `.env`. One save can be
undone. Only the names in FIELDS can be written, and a paid provider is refused while
FREE_MODELS_ONLY is on, just as the gateway would.
"""

import html
import re
from dataclasses import dataclass
from pathlib import Path

from fastapi import APIRouter, Depends, Request

from config.free_models import is_free_model
from config.settings import VALID_PROVIDERS, Settings
from providers.common.usage import USAGE

from .dependencies import get_settings
from .fcc_tools import page_buttons
from .local_page import (
    STYLE,
    check_local,
    env_file_path,
    keep_previous,
    new_token,
    page_response,
    read_env_file,
    read_form,
    redirect,
    remove_env_value,
    restore_previous,
    save_env_value,
    use_token,
)
from .routes import models_summary_data, usage_limits

router = APIRouter()

_MAX_MODELS = 8
_MODEL_RE = re.compile(r"^[a-z_]+/[A-Za-z0-9._:/@+-]{1,200}$")
_TIERS = (
    ("haiku", "MODEL_HAIKU"),
    ("sonnet", "MODEL_SONNET"),
    ("opus", "MODEL_OPUS"),
    ("fable", "MODEL_FABLE"),
    ("default", "MODEL"),
)


@dataclass(frozen=True)
class Field:
    name: str
    kind: str  # "models", "bool" or "seconds"


FIELDS = (
    *(Field(name, "models") for _, name in _TIERS),
    Field("SPREAD_LOAD", "bool"),
    Field("RATE_LIMIT_MAX_WAIT", "seconds"),
)
_BY_NAME = {f.name: f for f in FIELDS}

_MESSAGES = {
    "saved": "Saved. Press Restart gateway at the bottom of this page to use it.",
    "nothing": "Nothing changed.",
    "undone": "Went back to the previous save. Press Restart gateway below to apply.",
    "no_undo": "There is no earlier save to go back to.",
    "bad_token": "The page was too old. Try again.",
    "bad_model": "A model name was not accepted: use provider/model, free providers only.",
    "bad_number": "Max wait must be a whole number from 0 to 300.",
    "bad_value": "That value is not accepted.",
}


def models_path() -> Path:
    return env_file_path("FCC_MODELS_FILE", "~/.config/fcc/models.env")


def clean_models(value: str, settings: Settings) -> str | None:
    """The comma-separated model list, or None if an entry is not acceptable."""
    entries = [e.strip() for e in value.split(",") if e.strip()]
    if not entries or len(entries) > _MAX_MODELS:
        return None
    for entry in entries:
        provider = entry.partition("/")[0]
        if not _MODEL_RE.fullmatch(entry) or provider not in VALID_PROVIDERS:
            return None
        if settings.free_models_only and not is_free_model(entry, [entry]):
            return None
    return ",".join(entries)


def clean_value(field: Field, value: str, settings: Settings) -> str | None:
    value = value.strip()
    if field.kind == "models":
        return clean_models(value, settings)
    if field.kind == "bool":
        return value if value in ("true", "false") else None
    return value if value.isdigit() and int(value) <= 300 else None


def effective_values(settings: Settings) -> dict[str, str]:
    """What the running gateway uses now."""
    return {
        "MODEL_HAIKU": settings.model_haiku or "",
        "MODEL_SONNET": settings.model_sonnet or "",
        "MODEL_OPUS": settings.model_opus or "",
        "MODEL_FABLE": settings.model_fable or "",
        "MODEL": settings.model or "",
        "SPREAD_LOAD": "true" if settings.spread_load else "false",
        "RATE_LIMIT_MAX_WAIT": str(int(settings.rate_limit_max_wait)),
    }


def baseline(settings: Settings, saved: dict[str, str]) -> dict[str, str]:
    """What the form shows: a saved change that waits for a restart wins."""
    return {**effective_values(settings), **saved}


def _model_rows(entries: list[dict]) -> str:
    rows = []
    for entry in entries:
        pills = ["free" if entry["free"] else "refused (not free)"]
        pills.append(f"{entry['keys']} key{'s' if entry['keys'] != 1 else ''}")
        if entry["cooldown_seconds"]:
            pills.append(f"cooling {entry['cooldown_seconds']}s")
        rows.append(
            f'<div class="model">{html.escape(entry["model"])}'
            + "".join(f'<span class="pill">{html.escape(p)}</span>' for p in pills)
            + "</div>"
        )
    return "".join(rows) or "<small>not set</small>"


def _usage_table(settings: Settings) -> str:
    providers = USAGE.snapshot(usage_limits(settings))["providers"]
    if not providers:
        return "<small>No requests yet today.</small>"
    rows = "".join(
        f"<tr><td>{html.escape(name)}</td><td>{total['requests']}</td>"
        f"<td>{total['errors']}</td><td>{total['tokens']}</td>"
        f"<td>{total.get('requests_left', '')}</td></tr>"
        for name, total in providers.items()
    )
    return (
        "<table><tr><th>provider</th><th>requests</th><th>errors</th>"
        f"<th>tokens</th><th>left today</th></tr>{rows}</table>"
    )


def _input(field: Field, value: str) -> str:
    name = html.escape(field.name)
    value = html.escape(value)
    if field.kind == "bool":
        on, off = ("selected", "") if value == "true" else ("", "selected")
        return (
            f'<select name="{name}"><option value="true" {on}>on</option>'
            f'<option value="false" {off}>off</option></select>'
        )
    kind = "number" if field.kind == "seconds" else "text"
    extra = ' min="0" max="300"' if field.kind == "seconds" else ""
    return (
        f'<input type="{kind}" name="{name}" value="{value}"{extra} '
        'autocomplete="off" autocapitalize="off" spellcheck="false">'
    )


def render_page(
    settings: Settings, saved: dict[str, str], message: str, is_error: bool
) -> str:
    summary = models_summary_data(settings)
    token = new_token()
    shown = baseline(settings, saved)
    pending = {k: v for k, v in saved.items() if v != effective_values(settings)[k]}
    tier_cards = "".join(
        f'<div class="card"><h2>{label}</h2>{_model_rows(summary["tiers"][label])}</div>'
        for label, _ in _TIERS
    )
    labels = {
        "SPREAD_LOAD": "Spread requests over the models of a tier (on/off)",
        "RATE_LIMIT_MAX_WAIT": "Seconds to wait when every model is rate limited (0 = off)",
    }
    fields = "".join(
        f"<label><small>{html.escape(labels.get(f.name, f.name))}</small></label>"
        f"{_input(f, shown[f.name])}"
        for f in FIELDS
    )
    note = (
        f'<p class="{"err" if is_error else "note"}">{html.escape(message)}</p>'
        if message
        else ""
    )
    waiting = (
        "<p class='note'><small>Saved, waiting for a restart: "
        + html.escape(", ".join(sorted(pending)))
        + "</small></p>"
        if pending
        else ""
    )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>Gateway</title><style>{STYLE}</style></head><body>"
        "<h1>Gateway</h1>"
        f"<p><small>Free-only mode: {'on' if summary['free_models_only'] else 'OFF'}. "
        '<a href="/fcc/secrets">Add or remove keys</a></small></p>'
        f"{note}{waiting}{tier_cards}"
        f'<div class="card"><h2>Today</h2>{_usage_table(settings)}</div>'
        '<form class="card" method="post" action="/fcc"><h2>Change models</h2>'
        "<small>Comma-separated provider/model, the first is tried first. "
        "Clear a box to go back to the value in .env.</small>"
        f'<input type="hidden" name="token" value="{token}">{fields}'
        '<div class="row"><button name="action" value="save">Save</button>'
        '<button class="x" name="action" value="undo">Undo last save</button>'
        f"</div></form>{page_buttons()}</body></html>"
    )


@router.get("/fcc")
async def control_page(
    request: Request,
    done: str = "",
    err: str = "",
    settings: Settings = Depends(get_settings),
):
    check_local(request)
    saved = read_env_file(models_path())
    saved = {k: v for k, v in saved.items() if k in _BY_NAME}
    code = err or done
    return page_response(
        render_page(settings, saved, _MESSAGES.get(code, ""), bool(err))
    )


@router.post("/fcc")
async def control_save(request: Request, settings: Settings = Depends(get_settings)):
    check_local(request)
    form = await read_form(request)
    if not use_token(form.get("token", "")):
        return redirect("/fcc", err="bad_token")
    path = models_path()
    if form.get("action") == "undo":
        ok = restore_previous(path)
        return redirect("/fcc", **({"done": "undone"} if ok else {"err": "no_undo"}))
    saved = {k: v for k, v in read_env_file(path).items() if k in _BY_NAME}
    shown = baseline(settings, saved)
    changes: dict[str, str | None] = {}  # None = remove the override
    for field in FIELDS:
        submitted = form.get(field.name, shown[field.name]).strip()
        if submitted == shown[field.name]:
            continue
        if not submitted:
            if field.name in saved:
                changes[field.name] = None
            continue
        cleaned = clean_value(field, submitted, settings)
        if cleaned is None:
            errors = {"models": "bad_model", "seconds": "bad_number"}
            return redirect("/fcc", err=errors.get(field.kind, "bad_value"))
        changes[field.name] = cleaned
    if not changes:
        return redirect("/fcc", done="nothing")
    keep_previous(path)
    for name, value in changes.items():
        if value is None:
            remove_env_value(path, name)
        else:
            save_env_value(path, name, value)
    return redirect("/fcc", done="saved")
