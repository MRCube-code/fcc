import stat

import pytest
from fastapi.testclient import TestClient

from api import fcc_page, local_page
from api.app import app
from config.settings import get_settings

LOCAL = {"host": "127.0.0.1:8082"}


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("FCC_MODELS_FILE", str(tmp_path / "models.env"))
    monkeypatch.setenv("PROXY_AUTH_TOKEN", "")
    monkeypatch.setenv("FREE_MODELS_ONLY", "true")
    monkeypatch.setenv("MODEL", "groq/openai/gpt-oss-20b")
    monkeypatch.setenv("MODEL_SONNET", "groq/openai/gpt-oss-120b,cerebras/x")
    monkeypatch.setenv("MODEL_HAIKU", "")
    monkeypatch.setenv("GROQ_API_KEY", "key-one-12345,key-two-67890")
    monkeypatch.delenv("SPREAD_LOAD", raising=False)
    monkeypatch.delenv("RATE_LIMIT_MAX_WAIT", raising=False)
    get_settings.cache_clear()
    local_page.TOKENS.clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def client():
    return TestClient(app, client=("127.0.0.1", 50000), follow_redirects=False)


def _token(client) -> str:
    page = client.get("/fcc", headers=LOCAL).text
    return page.split('name="token" value="')[1].split('"')[0]


def _post(client, **fields):
    fields.setdefault("token", _token(client))
    fields.setdefault("action", "save")
    return client.post("/fcc", data=fields, headers=LOCAL)


def _saved(tmp_path) -> dict[str, str]:
    return local_page.read_env_file(tmp_path / "models.env")


def test_page_shows_tiers_free_status_and_key_counts_but_no_keys(client):
    response = client.get("/fcc", headers=LOCAL)
    assert response.status_code == 200
    text = response.text
    assert "groq/openai/gpt-oss-120b" in text
    assert "refused (not free)" in text
    assert "2 keys" in text
    assert "key-one" not in text
    assert "/fcc/secrets" in text
    assert response.headers["referrer-policy"] == "same-origin"


def test_saving_a_tier_writes_a_private_override_file(client, tmp_path):
    response = _post(
        client, MODEL_HAIKU="groq/openai/gpt-oss-20b, gemini/models/gemini-3.5-flash"
    )
    assert response.status_code == 303
    assert "done=saved" in response.headers["location"]
    assert _saved(tmp_path) == {
        "MODEL_HAIKU": "groq/openai/gpt-oss-20b,gemini/models/gemini-3.5-flash"
    }
    assert stat.S_IMODE((tmp_path / "models.env").stat().st_mode) == 0o600
    page = client.get("/fcc", headers=LOCAL).text
    assert "waiting for a restart: MODEL_HAIKU" in page


def test_unchanged_fields_are_not_written(client, tmp_path):
    response = _post(client, MODEL="groq/openai/gpt-oss-20b")
    assert "done=nothing" in response.headers["location"]
    assert not (tmp_path / "models.env").exists()


@pytest.mark.parametrize(
    "value",
    [
        "cerebras/llama3.1-8b",  # paid, refused while free-only
        "open_router/some/model",  # not :free
        "nope/model",  # unknown provider
        "groq/model; rm -rf ~",
        "groq/a'b",
        "groqmodel",
        ",,,",
        ",".join(f"groq/m{i}" for i in range(9)),
    ],
)
def test_bad_model_lists_are_refused_and_nothing_is_written(client, tmp_path, value):
    response = _post(client, MODEL_HAIKU=value)
    assert "err=bad_model" in response.headers["location"]
    assert not (tmp_path / "models.env").exists()


def test_settings_fields_are_validated(client, tmp_path):
    assert (
        "err=bad_number" in _post(client, RATE_LIMIT_MAX_WAIT="999").headers["location"]
    )
    assert (
        "err=bad_number" in _post(client, RATE_LIMIT_MAX_WAIT="-1").headers["location"]
    )
    assert "err=bad_value" in _post(client, SPREAD_LOAD="maybe").headers["location"]
    assert not (tmp_path / "models.env").exists()
    _post(client, SPREAD_LOAD="true", RATE_LIMIT_MAX_WAIT="30")
    assert _saved(tmp_path) == {"SPREAD_LOAD": "true", "RATE_LIMIT_MAX_WAIT": "30"}


def test_clearing_a_box_removes_only_that_override(client, tmp_path):
    _post(client, MODEL_HAIKU="groq/openai/gpt-oss-20b", SPREAD_LOAD="true")
    _post(client, MODEL_HAIKU="")
    assert _saved(tmp_path) == {"SPREAD_LOAD": "true"}


def test_undo_restores_the_previous_save_and_can_be_redone(client, tmp_path):
    _post(client, MODEL_HAIKU="groq/openai/gpt-oss-20b")
    _post(client, SPREAD_LOAD="true")
    assert set(_saved(tmp_path)) == {"MODEL_HAIKU", "SPREAD_LOAD"}
    response = _post(client, action="undo")
    assert "done=undone" in response.headers["location"]
    assert set(_saved(tmp_path)) == {"MODEL_HAIKU"}
    _post(client, action="undo")
    assert set(_saved(tmp_path)) == {"MODEL_HAIKU", "SPREAD_LOAD"}


def test_undo_with_nothing_saved(client):
    assert "err=no_undo" in _post(client, action="undo").headers["location"]


def test_other_lines_in_the_file_are_kept(client, tmp_path):
    (tmp_path / "models.env").write_text("# mine\nOTHER='x'\n")
    _post(client, SPREAD_LOAD="true")
    text = (tmp_path / "models.env").read_text()
    assert "# mine" in text
    assert "OTHER='x'" in text


def test_form_token_is_single_use_and_required(client, tmp_path):
    token = _token(client)
    assert (
        "done=saved"
        in _post(client, token=token, SPREAD_LOAD="true").headers["location"]
    )
    again = _post(client, token=token, SPREAD_LOAD="false")
    assert "err=bad_token" in again.headers["location"]
    no_token = client.post("/fcc", data={"SPREAD_LOAD": "false"}, headers=LOCAL)
    assert "err=bad_token" in no_token.headers["location"]
    assert _saved(tmp_path) == {"SPREAD_LOAD": "true"}


def test_other_hosts_and_remote_clients_are_refused():
    local = TestClient(app, client=("127.0.0.1", 1), follow_redirects=False)
    assert local.get("/fcc", headers={"host": "evil.example"}).status_code == 403
    remote = TestClient(app, client=("203.0.113.5", 1), follow_redirects=False)
    assert remote.get("/fcc", headers=LOCAL).status_code == 403


def test_names_outside_the_list_cannot_be_written(client, tmp_path):
    _post(client, GROQ_API_KEY="gsk_abcdefgh12345678", PATH="/x")
    assert not (tmp_path / "models.env").exists()


def test_every_field_is_a_known_setting():
    assert {f.name for f in fcc_page.FIELDS} == {
        "MODEL",
        "MODEL_HAIKU",
        "MODEL_SONNET",
        "MODEL_OPUS",
        "MODEL_FABLE",
        "SPREAD_LOAD",
        "RATE_LIMIT_MAX_WAIT",
    }
