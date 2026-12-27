import importlib.util
import subprocess
from email.message import Message
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "fcc-pack/fcc-tools/scripts"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"h23_{name}", SCRIPTS / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


def test_checkpoint_keeps_tracked_files_that_are_also_ignored(tmp_path, monkeypatch):
    checkpoint = _load("checkpoint")
    _git(tmp_path, "init", "-q")
    (tmp_path / ".gitignore").write_text("*.cfg\n")
    (tmp_path / "app.cfg").write_text("good\n")
    _git(tmp_path, "add", "-f", ".gitignore", "app.cfg")
    _git(tmp_path, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "i")
    monkeypatch.chdir(tmp_path)
    name = checkpoint.save(str(tmp_path), "one")
    (tmp_path / "app.cfg").write_text("broken\n")
    checkpoint.restore(str(tmp_path), name)
    assert (tmp_path / "app.cfg").read_text() == "good\n"


def test_checkpoint_reports_new_files_with_spaces_whole(tmp_path, monkeypatch):
    checkpoint = _load("checkpoint")
    _git(tmp_path, "init", "-q")
    (tmp_path / "a.txt").write_text("a")
    monkeypatch.chdir(tmp_path)
    name = checkpoint.save(str(tmp_path), "one")
    (tmp_path / "my notes é.txt").write_text("b")
    assert checkpoint.restore(str(tmp_path), name)[2] == ["my notes é.txt"]


def test_verify_does_not_block_when_pytest_collects_nothing(tmp_path, monkeypatch):
    verify = _load("verify")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pytest.ini").write_text("[pytest]\n")
    (tmp_path / "app.py").write_text("x = 1\n")
    verify.turn_on([])
    assert verify.stop() == 0


def test_verify_hooks_work_after_claude_changes_folder(tmp_path, monkeypatch):
    verify = _load("verify")
    monkeypatch.chdir(tmp_path)
    verify.turn_on(["false"])
    (tmp_path / "sub").mkdir()
    (tmp_path / "app.py").write_text("x = 1\n")
    monkeypatch.chdir(tmp_path / "sub")
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    monkeypatch.setattr(verify, "hook_input", dict)
    assert verify.main(["verify.py", "stop"]) == 2


def test_contrast_is_checked_in_every_theme():
    lint = _load("design_lint")
    tokens = (
        ":root { --text: #cccccc; --bg: #ffffff; }\n"
        "@media (prefers-color-scheme: dark) { :root { --text: #eeeeee; --bg: #111111; } }\n"
    )
    problems = lint.check_contrast(tokens, {"contrast": [["--text", "--bg"]]})
    assert len(problems) == 1 and "1.61" in problems[0]


def test_cookie_flags_are_read_from_attributes_not_the_name():
    headers = _load("headers")
    message = Message()
    message["Set-Cookie"] = "secure_httponly_samesite=1; Path=/"
    found = {
        i["what"].split(" lacks ")[-1]
        for i in headers.check("https://x.test", 200, message)
        if "cookie" in i["what"]
    }
    assert found == {"Secure", "HttpOnly", "SameSite"}


def test_secaudit_knows_nvidia_and_hugging_face_keys(tmp_path):
    secaudit = _load("secaudit")
    (tmp_path / "a.py").write_text(
        f"A = '{'nvapi-' + 'a1' * 20}'\nB = '{'hf_' + 'b2' * 18}'\n"
    )
    found = [f for f in secaudit.audit(tmp_path) if "possible secret" in f["what"]]
    assert {f["line"] for f in found} == {1, 2}


def test_publish_reads_an_exported_token(tmp_path):
    publish = _load("publish")
    path = tmp_path / "secrets.env"
    path.write_text("export GITHUB_PERSONAL_ACCESS_TOKEN='tok'\n")
    assert publish.read_token({"FCC_SECRETS_FILE": str(path)}) == "tok"
