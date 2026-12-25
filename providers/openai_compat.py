"""Shared base class for OpenAI-compatible providers (NIM, OpenRouter, LM Studio)."""

import asyncio
import json
import re
import time
import uuid
from abc import abstractmethod
from collections.abc import AsyncIterator, Iterator
from typing import Any

import httpx
import openai
from loguru import logger
from openai import AsyncOpenAI, BadRequestError

from providers.base import BaseProvider, ProviderConfig
from providers.common import (
    ContentType,
    HeuristicToolParser,
    SSEBuilder,
    ThinkTagParser,
    append_request_id,
    get_user_facing_error_message,
    map_error,
    map_stop_reason,
)
from providers.common.keys import split_keys
from providers.common.lean import shrink_body, trim_tool_results
from providers.common.message_converter import has_images, strip_images
from providers.common.usage import USAGE
from providers.common.utils import max_tokens_limit
from providers.exceptions import APIError, RateLimitError
from providers.rate_limit import ProviderRateLimiter

# "Limit 8000, Requested 26156" in a provider's 413 message
_LIMIT = re.compile(r"\bLimit (\d+)\b")


def _estimate_tokens(body: dict[str, Any]) -> int:
    """Rough size of a request: about 4 characters a token, plus the output budget."""
    chars = len(json.dumps(body.get("messages", []), default=str))
    chars += len(json.dumps(body.get("tools") or [], default=str))
    output = body.get("max_tokens") or body.get("max_completion_tokens") or 0
    return chars // 4 + int(output)


class OpenAICompatibleProvider(BaseProvider):
    """Base class for providers using OpenAI-compatible chat completions API."""

    def __init__(
        self,
        config: ProviderConfig,
        *,
        provider_name: str,
        base_url: str,
        api_key: str,
        nim_settings: Any = None,
    ):
        super().__init__(config)
        self._provider_name = provider_name
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._nim_settings = nim_settings
        # Learned from 400s: models without image input, and their max output tokens.
        self._text_only_models: set[str] = set()
        self._max_tokens_caps: dict[str, int] = {}
        # Learned from 413s: the most tokens one request may have, per model.
        self._size_limits: dict[str, int] = {}
        # 429 cooldowns per model, so one model's limit doesn't stall the others.
        self._cooldowns: dict[str, float] = {}
        self._rate_limiter = ProviderRateLimiter(
            rate_limit=config.rate_limit,
            rate_window=config.rate_window,
            max_concurrency=config.max_concurrency,
        )
        # `api_key` may hold several comma-separated keys. Key 0 is `_client`; the
        # others rotate in when a key is rate limited or rejected.
        keys = split_keys(api_key) or [api_key]
        self._client = self._new_client(keys[0])
        self._extra_clients = [self._new_client(key) for key in keys[1:]]
        self._dead_keys: dict[int, float] = {}
        self._next_key = 0

    def _new_client(self, key: str) -> AsyncOpenAI:
        config = self._config
        return AsyncOpenAI(
            api_key=key,
            base_url=self._base_url,
            max_retries=0,
            timeout=httpx.Timeout(
                config.http_read_timeout,
                connect=config.http_connect_timeout,
                read=config.http_read_timeout,
                write=config.http_write_timeout,
            ),
        )

    def _clients(self) -> list[AsyncOpenAI]:
        return [self._client, *self._extra_clients]

    @staticmethod
    def _cooldown_key(model: str, key_index: int) -> str:
        return model if key_index == 0 else f"{model}#{key_index}"

    def _key_ready(self, model: str, key_index: int) -> bool:
        """Whether this key may be tried for this model right now."""
        now = time.monotonic()
        if self._dead_keys.get(key_index, 0.0) > now:
            return False
        return self._cooldowns.get(self._cooldown_key(model, key_index), 0.0) <= now

    def cooldown_left(self, model: str) -> float:
        """Seconds until some key may try this model again (0 when it is ready)."""
        now = time.monotonic()
        waits = [
            max(0.0, self._cooldowns.get(self._cooldown_key(model, i), 0.0) - now)
            for i in range(len(self._clients()))
            if self._dead_keys.get(i, 0.0) <= now
        ]
        return min(waits, default=0.0)

    async def list_models(self) -> list[str]:
        """Model IDs from the provider's OpenAI-compatible /models endpoint."""
        return sorted([model.id async for model in self._client.models.list()])

    async def cleanup(self) -> None:
        """Release HTTP client resources."""
        client = getattr(self, "_client", None)
        if client is not None:
            await client.close()
        for extra in getattr(self, "_extra_clients", []):
            await extra.close()

    @abstractmethod
    def _build_request_body(self, request: Any) -> dict:
        """Build request body. Must be implemented by subclasses."""

    def _handle_extra_reasoning(self, delta: Any, sse: SSEBuilder) -> Iterator[str]:
        """Hook for provider-specific reasoning (e.g. OpenRouter reasoning_details)."""
        return iter(())

    def _prepare_body(self, body: dict) -> dict:
        """Hook: provider-specific changes to the finished request body."""
        return body

    def _remember_tool_extra(self, tool_id: str, tool_call: Any) -> None:
        """Hook: keep provider data that must be sent back with this tool call."""

    def _process_tool_call(self, tc: dict, sse: SSEBuilder) -> Iterator[str]:
        """Process a single tool call delta and yield SSE events."""
        tc_index = tc.get("index", 0)
        if tc_index < 0:
            tc_index = len(sse.blocks.tool_states)

        fn_delta = tc.get("function") or {}
        incoming_name = fn_delta.get("name")
        if incoming_name is not None or tc_index not in sse.blocks.tool_states:
            sse.blocks.register_tool_name(tc_index, incoming_name or "")
        state = sse.blocks.tool_states[tc_index]
        if tc.get("id") and not state.started:
            state.tool_id = tc["id"]

        # Start the block on the first arguments: by then the name, which some
        # providers send after the id or in fragments, is complete.
        args = fn_delta.get("arguments")
        if args:
            if not state.started:
                yield sse.start_tool_block(
                    tc_index,
                    state.tool_id or f"tool_{uuid.uuid4()}",
                    state.name or "tool_call",
                )

            current_name = state.name
            if current_name == "Task":
                parsed = sse.blocks.buffer_task_args(tc_index, args)
                if parsed is not None:
                    yield sse.emit_tool_delta(tc_index, json.dumps(parsed))
                return

            yield sse.emit_tool_delta(tc_index, args)

    async def _open_stream(self, body: dict, tag: str) -> Any:
        """Start the stream, retrying 400s we can fix: output limit, then images."""
        model = body.get("model", "")
        clients = self._clients()
        while True:
            index = self._next_key if self._next_key < len(clients) else 0
            if not self._key_ready(model, index):
                # Another key that is free right now, else try this one (it raises).
                index = next(
                    (i for i in range(len(clients)) if self._key_ready(model, i)),
                    index,
                )
            try:
                stream = await self._rate_limiter.execute_with_retry(
                    clients[index].chat.completions.create,
                    max_retries=0,  # Claude Code and fallback chains do the retrying
                    **body,
                    stream=True,
                )
                self._next_key = index
                return stream
            except BadRequestError as e:
                fixed = self._fix_bad_request(body, str(e), tag)
                if fixed is None:
                    raise
                body = fixed  # each fix strictly shrinks the request, so this ends
            except (openai.RateLimitError, openai.AuthenticationError) as e:
                if len(clients) == 1:
                    raise
                if isinstance(e, openai.RateLimitError):
                    self._start_cooldown(model, e, index)
                else:
                    self._dead_keys[index] = time.monotonic() + 3600.0
                    logger.warning(
                        "{}: key #{} was rejected, skipping it 1h", tag, index + 1
                    )
                spare = [i for i in range(len(clients)) if self._key_ready(model, i)]
                if not spare:
                    raise
                logger.warning(
                    "{}: key #{} failed, switching to key #{}",
                    tag,
                    index + 1,
                    spare[0] + 1,
                )
                self._next_key = spare[0]

    def _fix_bad_request(self, body: dict, error: str, tag: str) -> dict | None:
        """A smaller request the provider should accept, remembered per model, or None."""
        model = body.get("model", "")
        limit = max_tokens_limit(error, body.get("max_tokens"))
        if limit:
            logger.warning("{}: {} allows max_tokens={}, retrying", tag, model, limit)
            self._max_tokens_caps[model] = limit
            return {**body, "max_tokens": limit}
        if has_images(body):
            logger.warning("{}: {} rejected images, retrying without", tag, model)
            self._text_only_models.add(model)
            return strip_images(body)
        return None

    def _start_cooldown(self, model: str, error: Exception, key_index: int = 0) -> None:
        """Remember a 429 for this key, for as long as Retry-After says (default 60s)."""
        headers = getattr(getattr(error, "response", None), "headers", {})
        try:
            seconds = float(headers["retry-after"])
        except KeyError, TypeError, ValueError:
            seconds = 60.0
        until = time.monotonic() + min(max(seconds, 1.0), 3600.0)
        self._cooldowns[self._cooldown_key(model, key_index)] = until

    def _skip_too_large(self, model: str, error: Exception | None = None) -> None:
        """A 413 means the request exceeds this model's limit (e.g. Groq's tokens per
        minute). When the error names the limit ("Limit 8000, Requested 26156"), only
        requests above it skip the model, so small ones still use it. Otherwise the
        model is skipped for a while instead of failing every request first."""
        match = _LIMIT.search(str(error)) if error else None
        if match and int(match.group(1)) > 0:
            self._size_limits[model] = int(match.group(1))
            return
        for index in range(len(self._clients())):  # the size limit is the model's
            self._cooldowns[self._cooldown_key(model, index)] = time.monotonic() + 300.0

    async def _wait_for_cooldown(self, model: str, tag: str, can_raise: bool) -> None:
        """Never spend a request on a model that is still rate limited."""
        now = time.monotonic()
        waits = [
            self._cooldowns.get(self._cooldown_key(model, i), 0.0) - now
            for i in range(len(self._clients()))
            if self._dead_keys.get(i, 0.0) <= now
        ]
        cooling = min(waits, default=0.0)  # the soonest key to be ready again
        if cooling <= 0:
            return
        # Fail at once if a fallback or an HTTP error can take over, or it's long.
        if can_raise or cooling > 60.0:
            raise RateLimitError(
                f"{model} is rate limited or refused the request size; "
                f"skipping it for {cooling:.0f}s more"
            )
        logger.warning("{}: {} cooling down, waiting {:.0f}s", tag, model, cooling)
        await asyncio.sleep(cooling)

    def _flush_task_arg_buffers(self, sse: SSEBuilder) -> Iterator[str]:
        """Emit buffered Task args as a single JSON delta (best-effort)."""
        for tool_index, out in sse.blocks.flush_task_arg_buffers():
            yield sse.emit_tool_delta(tool_index, out)

    async def stream_response(
        self,
        request: Any,
        input_tokens: int = 0,
        *,
        request_id: str | None = None,
        raise_before_output: bool = False,
    ) -> AsyncIterator[str]:
        """Stream response in Anthropic SSE format."""
        with logger.contextualize(request_id=request_id):
            async for event in self._stream_response_impl(
                request, input_tokens, request_id, raise_before_output
            ):
                yield event

    async def _stream_response_impl(
        self,
        request: Any,
        input_tokens: int,
        request_id: str | None,
        raise_before_output: bool = False,
    ) -> AsyncIterator[str]:
        """Shared streaming implementation."""
        tag = self._provider_name
        message_id = f"msg_{uuid.uuid4()}"
        sse = SSEBuilder(message_id, request.model, input_tokens)

        body = self._prepare_body(self._build_request_body(request))
        if self._config.lean:
            body = shrink_body(body)
        if self._config.tool_result_max_chars:
            body = trim_tool_results(body, self._config.tool_result_max_chars)
        model = body.get("model", "")
        if model in self._text_only_models:
            body = strip_images(body)
        cap = self._max_tokens_caps.get(model)
        if cap and body.get("max_tokens", 0) > cap:
            body["max_tokens"] = cap
        req_tag = f" request_id={request_id}" if request_id else ""
        logger.info(
            "{}_STREAM:{} model={} msgs={} tools={}",
            tag,
            req_tag,
            body.get("model"),
            len(body.get("messages", [])),
            len(body.get("tools", [])),
        )

        yield sse.message_start()

        think_parser = ThinkTagParser()
        heuristic_parser = HeuristicToolParser()

        finish_reason = None
        saw_content = False
        text_tool_calls = 0
        usage_info = None

        limit = self._size_limits.get(model, 0)
        if limit and raise_before_output:
            size = _estimate_tokens(body)
            if size > limit:
                raise RateLimitError(
                    f"{model} takes about {limit} tokens per request; "
                    f"this one is about {size}"
                )

        async with self._rate_limiter.concurrency_slot():
            try:
                await self._wait_for_cooldown(model, tag, raise_before_output)
                stream = await self._open_stream(body, tag)
                async for chunk in stream:
                    if getattr(chunk, "usage", None):
                        usage_info = chunk.usage

                    if not chunk.choices:
                        continue

                    choice = chunk.choices[0]
                    # Read before the delta check: some providers end with delta=None.
                    if choice.finish_reason:
                        finish_reason = choice.finish_reason
                        logger.debug("{} finish_reason: {}", tag, finish_reason)

                    delta = choice.delta
                    if delta is None:
                        continue

                    # Handle reasoning_content (OpenAI extended format)
                    reasoning = getattr(delta, "reasoning_content", None)
                    if reasoning:
                        for event in sse.ensure_thinking_block():
                            yield event
                        yield sse.emit_thinking_delta(reasoning)

                    # Provider-specific extra reasoning (e.g. OpenRouter reasoning_details)
                    for event in self._handle_extra_reasoning(delta, sse):
                        yield event

                    # Handle text content
                    if delta.content:
                        saw_content = True
                        for part in think_parser.feed(delta.content):
                            if part.type == ContentType.THINKING:
                                for event in sse.ensure_thinking_block():
                                    yield event
                                yield sse.emit_thinking_delta(part.content)
                            else:
                                filtered_text, detected_tools = heuristic_parser.feed(
                                    part.content
                                )

                                if filtered_text:
                                    for event in sse.ensure_text_block():
                                        yield event
                                    yield sse.emit_text_delta(filtered_text)

                                for tool_use in detected_tools:
                                    text_tool_calls += 1
                                    for event in sse.close_content_blocks():
                                        yield event

                                    block_idx = sse.blocks.allocate_index()
                                    yield sse.content_block_start(
                                        block_idx,
                                        "tool_use",
                                        id=tool_use["id"],
                                        name=tool_use["name"],
                                    )
                                    yield sse.content_block_delta(
                                        block_idx,
                                        "input_json_delta",
                                        json.dumps(tool_use["input"]),
                                    )
                                    yield sse.content_block_stop(block_idx)

                    # Handle native tool calls
                    if delta.tool_calls:
                        for event in sse.close_content_blocks():
                            yield event
                        for tc in delta.tool_calls:
                            fn = tc.function  # None on id-only deltas
                            index = tc.index
                            if index is None:  # some providers omit it
                                states = sse.blocks.tool_states
                                new_call = tc.id or (fn and fn.name) or not states
                                index = len(states) if new_call else max(states)
                            tc_info = {
                                "index": index,
                                "id": tc.id,
                                "function": {
                                    "name": fn.name if fn else None,
                                    "arguments": fn.arguments if fn else None,
                                },
                            }
                            for event in self._process_tool_call(tc_info, sse):
                                yield event
                            state = sse.blocks.tool_states.get(index)
                            tool_id = tc.id or (state.tool_id if state else None)
                            if tool_id:
                                self._remember_tool_extra(tool_id, tc)

                # A stream that stops with no output and no finish_reason was cut
                # off; reporting end_turn would make an agent silently give up.
                if (
                    finish_reason is None
                    and not saw_content
                    and sse.blocks.next_index == 0
                    and not sse.blocks.tool_states
                ):
                    raise APIError(
                        "Provider closed the stream without any output",
                        status_code=502,
                    )

            except Exception as e:
                logger.error("{}_ERROR:{} {}: {}", tag, req_tag, type(e).__name__, e)
                mapped_e = map_error(e)
                USAGE.record(f"{tag.lower()}/{model}", failed=True)
                if isinstance(e, openai.RateLimitError) and not self._extra_clients:
                    self._start_cooldown(model, e)
                elif getattr(e, "status_code", None) == 413:
                    self._skip_too_large(model, e)
                if raise_before_output and sse.blocks.next_index == 0:
                    raise mapped_e from e
                error_message = append_request_id(
                    get_user_facing_error_message(
                        mapped_e, read_timeout_s=self._config.http_read_timeout
                    ),
                    request_id,
                )
                logger.info(
                    "{}_STREAM: Emitting SSE error event for {}{}",
                    tag,
                    type(e).__name__,
                    req_tag,
                )
                # Open blocks stay open: Claude Code keeps only completed blocks, so a
                # half-streamed tool call is never run with cut-off arguments.
                yield sse.error_event(
                    getattr(mapped_e, "error_type", "api_error"), error_message
                )
                return

        # Flush remaining content
        remaining = think_parser.flush()
        if remaining:
            if remaining.type == ContentType.THINKING:
                for event in sse.ensure_thinking_block():
                    yield event
                yield sse.emit_thinking_delta(remaining.content)
            else:
                # Only a partial "<..." tag can be left: it cannot finish a tool call.
                text, _ = heuristic_parser.feed(remaining.content)
                if text:
                    for event in sse.ensure_text_block():
                        yield event
                    yield sse.emit_text_delta(text)

        for tool_use in heuristic_parser.flush():
            text_tool_calls += 1
            for event in sse.close_content_blocks():
                yield event

            block_idx = sse.blocks.allocate_index()
            yield sse.content_block_start(
                block_idx,
                "tool_use",
                id=tool_use["id"],
                name=tool_use["name"],
            )
            yield sse.content_block_delta(
                block_idx,
                "input_json_delta",
                json.dumps(tool_use["input"]),
            )
            yield sse.content_block_stop(block_idx)

        leftover = heuristic_parser.flush_text()
        if leftover:
            for event in sse.ensure_text_block():
                yield event
            yield sse.emit_text_delta(leftover)

        if (
            sse.blocks.text_index == -1
            and not sse.blocks.tool_states
            and not text_tool_calls
        ):
            for event in sse.ensure_text_block():
                yield event
            yield sse.emit_text_delta(" ")

        # Tools that never received arguments still need their block.
        for index, state in list(sse.blocks.tool_states.items()):
            if not state.started and state.name:
                yield sse.start_tool_block(
                    index, state.tool_id or f"tool_{uuid.uuid4()}", state.name
                )

        for event in self._flush_task_arg_buffers(sse):
            yield event

        for event in sse.close_all_blocks():
            yield event

        output_tokens = (
            usage_info.completion_tokens
            if usage_info and hasattr(usage_info, "completion_tokens")
            else sse.estimate_output_tokens()
        )
        provider_input = getattr(usage_info, "prompt_tokens", None)
        if isinstance(provider_input, int):
            logger.debug(
                "TOKEN_ESTIMATE: our={} provider={} diff={:+d}",
                input_tokens,
                provider_input,
                provider_input - input_tokens,
            )
        USAGE.record(
            f"{tag.lower()}/{model}",
            provider_input if isinstance(provider_input, int) else input_tokens,
            output_tokens,
        )
        stop_reason = map_stop_reason(finish_reason)
        # Text-parsed tool calls, and some providers' native ones, end with "stop".
        if stop_reason == "end_turn" and (text_tool_calls or sse.blocks.tool_states):
            stop_reason = "tool_use"
        yield sse.message_delta(stop_reason, output_tokens)
        yield sse.message_stop()
