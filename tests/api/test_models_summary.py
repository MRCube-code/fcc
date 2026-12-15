from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from api.app import app
from api.dependencies import _provider_config
from config.settings import Settings, get_settings
from providers.open_router import OPENROUTER_BASE_URL


@pytest.fixture(autouse=True)
def _settings(monkeypatch):
    monkeypatch.setenv("PROXY_AUTH_TOKEN", "")
    monkeypatch.setenv("FREE_MODELS_ONLY", "true")
    monkeypatch.setenv("MODEL", "groq/openai/gpt-oss-20b")
    monkeypatch.setenv("MODEL_HAIKU", "groq/openai/gpt-oss-20b,cerebras/llama3.1-8b")
    monkeypatch.setenv("MODEL_SONNET", "open_router/foo/bar:free")
    monkeypatch.setenv("GROQ_API_KEY", "key-one-12345,key-two-67890")
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_models_summary_shows_tiers_keys_and_free_status():
    with patch("api.routes.peek_provider", return_value=None):
        body = TestClient(app).get("/fcc/models").json()
    assert body["free_models_only"] is True
    haiku = body["tiers"]["haiku"]
    assert [e["model"] for e in haiku] == [
        "groq/openai/gpt-oss-20b",
        "cerebras/llama3.1-8b",
    ]
    assert haiku[0]["free"] is True
    assert haiku[0]["keys"] == 2
    assert haiku[1]["free"] is False
    assert body["tiers"]["sonnet"][0]["keys"] == 0
    assert body["tiers"]["opus"] == []


def test_models_summary_never_returns_key_values():
    with patch("api.routes.peek_provider", return_value=None):
        text = TestClient(app).get("/fcc/models").text
    assert "key-one" not in text
    assert "key-two" not in text


def test_models_summary_reports_cooldowns():
    class Provider:
        def cooldown_left(self, model: str) -> float:
            return 42.4 if model == "openai/gpt-oss-20b" else 0.0

    with patch("api.routes.peek_provider", return_value=Provider()):
        body = TestClient(app).get("/fcc/models").json()
    assert body["tiers"]["haiku"][0]["cooldown_seconds"] == 42


def _settings_with(timeouts: str) -> Settings:
    return Settings.model_validate(
        {"PROVIDER_READ_TIMEOUTS": timeouts, "HTTP_READ_TIMEOUT": 300}
    )


def test_read_timeout_per_provider_with_a_global_fallback():
    settings = _settings_with("gemini=120, open_router=45.5")
    assert settings.read_timeout_for("gemini") == 120
    assert settings.read_timeout_for("open_router") == 45.5
    assert settings.read_timeout_for("groq") == 300


@pytest.mark.parametrize(
    "value", ["gemini=abc", "gemini=0", "gemini=-5", "=7", "gemini"]
)
def test_bad_timeout_entries_are_ignored(value):
    settings = _settings_with(value)
    assert settings.read_timeout_for("gemini") == 300
    assert settings.read_timeout_for("") == 300


def test_provider_config_uses_the_provider_timeout():
    settings = _settings_with("open_router=45")
    config = _provider_config(settings, "k", OPENROUTER_BASE_URL)
    assert config.http_read_timeout == 45
