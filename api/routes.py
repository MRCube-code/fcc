"""FastAPI route handlers."""

import asyncio
import json
import time
import traceback
import uuid
from collections.abc import AsyncIterator

import anyio
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from loguru import logger
from starlette.types import Message, Send

from config.free_models import is_chat_model, is_free_model
from config.settings import MODEL_ID_PREFIX, VALID_PROVIDERS, Settings
from providers.common import SSEBuilder, get_user_facing_error_message
from providers.common.keys import split_keys
from providers.common.usage import USAGE, Limit
from providers.exceptions import APIError, InvalidRequestError, ProviderError
from providers.logging_utils import build_request_summary, log_request_compact

from .dependencies import (
    get_provider_for_type,
    get_settings,
    peek_provider,
    require_auth,
)
from .models.anthropic import MessagesRequest, TokenCountRequest
from .models.responses import MessagesResponse, TokenCountResponse
from .optimization_handlers import try_optimizations
from .request_utils import get_token_count

router = APIRouter()

PING_MESSAGE: Message = {
    "type": "http.response.body",
    "body": b'event: ping\ndata: {"type": "ping"}\n\n',
    "more_body": True,
}


class KeepAliveStreamingResponse(StreamingResponse):
    """StreamingResponse that also sends an SSE ping every `ping_interval` seconds.

    Claude Code aborts a stream after ~5 minutes without bytes, e.g. while a
    request waits for a provider concurrency slot. The body is still iterated in
    the response task, so client-disconnect cancellation works as before.
    """

    ping_interval = 15.0

    async def stream_response(self, send: Send) -> None:
        finished = False

        async def tracking_send(message: Message) -> None:
            nonlocal finished
            if message["type"] == "http.response.body" and not message.get(
                "more_body", False
            ):
                finished = True  # no pings after the final body message
            await send(message)

        async def ping() -> None:
            while True:
                await anyio.sleep(self.ping_interval)
                if not finished:
                    await send(PING_MESSAGE)

        # shortcut: errors leave as an ExceptionGroup; Starlette unwraps them on ASGI
        # spec 2.3 (uvicorn), but not on 2.4 servers. Unwrap here if we support one.
        async with anyio.create_task_group() as tg:
            tg.start_soon(ping)
            await super().stream_response(tracking_send)
            tg.cancel_scope.cancel()


def parse_tool_input(raw: str) -> dict:
    """Tool arguments as a dict, even when the model sent broken or cut-off JSON."""
    try:
        value = json.loads(raw or "{}")
    except json.JSONDecodeError:
        value = None
    if isinstance(value, dict):
        return value
    # An unknown argument makes the client reject the call and tell the model,
    # instead of failing the request or running the tool with no arguments.
    logger.warning("Model sent invalid tool arguments ({} chars)", len(raw))
    return {"_invalid_arguments": raw}


async def collect_message(events: AsyncIterator[str]) -> dict:
    """Assemble streamed Anthropic SSE events into one Message (for stream=false)."""
    message: dict = {}
    blocks: dict[int, dict] = {}
    tool_json: dict[int, list[str]] = {}
    async for event in events:
        name, _, data = event.strip().partition("\ndata: ")
        payload = json.loads(data)
        match name.removeprefix("event: "):
            case "message_start":
                message = payload["message"]
            case "content_block_start":
                blocks[payload["index"]] = payload["content_block"]
            case "content_block_delta":
                block, delta = blocks[payload["index"]], payload["delta"]
                if delta["type"] == "input_json_delta":
                    tool_json.setdefault(payload["index"], []).append(
                        delta["partial_json"]
                    )
                for key in ("text", "thinking", "signature"):
                    if key in delta:
                        block[key] = block.get(key, "") + delta[key]
            case "content_block_stop":
                if payload["index"] in tool_json:
                    raw = "".join(tool_json.pop(payload["index"]))
                    blocks[payload["index"]]["input"] = parse_tool_input(raw)
            case "message_delta":
                message.update(payload["delta"])
                message.setdefault("usage", {}).update(payload.get("usage", {}))
            case "error":
                raise APIError(payload["error"]["message"])
    message["content"] = [blocks[i] for i in sorted(blocks)]
    return message


def message_events(message: MessagesResponse) -> list[str]:
    """A finished text-only message as Anthropic SSE events."""
    sse = SSEBuilder(message.id, message.model, message.usage.input_tokens)
    events = [sse.message_start()]
    for block in message.content:
        data = block if isinstance(block, dict) else block.model_dump()
        events += list(sse.ensure_text_block())
        events.append(sse.emit_text_delta(data["text"]))
        events += list(sse.close_content_blocks())
    events.append(
        sse.message_delta(
            message.stop_reason or "end_turn", message.usage.output_tokens
        )
    )
    events.append(sse.message_stop())
    return events


async def wait_if_all_cooling(models: list[str], max_wait: float) -> None:
    """If every model is rate limited, wait for the first to recover (at most max_wait).

    Answering 429 at once makes Claude Code retry with a growing delay, which is far
    slower than a short wait here. Longer cooldowns still fail fast.
    """
    if max_wait <= 0:
        return
    waits = []
    for model in models:
        # peek: a provider that was never created has no cooldown, and creating one here
        # would be a side effect (and fail for a model without a key).
        provider = peek_provider(Settings.parse_provider_type(model))
        cooldown_left = getattr(provider, "cooldown_left", None)
        left = cooldown_left(Settings.parse_model_name(model)) if cooldown_left else 0.0
        waits.append(float(left) if isinstance(left, int | float) else 0.0)
    wait = min(waits, default=0.0)
    if 0 < wait <= max_wait:
        logger.warning(
            "RATE_LIMIT_WAIT: every model is cooling down, waiting {:.0f}s", wait
        )
        await asyncio.sleep(wait + 0.5)


async def stream_with_fallback(
    request_data: MessagesRequest,
    models: list[str],
    first_events: AsyncIterator[str],
    input_tokens: int,
    request_id: str,
    raise_on_last: bool = False,
    max_wait: float = 0.0,
) -> AsyncIterator[str]:
    """Relay `first_events`; if models[0] fails before any content, try the next model.

    The last model streams its error to the client as usual.
    """
    await wait_if_all_cooling(models, max_wait)
    started = False  # the client gets exactly one message_start
    for i, model in enumerate(models):
        is_last = i == len(models) - 1
        try:
            events = first_events
            if i:
                provider = get_provider_for_type(Settings.parse_provider_type(model))
                request_data.model = Settings.parse_model_name(model)
                events = provider.stream_response(
                    request_data,
                    input_tokens=input_tokens,
                    request_id=request_id,
                    raise_before_output=raise_on_last or not is_last,
                )
            async for event in events:
                if event.startswith("event: message_start"):
                    if started:
                        continue
                    started = True
                yield event
            return
        except Exception as e:
            if is_last:
                raise
            logger.warning(
                "MODEL_FALLBACK: {} failed before output ({}), trying {}",
                model,
                get_user_facing_error_message(e),
                models[i + 1],
            )


_spread_next: dict[tuple[str, ...], int] = {}


def _is_ready(model: str) -> bool:
    provider = peek_provider(Settings.parse_provider_type(model))
    cooldown_left = getattr(provider, "cooldown_left", None)
    left = cooldown_left(Settings.parse_model_name(model)) if cooldown_left else 0.0
    return not (isinstance(left, int | float) and left > 0)


def spread_models(models: list[str], requested: int, ready=_is_ready) -> list[str]:
    """Rotate which ready model of the requested chain goes first (round robin).

    Only the first `requested` models rotate; automatic fallbacks stay at the end.
    Models that are cooling down are skipped, and if none is ready nothing changes.
    """
    chain, rest = models[:requested], models[requested:]
    if len(chain) < 2:
        return models
    key = tuple(chain)
    start = _spread_next.get(key, 0)
    for step in range(len(chain)):
        i = (start + step) % len(chain)
        if ready(chain[i]):
            _spread_next[key] = (i + 1) % len(chain)
            return [chain[i], *chain[:i], *chain[i + 1 :], *rest]
    return models


def allowed_models(
    models: list[str], settings: Settings, requested: int | None = None
) -> list[str]:
    """Drop possibly-billed models from a chain while FREE_MODELS_ONLY is on.

    The first `requested` models are the ones the client asked for; the rest are
    automatic fallbacks. If none of the requested ones is free the request is
    refused, rather than answered by a fallback the client did not choose.
    """
    if not settings.free_models_only:
        return models
    configured = settings.configured_models()
    allowed = [m for m in models if is_free_model(m, configured)]
    for model in models:
        if model not in allowed:
            logger.warning("FREE_ONLY: skipping possibly paid model {}", model)
    asked = models if requested is None else models[:requested]
    if not any(m in allowed for m in asked):
        raise InvalidRequestError(
            f"Refusing possibly paid model(s): {', '.join(asked)}. "
            "Pick a free model, or set FREE_MODELS_ONLY=false to allow it."
        )
    return allowed


# =============================================================================
# Routes
# =============================================================================
@router.post("/v1/messages")
async def create_message(
    request_data: MessagesRequest,
    raw_request: Request,
    settings: Settings = Depends(get_settings),
    model_override: str | None = Depends(require_auth),
):
    """Create a message (always streaming)."""

    try:
        if model_override:
            request_data.resolved_provider_model = model_override
            request_data.model = Settings.parse_model_name(model_override)

        if not request_data.messages:
            raise InvalidRequestError("messages cannot be empty")

        optimized = try_optimizations(request_data, settings)
        if optimized is not None:
            # A client that asked to stream cannot read a plain JSON reply.
            if "stream" in request_data.model_fields_set and request_data.stream:
                return StreamingResponse(
                    iter(message_events(optimized)), media_type="text/event-stream"
                )
            return optimized

        # Resolve the provider of the first model now, so misconfiguration is a 503.
        asked = (request_data.resolved_provider_model or settings.model).split(",")
        models = settings.model_chain(
            request_data.resolved_provider_model,
            fallback="x-fcc-no-fallback" not in raw_request.headers,
        )
        if settings.spread_load and not model_override:
            models = spread_models(models, len(asked))
        models = allowed_models(models, settings, requested=len(asked))
        request_data.model = Settings.parse_model_name(models[0])
        if settings.free_models_only:
            # Client extra_body is merged over the request: it could swap the model.
            request_data.extra_body = None
        provider = get_provider_for_type(Settings.parse_provider_type(models[0]))

        request_id = f"req_{uuid.uuid4().hex[:12]}"
        log_request_compact(logger, request_id, request_data)

        input_tokens = get_token_count(
            request_data.messages, request_data.system, request_data.tools
        )
        streaming = request_data.stream is not False
        first_events = provider.stream_response(
            request_data,
            input_tokens=input_tokens,
            request_id=request_id,
            # Non-streaming: an error before output becomes a real HTTP error status.
            raise_before_output=len(models) > 1 or not streaming,
        )
        if not streaming:
            events = stream_with_fallback(
                request_data,
                models,
                first_events,
                input_tokens,
                request_id,
                raise_on_last=True,
                max_wait=settings.rate_limit_max_wait,
            )
            return JSONResponse(await collect_message(events))
        return KeepAliveStreamingResponse(
            stream_with_fallback(
                request_data,
                models,
                first_events,
                input_tokens,
                request_id,
                max_wait=settings.rate_limit_max_wait,
            ),
            media_type="text/event-stream",
            headers={
                "X-Accel-Buffering": "no",
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
            },
        )

    except ProviderError:
        raise
    except Exception as e:
        logger.error(f"Error: {e!s}\n{traceback.format_exc()}")
        raise HTTPException(
            status_code=getattr(e, "status_code", 500),
            detail=get_user_facing_error_message(e),
        ) from e


@router.post("/v1/messages/count_tokens", dependencies=[Depends(require_auth)])
async def count_tokens(request_data: TokenCountRequest):
    """Count tokens for a request."""
    request_id = f"req_{uuid.uuid4().hex[:12]}"
    with logger.contextualize(request_id=request_id):
        try:
            tokens = get_token_count(
                request_data.messages, request_data.system, request_data.tools
            )
            summary = build_request_summary(request_data)
            summary["request_id"] = request_id
            summary["input_tokens"] = tokens
            logger.info("COUNT_TOKENS: {}", json.dumps(summary))
            return TokenCountResponse(input_tokens=tokens)
        except Exception as e:
            logger.error(
                "COUNT_TOKENS_ERROR: request_id={} error={}\n{}",
                request_id,
                get_user_facing_error_message(e),
                traceback.format_exc(),
            )
            raise HTTPException(
                status_code=500, detail=get_user_facing_error_message(e)
            ) from e


@router.get("/")
async def root(settings: Settings = Depends(get_settings)):
    """Root endpoint."""
    return {
        "status": "ok",
        "provider": settings.provider_type,
        "model": settings.model,
    }


_CHAT_MODEL_EXCLUSIONS = (
    "embedding",
    "audio",
    "tts",
    "transcrib",
    "whisper",
    "orpheus",
    "lyria",
    "nano-banana",
    "image",
    "text-to-image",
    "computer-use",
    "computer_use",
    "robotics",
    "deep-research",
    "prompt-guard",
    "safeguard",
    "moderation",
    "rerank",
    "classification",
    "\u002dvl",
    "\u002fvl-",
)
_MODEL_CATALOG_CACHE: dict[str, tuple[float, list[str]]] = {}
_MODEL_CATALOG_TTL_SECONDS = 300
_CLOUDFLARE_CHAT_MODELS = [
    "@cf/openai/gpt-oss-20b",
    "@cf/openai/gpt-oss-120b",
]
_PROVIDER_LABELS = {
    "nvidia_nim": "NVIDIA NIM",
    "open_router": "OpenRouter",
    "groq": "Groq",
    "gemini": "Gemini",
    "cloudflare": "Cloudflare Workers AI",
    "mistral": "Mistral",
    "cohere": "Cohere",
    "deepseek": "DeepSeek",
    "together": "Together AI",
    "custom": "Custom API",
}


def _is_chat_model_id(model_id: str) -> bool:
    """Keep text/chat models suitable for a coding-agent picker; omit utility APIs."""
    lowered = model_id.lower()
    return not any(token in lowered for token in _CHAT_MODEL_EXCLUSIONS)


_KEY_FIELDS = (
    ("nvidia_nim", "nvidia_nim_api_key"),
    ("open_router", "open_router_api_key"),
    ("groq", "groq_api_key"),
    ("gemini", "gemini_api_key"),
    ("mistral", "mistral_api_key"),
    ("cohere", "cohere_api_key"),
    ("deepseek", "deepseek_api_key"),
    ("together", "together_api_key"),
)


def _enabled_catalog_providers(settings: Settings) -> list[str]:
    """Return providers with credentials/configuration, Cerebras and Mistral are refused in free-only mode, so they are not listed."""
    key_fields = _KEY_FIELDS
    enabled = [
        provider
        for provider, field_name in key_fields
        if getattr(settings, field_name, "").strip()
    ]
    if (
        settings.cloudflare_api_token.strip()
        and settings.cloudflare_account_id.strip()
        and "cloudflare" not in enabled
    ):
        enabled.append("cloudflare")
    if settings.custom_base_url.strip():
        enabled.append("custom")
    return enabled


async def _get_provider_catalog(
    provider_type: str, *, strict: bool = False
) -> list[str]:
    """Fetch and cache a provider model list. OpenRouter is restricted to :free IDs."""
    now = time.monotonic()
    cached = _MODEL_CATALOG_CACHE.get(provider_type)
    if cached and now - cached[0] < _MODEL_CATALOG_TTL_SECONDS:
        ids = cached[1]
    else:
        try:
            provider = get_provider_for_type(provider_type)
            ids = await asyncio.wait_for(provider.list_models(), timeout=8.0)
            _MODEL_CATALOG_CACHE[provider_type] = (now, list(ids))
        except Exception as exc:
            if strict and provider_type != "cloudflare":
                raise HTTPException(
                    502,
                    f"Could not list {provider_type} models: {get_user_facing_error_message(exc)}",
                ) from exc
            logger.warning(
                "MODEL_DISCOVERY: {} catalogue unavailable: {}", provider_type, exc
            )
            ids = []

    if provider_type == "open_router":
        ids = [
            model_id
            for model_id in ids
            if model_id.endswith(":free") and not model_id.startswith("~")
        ]
    filtered = list(
        dict.fromkeys(model_id for model_id in ids if _is_chat_model_id(model_id))
    )
    if provider_type == "cloudflare" and not filtered:
        # Cloudflare's chat endpoint is OpenAI-compatible; keep these documented
        # GPT-OSS chat models visible even when its /models listing is unavailable.
        filtered = list(_CLOUDFLARE_CHAT_MODELS)
    return filtered


@router.get("/v1/models", dependencies=[Depends(require_auth)])
async def list_models(
    catalog: str | None = None, settings: Settings = Depends(get_settings)
):
    """List configured and discoverable chat models for Claude Code's native /model picker.

    With ?catalog=<provider>, list one provider's catalogue (used by claude-pick).
    OpenRouter discovery is restricted to model IDs ending in :free.
    """
    models: dict[str, str] = {}
    if catalog is not None:
        if catalog not in VALID_PROVIDERS:
            raise HTTPException(400, f"Unknown provider {catalog!r}")
        ids = await _get_provider_catalog(catalog, strict=True)
        configured = settings.configured_models()
        label = _PROVIDER_LABELS.get(catalog, catalog)
        models = {
            f"{catalog}/{model_id}": f"{label} · provider catalogue"
            for model_id in ids
            if is_chat_model(model_id)
            and (
                not settings.free_models_only
                or is_free_model(f"{catalog}/{model_id}", configured)
            )
        }
    else:
        # Keep explicitly configured fallback-chain models visible even if a
        # provider's live model-list endpoint is temporarily unavailable.
        for model, uses in settings.configured_models().items():
            models[model] = ", ".join(uses)

        if settings.free_models_only:
            configured = settings.configured_models()
            models = {m: d for m, d in models.items() if is_free_model(m, configured)}

        providers = _enabled_catalog_providers(settings)
        catalogues = await asyncio.gather(
            *(_get_provider_catalog(provider_type) for provider_type in providers)
        )
        for provider_type, ids in zip(providers, catalogues, strict=True):
            label = _PROVIDER_LABELS.get(provider_type, provider_type)
            for model_id in ids:
                full_id = f"{provider_type}/{model_id}"
                if not is_chat_model(model_id):
                    continue
                if settings.free_models_only and not is_free_model(full_id):
                    continue
                models.setdefault(full_id, f"{label} · discovered from API key")

    data = [
        {
            "type": "model",
            "id": f"{MODEL_ID_PREFIX}{model}",
            "display_name": model,
            "description": description,
            "created_at": "1970-01-01T00:00:00Z",
        }
        for model, description in models.items()
    ]
    return {
        "data": data,
        "has_more": False,
        "first_id": data[0]["id"] if data else None,
        "last_id": data[-1]["id"] if data else None,
    }


def usage_limits(settings: Settings) -> dict[str, Limit]:
    """Free-plan limits that are known. Groq: 1000 requests a day and 8000 tokens a
    minute per model on the models we use (console.groq.com/docs/rate-limits)."""
    return {
        "openrouter": Limit(
            requests_per_day=settings.openrouter_daily_limit, scope="account"
        ),
        "groq": Limit(requests_per_day=1000, tokens_per_minute=8000),
    }


@router.get("/fcc/usage", dependencies=[Depends(require_auth)])
async def usage(settings: Settings = Depends(get_settings)):
    """Requests and tokens used today by this gateway, per model and provider."""
    return USAGE.snapshot(usage_limits(settings))


@router.get("/fcc/models", dependencies=[Depends(require_auth)])
async def models_summary(settings: Settings = Depends(get_settings)):
    """Each tier's model chain: provider, free or refused, keys configured, cooldown.

    Key values are never returned, only how many keys a provider has.
    """
    return models_summary_data(settings)


def models_summary_data(settings: Settings) -> dict:
    key_fields = dict(_KEY_FIELDS)
    configured = settings.configured_models()
    tiers = {
        "haiku": settings.model_haiku,
        "sonnet": settings.model_sonnet,
        "opus": settings.model_opus,
        "fable": settings.model_fable,
        "default": settings.model,
    }
    out: dict[str, list[dict]] = {}
    for tier, value in tiers.items():
        entries = []
        for model in (value or "").split(","):
            if not model:
                continue
            provider_type = Settings.parse_provider_type(model)
            keys = len(
                split_keys(getattr(settings, key_fields.get(provider_type, ""), ""))
            )
            provider = peek_provider(provider_type)
            cooldown = getattr(provider, "cooldown_left", None)
            entries.append(
                {
                    "model": model,
                    "provider": provider_type,
                    "free": is_free_model(model, configured),
                    "keys": keys,
                    "cooldown_seconds": round(
                        cooldown(Settings.parse_model_name(model))
                    )
                    if cooldown
                    else 0,
                }
            )
        out[tier] = entries
    return {
        "free_models_only": settings.free_models_only,
        "spread_load": settings.spread_load,
        "rate_limit_max_wait": settings.rate_limit_max_wait,
        "tiers": out,
    }


@router.get("/health")
async def health():
    """Health check endpoint."""
    return {"status": "healthy"}


@router.post("/stop", dependencies=[Depends(require_auth)])
async def stop_cli(request: Request):
    """Stop all CLI sessions and pending tasks."""
    handler = getattr(request.app.state, "message_handler", None)
    if not handler:
        # Fallback if messaging not initialized
        cli_manager = getattr(request.app.state, "cli_manager", None)
        if cli_manager:
            await cli_manager.stop_all()
            logger.info("STOP_CLI: source=cli_manager cancelled_count=N/A")
            return {"status": "stopped", "source": "cli_manager"}
        raise HTTPException(status_code=503, detail="Messaging system not initialized")

    count = await handler.stop_all_tasks()
    logger.info("STOP_CLI: source=handler cancelled_count={}", count)
    return {"status": "stopped", "cancelled_count": count}
