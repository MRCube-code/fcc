"""verify.py: opt-in self-testing hooks that never trap a session."""

import importlib.util
import json
import os
import sys
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / "fcc-pack" / "fcc-tools" / "scripts" / "verify.py"
spec = importlib.util.spec_from_file_location("verify", SCRIPT)
assert spec is not None
assert spec.loader is not None
verify = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify)

FAIL = [sys.executable, "-c", "import sys; print('boom: 1 failed'); sys.exit(1)"]
PASS = [sys.executable, "-c", "print('ok')"]


@pytest.fixture(autouse=True)
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "app.py").write_text("x = 1\n")
    return tmp_path


def _on(command=None):
    Path(".claude").mkdir(exist_ok=True)
    Path(".claude/fcc-verify").write_text(
        json.dumps({"command": command} if command else {})
    )


def _marker_command(path):
    code = f"open({str(path)!r}, 'a').write('x')"
    return [sys.executable, "-c", code]


def test_everything_is_a_no_op_until_turned_on(capsys):
    assert verify.stop() == 0
    assert verify.post({"tool_input": {"file_path": "app.py"}}) == 0
    assert capsys.readouterr().err == ""


def test_on_status_off_cycle(capsys):
    assert verify.main(["verify.py", "status"]) == 0
    assert "OFF" in capsys.readouterr().out
    assert verify.main(["verify.py", "on", sys.executable, "-c", "print(1)"]) == 0
    assert "ON" in capsys.readouterr().out
    assert Path(".claude/fcc-verify").is_file()
    assert verify.main(["verify.py", "off"]) == 0
    assert not Path(".claude/fcc-verify").exists()


def test_custom_command_may_be_a_string_or_a_list():
    _on("python3 -m pytest -x")
    assert verify.detect_command() == ["python3", "-m", "pytest", "-x"]
    _on(["a", "b"])
    assert verify.detect_command() == ["a", "b"]


def test_detects_pytest_and_npm_projects(monkeypatch):
    _on()
    monkeypatch.setattr(verify.shutil, "which", lambda name: None)
    assert verify.detect_command() is None
    Path("pyproject.toml").write_text("[tool.pytest.ini_options]\n")
    assert verify.detect_command() == [sys.executable, "-m", "pytest", "-x", "-q"]
    monkeypatch.setattr(verify.shutil, "which", lambda name: "/bin/uv")
    assert verify.detect_command()[:3] == ["uv", "run", "pytest"]
    Path("pyproject.toml").unlink()
    Path("package.json").write_text(json.dumps({"scripts": {"test": "vitest run"}}))
    assert verify.detect_command() == ["npm", "test", "--silent"]
    placeholder = 'echo "Error: no test specified" && exit 1'
    Path("package.json").write_text(json.dumps({"scripts": {"test": placeholder}}))
    assert verify.detect_command() is None


def test_stop_without_a_test_command_allows_stopping():
    _on()
    assert verify.stop() == 0


def test_failing_tests_block_twice_then_let_go(capsys):
    _on(FAIL)
    assert verify.stop() == 2
    err = capsys.readouterr().err
    assert "attempt 1 of 2" in err
    assert "boom: 1 failed" in err
    assert verify.stop() == 2
    assert "attempt 2 of 2" in capsys.readouterr().err
    assert verify.stop() == 0
    assert not Path(".claude/.fcc-verify-blocks").exists()


def test_passing_tests_clear_the_counter_and_set_the_stamp():
    _on(PASS)
    Path(".claude/.fcc-verify-blocks").write_text("1")
    assert verify.stop() == 0
    assert not Path(".claude/.fcc-verify-blocks").exists()
    assert Path(".claude/.fcc-verify-stamp").is_file()


def test_tests_only_run_when_a_source_file_changed(project):
    marker = project / "ran.txt"
    _on(_marker_command(marker))
    assert verify.stop() == 0
    assert marker.read_text() == "x"
    assert verify.stop() == 0  # nothing changed since the passing run
    assert marker.read_text() == "x"
    later = time.time() + 5
    os.utime(project / "app.py", (later, later))
    assert verify.stop() == 0
    assert marker.read_text() == "xx"


def test_a_failing_run_keeps_running_next_time(project, capsys):
    _on(FAIL)
    assert verify.stop() == 2
    assert not Path(".claude/.fcc-verify-stamp").exists()


def test_stale_counter_is_ignored():
    _on(FAIL)
    counter = Path(".claude/.fcc-verify-blocks")
    counter.write_text("2")
    old = time.time() - 3600
    os.utime(counter, (old, old))
    assert verify.stop() == 2


def test_timeout_never_traps_the_session(monkeypatch, capsys):
    _on([sys.executable, "-c", "import time; time.sleep(5)"])
    monkeypatch.setattr(verify, "TEST_TIMEOUT", 0.2)
    assert verify.stop() == 0
    assert capsys.readouterr().err == ""


def test_missing_command_never_traps_the_session():
    _on(["definitely-not-a-real-program-xyz"])
    assert verify.stop() == 0


def test_post_flags_a_python_syntax_error(capsys):
    _on()
    Path("bad.py").write_text("def broken(:\n")
    assert verify.post({"tool_input": {"file_path": "bad.py"}}) == 2
    assert "Check failed for bad.py" in capsys.readouterr().err


def test_post_passes_clean_python_and_unknown_files():
    _on()
    assert verify.post({"tool_input": {"file_path": "app.py"}}) == 0
    Path("notes.txt").write_text("hi")
    assert verify.post({"tool_input": {"file_path": "notes.txt"}}) == 0
    assert verify.post({"tool_input": {"file_path": "missing.py"}}) == 0
    assert verify.post({"tool_input": {}}) == 0
    assert verify.post({}) == 0


def test_post_runs_the_design_check_for_styles(capsys):
    _on()
    Path(".claude/design.json").write_text(json.dumps({"tokens_file": "t.css"}))
    Path("t.css").write_text(":root { --bg: #ffffff; }")
    Path("a.css").write_text("a { color: #ff00aa; }\n")
    assert verify.post({"tool_input": {"file_path": "a.css"}}) == 2
    assert "#ff00aa" in capsys.readouterr().err
    Path("b.css").write_text("a { color: var(--bg); }\n")
    assert verify.post({"tool_input": {"file_path": "b.css"}}) == 0


def test_bad_flag_file_still_counts_as_on():
    Path(".claude").mkdir()
    Path(".claude/fcc-verify").write_text("{broken")
    assert verify.settings() == {}


def test_usage_for_unknown_action(capsys):
    assert verify.main(["verify.py", "nope"]) == 1
    assert "usage" in capsys.readouterr().out


@pytest.mark.parametrize(
    "make",
    [
        lambda: Path("test_a.py").write_text("def test_a(): pass\n"),
        lambda: (Path("tests").mkdir(), Path("tests/a_test.py").write_text("")),
        lambda: Path("pytest.ini").write_text("[pytest]\n"),
        lambda: Path("conftest.py").write_text(""),
        lambda: Path("tox.ini").write_text("[pytest]\n"),
    ],
)
def test_plain_pytest_projects_without_pyproject_are_detected(make, monkeypatch):
    _on()
    monkeypatch.setattr(verify.shutil, "which", lambda name: "/bin/uv")
    make()
    # no pyproject.toml: never `uv run`, always the current python
    assert verify.detect_command() == [sys.executable, "-m", "pytest", "-x", "-q"]


def test_no_command_when_pytest_is_not_installed(monkeypatch):
    _on()
    Path("test_a.py").write_text("")
    monkeypatch.setattr(verify.importlib.util, "find_spec", lambda name: None)
    assert verify.detect_command() is None


def test_unrelated_python_files_are_not_a_test_suite():
    _on()
    Path("helper.py").write_text("")
    Path("README.md").write_text("pytest is great\n")
    assert verify.detect_command() is None
