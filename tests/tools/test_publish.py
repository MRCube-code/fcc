"""publish.py: create a repo and push, against a fake API and a local git remote."""

import importlib.util
import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import ClassVar

import pytest

SCRIPT = Path(__file__).parents[2] / "fcc-pack" / "fcc-tools" / "scripts" / "publish.py"
spec = importlib.util.spec_from_file_location("publish", SCRIPT)
assert spec is not None
assert spec.loader is not None
publish = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publish)

TOKEN = "github_pat_" + "A" * 30


class _Api(BaseHTTPRequestHandler):
    calls: ClassVar[list[tuple[str, str, str, dict]]] = []
    repo_exists = False

    def log_message(self, *args):
        pass

    def _reply(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        size = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(size) or b"{}")

    def do_GET(self):
        self.calls.append(("GET", self.path, self.headers["Authorization"], {}))
        if self.headers["Authorization"] != "Bearer " + TOKEN:
            return self._reply(401, {"message": "Bad credentials"})
        if self.path == "/user":
            return self._reply(200, {"login": "me"})
        return self._reply(200, {"private": True})

    def do_POST(self):
        body = self._body()
        self.calls.append(("POST", self.path, self.headers["Authorization"], body))
        if self.repo_exists:
            return self._reply(422, {"message": "name already exists"})
        return self._reply(201, {"private": body["private"]})


@pytest.fixture
def world(tmp_path, monkeypatch):
    _Api.calls = []
    _Api.repo_exists = False
    server = HTTPServer(("127.0.0.1", 0), _Api)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    remote = tmp_path / "remote"
    (remote / "me").mkdir(parents=True)
    subprocess.run(
        ["git", "init", "-q", "--bare", str(remote / "me" / "demo.git")], check=True
    )
    monkeypatch.setattr(publish, "API", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setattr(publish, "GIT_HOST", "file://" + str(remote))
    monkeypatch.setenv("GITHUB_PERSONAL_ACCESS_TOKEN", TOKEN)
    project = tmp_path / "project"
    project.mkdir()
    (project / "index.html").write_text("<h1>hi</h1>")
    yield project, remote
    server.shutdown()


def _run(project, *extra):
    return publish.main(["publish.py", "demo", "--dir", str(project), *extra])


def test_creates_a_private_repo_and_pushes(world, capsys):
    project, remote = world
    assert _run(project) == 0
    out = capsys.readouterr().out
    assert "created: https://github.com/me/demo (private)" in out
    assert "1 files" in out
    assert TOKEN not in out
    post = next(c for c in _Api.calls if c[0] == "POST")
    assert post[3]["private"] is True
    assert post[2] == "Bearer " + TOKEN
    pushed = subprocess.run(
        [
            "git",
            "--git-dir",
            str(remote / "me" / "demo.git"),
            "log",
            "--oneline",
            "main",
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "Initial commit" in pushed


def test_public_only_when_asked(world, capsys):
    project, _ = world
    assert _run(project, "--public") == 0
    assert "(public)" in capsys.readouterr().out
    post = next(c for c in _Api.calls if c[0] == "POST")
    assert post[3]["private"] is False


def test_token_never_ends_up_in_the_remote_url(world):
    project, _ = world
    assert _run(project) == 0
    config = (project / ".git" / "config").read_text()
    assert TOKEN not in config
    assert "https://github.com/me/demo.git" in config or "file://" in config


def test_existing_repo_is_reused(world, capsys):
    project, _ = world
    _Api.repo_exists = True
    assert _run(project) == 0
    assert "already existed" in capsys.readouterr().out


def test_secret_files_and_key_text_stop_everything(world, capsys):
    project, _ = world
    (project / ".env").write_text("A=1")
    (project / "notes.txt").write_text("key " + TOKEN)
    assert _run(project) == 1
    out = capsys.readouterr().out
    assert ".env: looks like a secret file" in out
    assert "notes.txt: contains key-like text" in out
    assert not [c for c in _Api.calls if c[0] == "POST"]
    assert TOKEN not in out


def test_gitignored_secret_files_are_fine(world):
    project, _ = world
    (project / ".gitignore").write_text(".env\n")
    (project / ".env").write_text("A=1")
    assert _run(project) == 0


def test_bad_token_and_missing_token(world, monkeypatch, capsys, tmp_path):
    project, _ = world
    monkeypatch.setenv("GITHUB_PERSONAL_ACCESS_TOKEN", "wrong-token")
    assert _run(project) == 1
    assert "rejected the token" in capsys.readouterr().out
    monkeypatch.delenv("GITHUB_PERSONAL_ACCESS_TOKEN")
    monkeypatch.setenv("FCC_SECRETS_FILE", str(tmp_path / "none.env"))
    assert _run(project) == 1
    assert "/fcc/secrets" in capsys.readouterr().out


def test_token_is_read_from_the_secrets_file(monkeypatch, tmp_path):
    monkeypatch.delenv("GITHUB_PERSONAL_ACCESS_TOKEN", raising=False)
    secrets = tmp_path / "secrets.env"
    secrets.write_text(f"GROQ_API_KEY='x'\nGITHUB_PERSONAL_ACCESS_TOKEN='{TOKEN},b'\n")
    monkeypatch.setenv("FCC_SECRETS_FILE", str(secrets))
    assert publish.read_token() == TOKEN


@pytest.mark.parametrize("name", ["", "a b", "x/y", "..", "a;rm", "é"])
def test_bad_repository_names(world, name, capsys):
    project, _ = world
    assert publish.main(["publish.py", name, "--dir", str(project)]) == 1
    assert "refused" in capsys.readouterr().out


def _seed_remote(remote):
    """Put an unrelated commit on the remote's main, like a repo made with a README."""
    seed = remote.parent / "seed"
    subprocess.run(["git", "init", "-q", "-b", "main", str(seed)], check=True)
    (seed / "README.md").write_text("old\n")
    subprocess.run(["git", "-C", str(seed), "add", "-A"], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(seed),
            "-c",
            "user.name=a",
            "-c",
            "user.email=a@b",
            "commit",
            "-qm",
            "old",
        ],
        check=True,
    )
    bare = str(remote / "me" / "demo.git")
    subprocess.run(["git", "-C", str(seed), "push", "-q", bare, "main"], check=True)


def test_unrelated_history_is_refused_without_force(world, capsys):
    project, remote = world
    _seed_remote(remote)
    _Api.repo_exists = True
    assert _run(project, "--public") == 1
    assert "git push failed" in capsys.readouterr().out


def test_force_replaces_the_remote_main(world, capsys):
    project, remote = world
    _seed_remote(remote)
    _Api.repo_exists = True
    assert _run(project, "--public", "--force") == 0
    assert "already existed" in capsys.readouterr().out
    shown = subprocess.run(
        [
            "git",
            "--git-dir",
            str(remote / "me" / "demo.git"),
            "ls-tree",
            "--name-only",
            "main",
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    assert shown == ["index.html"]


@pytest.mark.parametrize(
    "name", [".env", ".env.local", "sub/.env.production", "x/secrets.env"]
)
def test_real_secret_files_are_caught(name):
    assert publish.BAD_NAMES.search(name)


@pytest.mark.parametrize("name", [".env.example", "api/.env.sample", ".env.template"])
def test_env_templates_may_be_published(name):
    assert not publish.BAD_NAMES.search(name)


@pytest.mark.parametrize(
    "key",
    [
        "sk-or-v1-" + "a1b2c3d4" * 8,
        "nvapi-" + "a1B2" * 17,
        "hf_" + "aBcD" * 9,
        "AKIA" + "IOSFODNN7EXAMPLE",
        "xoxb" + "-1234567890-abcdefghij",
        "csk-" + "a1b2c3" * 8,
        "xai-" + "a1b2c3d4" * 6,
    ],
)
def test_scan_catches_the_free_providers_key_formats(tmp_path, key):
    (tmp_path / "notes.txt").write_text(f"token: {key}\n")
    assert publish.find_secrets(tmp_path, ["notes.txt"]) == [
        ("notes.txt", "contains key-like text")
    ]


@pytest.mark.parametrize(
    "name", ["models.env", ".npmrc", "credentials.json", ".pypirc", "a/id_ecdsa"]
)
def test_scan_blocks_more_secret_file_names(tmp_path, name):
    assert publish.find_secrets(tmp_path, [name]) == [
        (name, "looks like a secret file")
    ]


def test_scan_leaves_normal_text_alone(tmp_path):
    (tmp_path / "a.md").write_text(
        "Set GROQ_API_KEY=your_key_here and ask-for-help\nsk-learn\n"
    )
    assert publish.find_secrets(tmp_path, ["a.md"]) == []
