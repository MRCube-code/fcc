"""fcc update: in-place update from a GitHub zip, with no network in the tests."""

import io
import json
import time
import zipfile

import pytest

import fcc_home
import fcc_update

SHA = "a" * 40


def make_zip(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, text in {"server.py": "s", "fcc_update.py": "u", **files}.items():
            archive.writestr(f"fcc-{SHA}/{name}", text)
    return buffer.getvalue()


@pytest.fixture
def install(tmp_path, monkeypatch):
    """An installed copy plus a fake GitHub serving `remote`."""
    repo = tmp_path / "fcc"
    repo.mkdir()
    for name, text in {"server.py": "s", "fcc_update.py": "u", "a.py": "old"}.items():
        (repo / name).write_text(text)
    (repo / ".env").write_text("KEY=mine")
    remote = {"a.py": "new", "b/c.py": "added", ".env": "theirs"}
    state = {"sha": SHA}

    def fetch(url: str) -> bytes:
        if url.startswith("https://api.github.com/"):
            return json.dumps({"sha": state["sha"]}).encode()
        return make_zip(remote)

    monkeypatch.setattr(fcc_update, "REPO", repo)
    monkeypatch.setattr(fcc_update, "fetch", fetch)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.delenv("FCC_UPDATE_CHECK", raising=False)
    return repo, remote, state


def test_update_writes_new_files_and_keeps_private_ones(install):
    repo, _, _ = install
    assert fcc_update.update() == 0
    assert (repo / "a.py").read_text() == "new"
    assert (repo / "b" / "c.py").read_text() == "added"
    assert (repo / ".env").read_text() == "KEY=mine"
    assert fcc_update.load_state()["installed"] == SHA


def test_undo_puts_everything_back(install):
    repo, _, _ = install
    fcc_update.update()
    assert fcc_update.undo() == 0
    assert (repo / "a.py").read_text() == "old"
    assert not (repo / "b" / "c.py").exists()
    assert fcc_update.undo() == 1


def test_your_edit_stops_the_next_update_until_forced(install, capsys):
    repo, remote, state = install
    fcc_update.update()
    (repo / "a.py").write_text("my change")
    remote["a.py"], state["sha"] = "newer", "b" * 40
    assert fcc_update.update() == 1
    assert (repo / "a.py").read_text() == "my change"
    assert "a.py" in capsys.readouterr().out
    assert fcc_update.update(force=True) == 0
    assert (repo / "a.py").read_text() == "newer"


def test_files_dropped_upstream_are_removed_unless_edited(install):
    repo, remote, state = install
    remote["d.py"] = "d"
    fcc_update.update()
    (repo / "d.py").write_text("edited")
    del remote["b/c.py"], remote["d.py"]
    state["sha"] = "b" * 40
    assert fcc_update.update() == 0
    assert not (repo / "b" / "c.py").exists()
    assert (repo / "d.py").read_text() == "edited"


def test_failed_update_is_rolled_back(install, monkeypatch):
    repo, _, _ = install
    real = fcc_update.replace

    def breaks(path, content, executable):
        if path == repo / "b" / "c.py":
            raise OSError("disk full")
        real(path, content, executable)

    monkeypatch.setattr(fcc_update, "replace", breaks)
    assert fcc_update.main([]) == 1
    assert (repo / "a.py").read_text() == "old"


@pytest.mark.parametrize("name", ["../evil", "x/../../evil", ".git/config"])
def test_unsafe_paths_are_refused(name):
    with pytest.raises(ValueError, match="unsafe"):
        fcc_update.read_archive(make_zip({name: "x"}))


def test_check_reports_then_stays_quiet_for_12_hours(install):
    state = fcc_update.look()
    assert state["available"] == SHA
    assert "/update" in fcc_update.message(state)
    assert not fcc_update.due(state)
    assert fcc_update.due({"checked": time.time() - 12 * 3600 - 1})


def test_identical_install_is_not_reported_as_outdated(install):
    repo, remote, _ = install
    remote.clear()
    (repo / "a.py").unlink()
    assert not fcc_update.look().get("available")


def test_check_can_be_turned_off(monkeypatch):
    monkeypatch.setenv("FCC_UPDATE_CHECK", "0")
    assert not fcc_update.due({})


def test_leftover_auto_models_are_replaced(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("MODEL", "groq/openai/gpt-oss-20b")
    for name in ("MODEL_OPUS", "MODEL_SONNET", "MODEL_HAIKU", "MODEL_FABLE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(fcc_home, "REPO", tmp_path)
    monkeypatch.setenv("FCC_MODELS_FILE", str(tmp_path / "none"))
    (tmp_path / "settings.json").write_text(
        json.dumps({"model": "auto", "env": {"ANTHROPIC_MODEL": "auto"}})
    )
    settings = fcc_home.model_settings()
    assert settings["model"] == "sonnet"
    assert settings["env"]["ANTHROPIC_MODEL"] == "sonnet"
    assert settings["env"]["ANTHROPIC_DEFAULT_OPUS_MODEL"] == "fcc-opus"
    assert settings["env"]["ANTHROPIC_DEFAULT_OPUS_MODEL_NAME"] == "Opus"
    assert settings["env"]["ANTHROPIC_DEFAULT_OPUS_MODEL_DESCRIPTION"] == (
        "fcc: gpt-oss-20b"
    )


def test_git_answers_when_the_api_refuses(monkeypatch):
    def refused(url):
        raise OSError("rate limit")

    class Done:
        stdout = ("c" * 40 + "\trefs/heads/main\n").encode()

    monkeypatch.setattr(fcc_update, "fetch", refused)
    monkeypatch.setattr(fcc_update.subprocess, "run", lambda *a, **k: Done())
    assert fcc_update.latest_sha() == "c" * 40
