"""The home page at / and the chat page at /fcc/chat."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from api import home_page, local_page
from api.app import app
from config.settings import get_settings

LOCAL = {"host": "127.0.0.1:8082"}
HTML = {**LOCAL, "accept": "text/html,application/xhtml+xml"}
CHAT = {**LOCAL, "x-fcc-chat": home_page.CHAT_TOKEN, "content-type": "application/json"}
KEY = "gsk_abcdefgh12345678"


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("FCC_SECRETS_FILE", str(tmp_path / "secrets.env"))
    monkeypatch.setenv("FCC_MODELS_FILE", str(tmp_path / "models.env"))
    monkeypatch.setenv("PROXY_AUTH_TOKEN", "")
    monkeypatch.setenv("GROQ_API_KEY", "")
    monkeypatch.setenv("MODEL", "groq/openai/gpt-oss-20b")
    get_settings.cache_clear()
    local_page.TOKENS.clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def client():
    return TestClient(app, client=("127.0.0.1", 50000), follow_redirects=False)


def _body(text="hi", model="tier:sonnet"):
    return json.dumps({"model": model, "messages": [{"role": "user", "content": text}]})


def test_root_is_json_unless_a_local_browser_asks_for_html(client):
    assert client.get("/", headers=LOCAL).json()["status"] == "ok"
    page = client.get("/", headers=HTML)
    assert page.headers["content-type"].startswith("text/html")
    assert "Free Claude Code" in page.text
    assert 'href="/fcc/chat"' in page.text
    assert page.headers["cache-control"] == "no-store"


def test_home_page_is_not_served_to_a_foreign_host(client):
    response = client.get("/", headers={"host": "evil.example", "accept": "text/html"})
    assert response.json()["status"] == "ok"


def test_home_page_counts_keys_and_never_shows_them(client, monkeypatch):
    assert "No API key yet" in client.get("/", headers=HTML).text
    monkeypatch.setenv("GROQ_API_KEY", f"{KEY},{KEY}2")
    get_settings.cache_clear()
    page = client.get("/", headers=HTML).text
    assert "Groq: 2 keys" in page
    assert KEY not in page


def test_home_page_hides_the_proxy_token(client, monkeypatch):
    monkeypatch.setenv("PROXY_AUTH_TOKEN", "secret-proxy-token")
    get_settings.cache_clear()
    assert "secret-proxy-token" not in client.get("/", headers=HTML).text


def test_chat_page_lists_tiers_and_free_models(client):
    page = client.get("/fcc/chat", headers=LOCAL)
    assert page.status_code == 200
    assert 'value="tier:sonnet" selected' in page.text
    assert 'value="model:groq/openai/gpt-oss-20b"' in page.text
    assert home_page.CHAT_TOKEN in page.text
    assert "script-src 'self'" in page.headers["content-security-policy"]


def test_chat_script_is_served_locally_only(client):
    ok = client.get("/fcc/chat.js", headers=LOCAL)
    assert ok.status_code == 200
    assert "javascript" in ok.headers["content-type"]
    assert (
        client.get("/fcc/chat.js", headers={"host": "evil.example"}).status_code == 403
    )


def test_chat_send_needs_the_page_token(client):
    headers = {**CHAT, "x-fcc-chat": "wrong"}
    assert (
        client.post("/fcc/chat/send", content=_body(), headers=headers).status_code
        == 403
    )
    no_token = {k: v for k, v in CHAT.items() if k != "x-fcc-chat"}
    assert (
        client.post("/fcc/chat/send", content=_body(), headers=no_token).status_code
        == 403
    )


@pytest.mark.parametrize(
    "payload",
    [
        "not json",
        "[]",
        json.dumps({"messages": []}),
        json.dumps({"messages": [{"role": "system", "content": "x"}]}),
        json.dumps({"messages": [{"role": "assistant", "content": "x"}]}),
        json.dumps({"messages": [{"role": "user", "content": " "}]}),
        json.dumps({"messages": [{"role": "user", "content": "x" * 20_001}]}),
        _body(model="model:openai/gpt-5"),
        _body(model="tier:ultra"),
        _body(model="groq/openai/gpt-oss-20b"),
    ],
)
def test_chat_send_rejects_bad_requests(client, payload):
    response = client.post("/fcc/chat/send", content=payload, headers=CHAT)
    assert response.status_code == 400


def _gateway(seen, status=200, body=None):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        events = (
            'event: content_block_delta\ndata: {"type":"content_block_delta","delta":'
            '{"type":"text_delta","text":"Hello"}}\n\n'
        )
        return httpx.Response(
            status,
            content=body or events,
            headers={
                "content-type": "text/event-stream"
                if status == 200
                else "application/json"
            },
        )

    return lambda base_url: httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url=base_url
    )


def test_chat_send_streams_the_gateway_answer(client, monkeypatch):
    seen: list[httpx.Request] = []
    monkeypatch.setattr(home_page, "new_client", _gateway(seen))
    response = client.post("/fcc/chat/send", content=_body(), headers=CHAT)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert '"text":"Hello"' in response.text
    request = seen[0]
    assert request.url.path == "/v1/messages"
    assert request.headers["x-api-key"] == "freecc"
    assert "x-fcc-no-fallback" not in request.headers
    sent = json.loads(request.content)
    assert sent["model"] == "claude-sonnet"
    assert sent["stream"] is True
    assert sent["messages"] == [{"role": "user", "content": "hi"}]


def test_chat_send_pins_a_chosen_model_without_fallback(client, monkeypatch):
    seen: list[httpx.Request] = []
    monkeypatch.setattr(home_page, "new_client", _gateway(seen))
    chosen = "model:groq/openai/gpt-oss-20b"
    client.post("/fcc/chat/send", content=_body(model=chosen), headers=CHAT)
    assert seen[0].headers["x-api-key"] == "freecc:groq/openai/gpt-oss-20b"
    assert seen[0].headers["x-fcc-no-fallback"] == "1"


def test_chat_send_uses_the_proxy_token_server_side(client, monkeypatch):
    monkeypatch.setenv("PROXY_AUTH_TOKEN", "secret-proxy-token")
    get_settings.cache_clear()
    seen: list[httpx.Request] = []
    monkeypatch.setattr(home_page, "new_client", _gateway(seen))
    response = client.post("/fcc/chat/send", content=_body(), headers=CHAT)
    assert seen[0].headers["x-api-key"] == "secret-proxy-token"
    assert "secret-proxy-token" not in response.text


def test_chat_send_passes_gateway_errors_on(client, monkeypatch):
    error = json.dumps({"error": {"message": "Refusing possibly paid model"}})
    monkeypatch.setattr(home_page, "new_client", _gateway([], status=400, body=error))
    response = client.post("/fcc/chat/send", content=_body(), headers=CHAT)
    assert response.status_code == 400
    assert "Refusing possibly paid model" in response.text


def test_chat_send_reports_an_unreachable_gateway(client, monkeypatch):
    def refuse(request):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(
        home_page,
        "new_client",
        lambda base_url: httpx.AsyncClient(
            transport=httpx.MockTransport(refuse), base_url=base_url
        ),
    )
    response = client.post("/fcc/chat/send", content=_body(), headers=CHAT)
    assert response.status_code == 502
    assert "Could not reach the gateway" in response.text
