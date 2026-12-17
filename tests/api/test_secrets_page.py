import stat

import pytest
from fastapi.testclient import TestClient

from api import local_page, secrets_page
from api.app import app
from config.settings import get_settings

LOCAL = {"host": "127.0.0.1:8082"}
KEY = "gsk_abcdefgh12345678"
KEY2 = "gsk_zyxwvuts87654321"


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("FCC_SECRETS_FILE", str(tmp_path / "secrets.env"))
    monkeypatch.setenv("PROXY_AUTH_TOKEN", "")
    monkeypatch.setenv("GROQ_API_KEY", "")
    get_settings.cache_clear()
    local_page.TOKENS.clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def client():
    return TestClient(app, client=("127.0.0.1", 50000), follow_redirects=False)


def _token(client) -> str:
    page = client.get("/fcc/secrets", headers=LOCAL).text
    return page.split('name="token" value="')[1].split('"')[0]


def _post(client, **fields):
    fields.setdefault("token", _token(client))
    return client.post("/fcc/secrets", data=fields, headers=LOCAL)


def _file(tmp_path) -> dict[str, str]:
    return secrets_page.read_secrets(tmp_path / "secrets.env")


def test_page_lists_variables_and_never_shows_values(client):
    response = client.get("/fcc/secrets", headers=LOCAL)
    assert response.status_code == 200
    assert "GROQ_API_KEY" in response.text
    assert "GITHUB_PERSONAL_ACCESS_TOKEN" in response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-frame-options"] == "DENY"
    # "no-referrer" makes browsers send "Origin: null" on the form post, and the app
    # refuses every Origin that is not local.
    assert response.headers["referrer-policy"] == "same-origin"


def test_paid_providers_cannot_be_added():
    names = {s.name for s in secrets_page.SECRETS}
    assert not names & {
        "CEREBRAS_API_KEY",
        "MISTRAL_API_KEY",
        "DEEPSEEK_API_KEY",
        "TOGETHER_API_KEY",
    }


def test_save_writes_a_private_file_and_hides_the_value(client, tmp_path):
    response = _post(client, name="GROQ_API_KEY", value=KEY, action="replace")
    assert response.status_code == 303
    assert "done=replaced" in response.headers["location"]
    assert KEY not in response.headers["location"]
    assert _file(tmp_path) == {"GROQ_API_KEY": KEY}
    mode = stat.S_IMODE((tmp_path / "secrets.env").stat().st_mode)
    assert mode == 0o600
    page = client.get("/fcc/secrets", headers=LOCAL).text
    assert KEY not in page
    assert "set (1 key)" in page


def test_add_another_key_keeps_the_old_one_for_rotation(client, tmp_path):
    _post(client, name="GROQ_API_KEY", value=KEY, action="replace")
    _post(client, name="GROQ_API_KEY", value=KEY2, action="add")
    assert _file(tmp_path)["GROQ_API_KEY"] == f"{KEY},{KEY2}"
    _post(client, name="GROQ_API_KEY", value=KEY, action="add")  # no duplicate
    assert _file(tmp_path)["GROQ_API_KEY"] == f"{KEY},{KEY2}"


def test_add_keeps_a_key_that_only_exists_in_the_environment(
    client, tmp_path, monkeypatch
):
    # The secrets file overrides .env, so adding must carry the existing key over.
    monkeypatch.setenv("GROQ_API_KEY", KEY)
    get_settings.cache_clear()
    _post(client, name="GROQ_API_KEY", value=KEY2, action="add")
    assert _file(tmp_path)["GROQ_API_KEY"] == f"{KEY},{KEY2}"


def test_other_lines_in_the_file_are_kept(client, tmp_path):
    (tmp_path / "secrets.env").write_text("# mine\nOTHER=value1234\n")
    _post(client, name="GROQ_API_KEY", value=KEY, action="replace")
    text = (tmp_path / "secrets.env").read_text()
    assert "# mine" in text
    assert "OTHER=value1234" in text


def test_remove_deletes_only_that_variable(client, tmp_path):
    _post(client, name="GROQ_API_KEY", value=KEY, action="replace")
    _post(client, name="GEMINI_API_KEY", value=KEY2, action="replace")
    _post(client, name="GROQ_API_KEY", value="", action="remove")
    assert _file(tmp_path) == {"GEMINI_API_KEY": KEY2}


@pytest.mark.parametrize(
    "value",
    [
        "short",
        "abc def ghi jkl1",
        "key'; rm -rf ~; '1234",
        "a$(id)b12345678",
        "x" * 600,
    ],
)
def test_values_that_could_break_the_shell_file_are_refused(client, tmp_path, value):
    response = _post(client, name="GITHUB_PERSONAL_ACCESS_TOKEN", value=value)
    assert "err=bad_value" in response.headers["location"]
    assert not (tmp_path / "secrets.env").exists()


def test_unknown_variable_is_refused(client, tmp_path):
    response = _post(client, name="PATH", value=KEY)
    assert "err=unknown" in response.headers["location"]
    assert not (tmp_path / "secrets.env").exists()


def test_form_token_is_single_use(client, tmp_path):
    token = _token(client)
    first = _post(client, token=token, name="GROQ_API_KEY", value=KEY)
    again = _post(client, token=token, name="GROQ_API_KEY", value=KEY2)
    assert "done=" in first.headers["location"]
    assert "err=bad_token" in again.headers["location"]
    assert _file(tmp_path)["GROQ_API_KEY"] == KEY


def test_post_without_a_page_token_is_refused(client, tmp_path):
    response = client.post(
        "/fcc/secrets", data={"name": "GROQ_API_KEY", "value": KEY}, headers=LOCAL
    )
    assert "err=bad_token" in response.headers["location"]
    assert not (tmp_path / "secrets.env").exists()


def test_other_hosts_and_remote_clients_are_refused(tmp_path):
    local = TestClient(app, client=("127.0.0.1", 1), follow_redirects=False)
    assert (
        local.get("/fcc/secrets", headers={"host": "evil.example"}).status_code == 403
    )
    remote = TestClient(app, client=("203.0.113.5", 1), follow_redirects=False)
    assert remote.get("/fcc/secrets", headers=LOCAL).status_code == 403


def test_foreign_origin_is_refused_by_the_app(client):
    response = client.post(
        "/fcc/secrets",
        data={"name": "GROQ_API_KEY", "value": KEY},
        headers={**LOCAL, "origin": "https://evil.example"},
    )
    assert response.status_code == 403


def test_page_has_a_restart_button_with_its_own_form_token(client):
    page = client.get("/fcc/secrets", headers=LOCAL).text
    assert 'action="/fcc/restart"' in page
    assert "Restart gateway" in page
    restart_form = page.split('action="/fcc/restart"')[1]
    assert 'name="token" value="' in restart_form


def test_save_message_points_at_the_restart_button(client):
    _post(client, name="GROQ_API_KEY", value=KEY, action="replace")
    page = client.get("/fcc/secrets?done=replaced", headers=LOCAL).text
    assert "Press Restart gateway below" in page
    assert "close Claude" not in page
