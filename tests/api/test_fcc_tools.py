"""The /fcc buttons: test all models, and restart the gateway."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from api import fcc_tools, local_page
from api.app import app
from config.settings import get_settings

LOCAL = {"host": "127.0.0.1:8082"}


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("FCC_MODELS_FILE", str(tmp_path / "models.env"))
    monkeypatch.setenv("FCC_SECRETS_FILE", str(tmp_path / "secrets.env"))
    monkeypatch.setenv("PROXY_AUTH_TOKEN", "")
    monkeypatch.setenv("MODEL", "groq/openai/gpt-oss-20b")
    get_settings.cache_clear()
    local_page.TOKENS.clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def client():
    return TestClient(app, client=("127.0.0.1", 50000), follow_redirects=False)


def _token() -> str:
    return local_page.new_token()


def _entry(model, *, free=True, cooldown=0):
    return {"model": model, "free": free, "cooldown_seconds": cooldown}


# ---- the health check -------------------------------------------------------------


async def _fake_gateway(scope, receive, send):
    """Answers like the gateway: the pinned model decides the result."""
    message = await receive()
    body = json.loads(message.get("body") or b"{}")
    has_image = any(
        isinstance(m["content"], list)
        and any(block.get("type") == "image" for block in m["content"])
        for m in body.get("messages", [])
    )
    headers = dict(scope["headers"])
    pinned = headers[b"x-api-key"].decode().partition(":")[2]
    assert headers[b"x-fcc-no-fallback"] == b"1"
    if "limited" in pinned:
        status, body = 429, {"error": {"message": "Rate limit reached"}}
    elif "gone" in pinned:
        status, body = 404, {"error": {"message": "no such model"}}
    else:
        answer = "ok"
        if has_image:
            answer = "Red." if "sees" in pinned else "I do not see an image."
        status, body = 200, {"content": [{"type": "text", "text": answer}]}
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [(b"content-type", b"application/json")],
        }
    )
    await send({"type": "http.response.body", "body": json.dumps(body).encode()})


@pytest.mark.asyncio
async def test_check_models_reports_each_model(monkeypatch):
    monkeypatch.setattr(
        fcc_tools,
        "models_to_test",
        lambda settings: [
            _entry("groq/good"),
            _entry("gemini/sees"),
            _entry("groq/limited"),
            _entry("gemini/gone"),
            _entry("cerebras/paid", free=False),
            _entry("gemini/cold", cooldown=30),
        ],
    )
    settings = get_settings()
    results = await fcc_tools.check_models(_fake_gateway, settings)
    by_model = {model: (result, detail) for model, result, detail, *_ in results}
    sees = {model: image for model, *_, image in results}
    assert [m for m, *_ in results] == [
        "groq/good",
        "gemini/sees",
        "groq/limited",
        "gemini/gone",
        "cerebras/paid",
        "gemini/cold",
    ]
    assert by_model["groq/good"][0] == "works"
    assert sees["groq/good"] == "no"
    assert sees["gemini/sees"] == "yes"
    assert sees["groq/limited"] == "-"
    assert sees["cerebras/paid"] == "-"
    assert by_model["groq/limited"][0] == "failed"
    assert by_model["groq/limited"][1].startswith("rate limited")
    assert by_model["gemini/gone"][1].startswith("model not found")
    assert by_model["cerebras/paid"] == ("skipped", "refused: not a free model")
    assert by_model["gemini/cold"] == ("skipped", "cooling down 30s")


def test_status_for_codes():
    assert fcc_tools.status_for(401, "") == "key rejected"
    assert fcc_tools.status_for(402, "") == "needs payment (not free)"
    assert fcc_tools.status_for(429, "") == "rate limited"
    assert fcc_tools.status_for(503, "") == "provider busy or down"
    assert fcc_tools.status_for(400, "") == "error"


def test_models_to_test_dedupes_across_tiers(monkeypatch):
    monkeypatch.setenv("MODEL_HAIKU", "groq/a,gemini/b")
    monkeypatch.setenv("MODEL_SONNET", "gemini/b,groq/c")
    get_settings.cache_clear()
    models = [e["model"] for e in fcc_tools.models_to_test(get_settings())]
    assert models.count("gemini/b") == 1
    assert {"groq/a", "gemini/b", "groq/c"} <= set(models)


def test_results_page_escapes_text():
    page = fcc_tools.render_results(
        [("groq/x", "failed", "<script>alert(1)</script>", 1.234, "-")]
    )
    assert "<script>alert" not in page
    assert "&lt;script&gt;" in page
    assert "1.2s" in page


def test_health_button_shows_results(client, monkeypatch):
    async def fake(app_, settings):
        return [("groq/good", "works", "", 0.5, "yes")]

    monkeypatch.setattr(fcc_tools, "check_models", fake)
    response = client.post("/fcc/health", content=f"token={_token()}", headers=LOCAL)
    assert response.status_code == 200
    assert "groq/good" in response.text
    assert "works" in response.text


def test_health_button_needs_a_token(client, monkeypatch):
    called = []

    async def fake(app_, settings):
        called.append(1)
        return []

    monkeypatch.setattr(fcc_tools, "check_models", fake)
    response = client.post("/fcc/health", content="token=nope", headers=LOCAL)
    assert response.status_code == 303
    assert "bad_token" in response.headers["location"]
    assert not called


def test_buttons_refuse_other_devices():
    remote = TestClient(app, client=("10.0.0.5", 50000), follow_redirects=False)
    for path in ("/fcc/health", "/fcc/restart"):
        assert remote.post(path, content="token=x", headers=LOCAL).status_code == 403


# ---- the restart ------------------------------------------------------------------


def test_restart_schedules_a_restart(client, monkeypatch):
    scheduled = []
    monkeypatch.setattr(fcc_tools, "_schedule", scheduled.append)
    response = client.post("/fcc/restart", content=f"token={_token()}", headers=LOCAL)
    assert response.status_code == 200
    assert "Restarting" in response.text
    assert 'http-equiv="refresh"' in response.text
    assert scheduled == [fcc_tools._restart]


def test_restart_needs_a_token(client, monkeypatch):
    scheduled = []
    monkeypatch.setattr(fcc_tools, "_schedule", scheduled.append)
    response = client.post("/fcc/restart", content="token=nope", headers=LOCAL)
    assert response.status_code == 303
    assert not scheduled


@pytest.mark.asyncio
async def test_schedule_runs_the_callback_later(monkeypatch):
    monkeypatch.setattr(fcc_tools, "RESTART_DELAY_SECONDS", 0)
    done = asyncio.Event()
    fcc_tools._schedule(done.set)
    await asyncio.wait_for(done.wait(), 2)


def test_restart_reloads_env_then_execs(monkeypatch):
    order = []
    monkeypatch.setattr(fcc_tools, "reload_env_files", lambda: order.append("env"))
    monkeypatch.setattr(fcc_tools, "_exec_self", lambda: order.append("exec"))
    fcc_tools._restart()
    assert order == ["env", "exec"]


def test_reload_env_files_sets_removes_and_remembers(tmp_path):
    secrets = tmp_path / "secrets.env"
    models = tmp_path / "models.env"
    secrets.write_text("GROQ_API_KEY='k1,k2'\nOTHER_THING='x'\n")
    models.write_text("MODEL_HAIKU='groq/a'\n")
    environ = {
        "MODEL_SONNET": "groq/old",  # was in models.env at the last start, now gone
        fcc_tools.MANAGED_VARIABLE: "MODEL_SONNET",
        "GEMINI_API_KEY": "from-the-shell",  # never in a file: left alone
    }
    fcc_tools.reload_env_files(environ)
    assert environ["GROQ_API_KEY"] == "k1,k2"
    assert environ["MODEL_HAIKU"] == "groq/a"
    assert "MODEL_SONNET" not in environ
    assert environ["GEMINI_API_KEY"] == "from-the-shell"
    assert "OTHER_THING" not in environ  # not a name the pages manage
    assert environ[fcc_tools.MANAGED_VARIABLE] == "GROQ_API_KEY,MODEL_HAIKU"


def test_reload_env_files_without_files_removes_nothing_unknown(tmp_path):
    environ = {"GROQ_API_KEY": "from-the-shell"}
    fcc_tools.reload_env_files(environ)
    assert environ["GROQ_API_KEY"] == "from-the-shell"


def test_control_page_has_both_buttons(client):
    page = client.get("/fcc", headers=LOCAL).text
    assert 'action="/fcc/health"' in page
    assert 'action="/fcc/restart"' in page


def test_solid_png_is_a_valid_small_red_image():
    import struct
    import zlib

    data = fcc_tools.solid_png(8, (220, 20, 20))
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", data[16:24])
    assert (width, height) == (8, 8)
    start = data.index(b"IDAT") + 4
    length = struct.unpack(">I", data[start - 8 : start - 4])[0]
    raw = zlib.decompress(data[start : start + length])
    assert len(raw) == 8 * (1 + 8 * 3)
    assert raw[1:4] == bytes((220, 20, 20))
