import pytest

from config.free_models import is_chat_model, is_free_model
from config.settings import Settings


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        ("open_router/recursive/flint-v1.1:free", True),
        ("open_router/anthropic/claude-3-opus", False),
        ("open_router/~vendor/x:free", False),
        ("groq/openai/gpt-oss-120b", True),
        ("gemini/models/gemini-3.8-flash", True),
        ("gemini/models/gemini-3.1-pro-preview", False),
        ("gemini/models/gemini-4-argon", False),
        ("deepseek/deepseek-chat", False),
        ("cerebras/gpt-oss-120b", False),
        ("mistral/mistral-small-latest", False),
    ],
)
def test_is_free_model(model, expected):
    assert is_free_model(model) is expected


def test_unknown_price_providers_need_explicit_configuration():
    assert is_free_model("custom/x", configured={"custom/x"})
    # Billing-linked providers stay refused even when configured by hand.
    assert not is_free_model("cerebras/a", configured={"cerebras/a"})
    assert not is_free_model("mistral/a", configured={"mistral/a"})
    assert not is_free_model("custom/y", configured={"custom/x"})
    # Configuration never unlocks an OpenRouter model without the :free suffix.
    assert not is_free_model("open_router/a/b", configured={"open_router/a/b"})


@pytest.mark.parametrize(
    ("model_id", "expected"),
    [
        ("openai/gpt-oss-120b", True),
        ("whisper-large-v3-turbo", False),
        ("canopylabs/orpheus-v1-english", False),
        ("meta-llama/llama-prompt-guard-2-22m", False),
        ("openai/gpt-oss-safeguard-20b", False),
        ("models/aqa", False),
        ("models/gemini-3.1-flash-live-preview", False),
        ("models/gemini-3.5-flash", True),
        ("acme/olive-chat", True),
    ],
)
def test_is_chat_model(model_id, expected):
    assert is_chat_model(model_id) is expected


def _settings(**values):
    # Fields with a validation alias are filled by their env name, not their attribute name.
    return Settings.model_validate(values)


def test_picked_model_falls_back_to_the_model_chain():
    s = _settings(model="groq/a,open_router/b:free")
    assert s.model_chain("gemini/c") == ["gemini/c", "groq/a", "open_router/b:free"]
    assert s.model_chain("groq/a") == ["groq/a", "open_router/b:free"]
    assert s.model_chain(None) == ["groq/a", "open_router/b:free"]


def test_auto_switch_off_keeps_only_the_picked_model():
    s = _settings(model="groq/a,open_router/b:free", AUTO_SWITCH=False)
    assert s.model_chain("gemini/c") == ["gemini/c"]


def test_fallback_can_be_turned_off_for_one_request():
    s = _settings(model="groq/a,open_router/b:free")
    assert s.model_chain("gemini/c", fallback=False) == ["gemini/c"]
    assert s.model_chain(None, fallback=False) == ["groq/a", "open_router/b:free"]


def test_each_tier_has_its_own_fallback_group():
    s = _settings(
        model="groq/z",
        MODEL_HAIKU="groq/a,gemini/b",
        MODEL_FABLE="open_router/c:free",
    )
    assert s.resolve_model("claude-haiku-5-5") == "groq/a,gemini/b"
    assert s.resolve_model("claude-fable-5-2") == "open_router/c:free"
    assert s.resolve_model("claude-sonnet-5-5") == "groq/z"  # no group: MODEL
    # the group is tried in order, then MODEL as the last resort
    chain = s.model_chain(s.resolve_model("claude-haiku-5-5"))
    assert chain == ["groq/a", "gemini/b", "groq/z"]
    assert s.configured_models()["open_router/c:free"] == ["MODEL_FABLE"]
