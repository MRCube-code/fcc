from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from api.app import app
from api.routes import allowed_models
from config.settings import get_settings
from providers.exceptions import InvalidRequestError


@pytest.fixture(autouse=True)
def _default_settings(monkeypatch):
    monkeypatch.setenv("PROXY_AUTH_TOKEN", "")
    monkeypatch.setenv("FREE_MODELS_ONLY", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_paid_picked_model_is_refused_without_calling_a_provider():
    with patch("api.routes.get_provider_for_type") as get:
        response = TestClient(app).post(
            "/v1/messages",
            json={
                "model": "claude-fcc/open_router/anthropic/claude-3-opus",
                "max_tokens": 10,
                "messages": [{"role": "user", "content": "hi"}],
            },
        )
    assert response.status_code == 400
    assert "paid" in response.text
    get.assert_not_called()


def test_client_extra_body_cannot_swap_the_model():
    seen = []

    async def stream(request, **kwargs):
        seen.append(request.extra_body)
        yield "event: message_stop\ndata: {}\n\n"

    provider = MagicMock()
    provider.stream_response = stream
    with patch("api.routes.get_provider_for_type", return_value=provider):
        TestClient(app).post(
            "/v1/messages",
            json={
                "model": "claude-fcc/open_router/step:free",
                "max_tokens": 10,
                "messages": [{"role": "user", "content": "hi"}],
                "extra_body": {"models": ["anthropic/claude-opus-4"]},
            },
        )
    assert seen == [None]


def _free_only_settings():
    return SimpleNamespace(free_models_only=True, configured_models=dict)


def test_a_free_fallback_does_not_rescue_a_paid_requested_model():
    chain = ["open_router/anthropic/claude-3-opus", "groq/a"]
    with pytest.raises(InvalidRequestError, match="claude-3-opus"):
        allowed_models(chain, _free_only_settings(), requested=1)


def test_a_paid_model_in_the_requested_chain_is_skipped_for_a_free_one():
    chain = ["open_router/anthropic/claude-3-opus", "groq/a", "groq/b"]
    assert allowed_models(chain, _free_only_settings(), requested=2) == [
        "groq/a",
        "groq/b",
    ]
