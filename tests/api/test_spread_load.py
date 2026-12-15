from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from api import routes
from api.app import app
from api.routes import spread_models
from config.settings import get_settings

CHAIN = ["groq/a", "gemini/b", "open_router/c:free"]


@pytest.fixture(autouse=True)
def _reset():
    routes._spread_next.clear()
    yield
    routes._spread_next.clear()


def test_first_model_rotates_round_robin():
    firsts = [spread_models(list(CHAIN), 3, ready=lambda m: True)[0] for _ in range(4)]
    assert firsts == ["groq/a", "gemini/b", "open_router/c:free", "groq/a"]


def test_the_rest_keep_their_order_and_nothing_is_lost():
    spread_models(list(CHAIN), 3, ready=lambda m: True)
    out = spread_models(list(CHAIN), 3, ready=lambda m: True)
    assert out == ["gemini/b", "groq/a", "open_router/c:free"]


def test_cooling_models_are_skipped():
    out = spread_models(list(CHAIN), 3, ready=lambda m: m != "groq/a")
    assert out[0] == "gemini/b"
    assert sorted(out) == sorted(CHAIN)


def test_nothing_changes_when_no_model_is_ready():
    assert spread_models(list(CHAIN), 3, ready=lambda m: False) == CHAIN


def test_automatic_fallbacks_stay_at_the_end():
    models = [*CHAIN, "groq/auto-fallback"]
    for _ in range(5):
        assert spread_models(list(models), 3, ready=lambda m: True)[-1] == (
            "groq/auto-fallback"
        )


def test_a_single_model_is_untouched():
    assert spread_models(["groq/a", "gemini/b"], 1) == ["groq/a", "gemini/b"]


@pytest.fixture
def _settings(monkeypatch):
    monkeypatch.setenv("PROXY_AUTH_TOKEN", "")
    monkeypatch.setenv("FREE_MODELS_ONLY", "true")
    monkeypatch.setenv("MODEL", "groq/openai/gpt-oss-20b")
    monkeypatch.setenv(
        "MODEL_SONNET", "groq/openai/gpt-oss-120b,gemini/models/gemini-2.5-flash"
    )
    monkeypatch.setenv("AUTO_SWITCH", "false")
    monkeypatch.setenv("GROQ_API_KEY", "key-one-12345")
    monkeypatch.setenv("GEMINI_API_KEY", "key-two-67890")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _first_models(monkeypatch, spread: str, count: int) -> list[str]:
    seen: list[str] = []

    class Provider:
        def __init__(self, name):
            self.name = name

        async def stream_response(self, request, **kwargs):
            seen.append(self.name)
            yield "event: message_start\ndata: {}\n\n"
            yield "event: message_stop\ndata: {}\n\n"

    def provider_for(provider_type):
        return Provider(provider_type)

    monkeypatch.setenv("SPREAD_LOAD", spread)
    get_settings.cache_clear()
    payload = {
        "model": "claude-sonnet-5",
        "max_tokens": 50,
        "messages": [{"role": "user", "content": "hi"}],
    }
    with patch("api.routes.get_provider_for_type", provider_for):
        client = TestClient(app)
        for _ in range(count):
            assert client.post("/v1/messages", json=payload).status_code == 200
    return seen


def test_requests_rotate_only_when_spread_load_is_on(_settings, monkeypatch):
    assert _first_models(monkeypatch, "true", 4) == ["groq", "gemini", "groq", "gemini"]
    routes._spread_next.clear()
    assert _first_models(monkeypatch, "false", 3) == ["groq", "groq", "groq"]
