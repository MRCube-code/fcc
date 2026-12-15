"""The phone tools' safety rules, and the CLI run against a fake `adb`."""

import importlib.util
import json
import os
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parents[2] / "fcc-pack" / "fcc-tools" / "scripts"
PHONE = SCRIPTS / "phone.py"


def _load_guard():
    spec = importlib.util.spec_from_file_location(
        "phone_guard", SCRIPTS / "phone_guard.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["phone_guard"] = module
    spec.loader.exec_module(module)
    return module


guard = _load_guard()


@pytest.mark.parametrize(
    "package",
    [
        "com.bKash.customerapp",
        "com.android.settings",
        "org.thoughtcrime.securesms",
        "com.google.android.gm",
        "com.whatsapp",
        "com.google.android.apps.nbu.paisa.user",
    ],
)
def test_protected_apps_are_blocked(package):
    assert guard.is_blocked(package)


@pytest.mark.parametrize(
    "package", ["com.android.calculator2", "org.mozilla.firefox", ""]
)
def test_ordinary_apps_are_allowed(package):
    assert not guard.is_blocked(package)


def test_owner_can_protect_more_apps():
    assert guard.is_blocked("com.example.notes", extra=("example.notes",))


def test_foreground_package_is_read_from_dumpsys():
    window = "  mCurrentFocus=Window{4f3a2 u0 com.android.settings/com.android.settings.Settings}"
    assert guard.parse_foreground(window) == "com.android.settings"
    resumed = "  mResumedActivity: ActivityRecord{1a u0 org.mozilla.firefox/.App t12}"
    assert guard.parse_foreground(resumed) == "org.mozilla.firefox"
    assert guard.parse_foreground("  mCurrentFocus=null") is None
    assert guard.parse_foreground("nothing useful") is None


@pytest.mark.parametrize(
    ("url", "allowed"),
    [
        ("https://github.com/a/b/archive.zip", True),
        ("http://github.com/a/b", False),
        ("https://github.com.evil.example/x", False),
        ("https://evil.example@github.com/x", False),
        ("https://example.org/x", False),
        ("file:///sdcard/x", False),
    ],
)
def test_download_hosts(url, allowed):
    assert guard.host_allowed(url) is allowed


def test_arming_expires(tmp_path):
    arm = tmp_path / "arm"
    assert not guard.is_armed(arm)
    arm.write_text(json.dumps({"until": guard.arm_until(5, now=1000)}))
    assert guard.is_armed(arm, now=1100)
    assert not guard.is_armed(arm, now=1000 + 301)
    arm.write_text("garbage")
    assert not guard.is_armed(arm)


def test_arming_time_is_capped():
    assert guard.arm_until(10_000, now=0) == guard.MAX_ARM_MINUTES * 60


def test_passphrase_record_checks_and_rejects_short_ones():
    record = guard.make_pin_record("correct horse")
    assert guard.check_pin("correct horse", record)
    assert not guard.check_pin("wrong horse", record)
    assert not guard.check_pin("anything", {})
    assert "correct" not in json.dumps(record)
    with pytest.raises(ValueError, match="8"):
        guard.make_pin_record("short")


def test_screen_is_summarised_for_a_text_only_model():
    xml = (
        '<hierarchy><node text="Settings" clickable="false" bounds="[0,0][200,100]"/>'
        '<node text="" content-desc="Search" clickable="true" bounds="[10,200][110,300]"/>'
        '<node text="hunter2" password="true" clickable="true" bounds="[0,400][100,500]"/>'
        '<node text="" clickable="false" bounds="[0,0][1,1]"/></hierarchy>'
    )
    lines = guard.compact_ui(xml)
    assert lines == [
        "1. text Settings at (100,50)",
        "2. tap Search at (60,250)",
        "3. tap [password field] at (50,450)",
    ]
    assert guard.compact_ui("not xml") == ["(screen could not be read)"]


FAKE_ADB = """#!/usr/bin/env python3
import os, sys
with open(os.environ["FAKE_ADB_LOG"], "a") as log:
    log.write(" ".join(sys.argv[1:]) + "\\n")
if sys.argv[1:4] == ["shell", "dumpsys", "window"]:
    print(os.environ["FAKE_FOCUS"])
"""


@pytest.fixture
def phone(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    adb = bin_dir / "adb"
    adb.write_text(FAKE_ADB)
    adb.chmod(adb.stat().st_mode | stat.S_IEXEC)
    home = tmp_path / "fcc-home"
    home.mkdir()
    env = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "FCC_HOME": str(home),
        "FAKE_ADB_LOG": str(tmp_path / "adb.log"),
        "FAKE_FOCUS": "mCurrentFocus=Window{1 u0 org.mozilla.firefox/.App}",
    }

    def run(*args, **overrides):
        return subprocess.run(
            [sys.executable, str(PHONE), *args],
            capture_output=True,
            text=True,
            env={**env, **overrides},
            timeout=30,
            check=False,
        )

    def arm():
        (home / "device-control").write_text(json.dumps({"until": time.time() + 600}))

    return run, arm, tmp_path / "adb.log", home


def _adb_calls(log):
    return log.read_text().splitlines() if log.exists() else []


def test_taps_are_refused_until_the_owner_arms(phone):
    run, _arm, log, _home = phone
    result = run("tap", "10", "20")
    assert result.returncode == 1
    assert "device control is off" in result.stdout
    assert _adb_calls(log) == []


def test_armed_tap_goes_through_and_is_logged_without_text(phone):
    run, arm, log, home = phone
    arm()
    assert run("tap", "10", "20").returncode == 0
    assert "shell input tap 10 20" in _adb_calls(log)
    assert run("text", "secret words").returncode == 0
    entries = (home / "phone-actions.log").read_text()
    assert "tap 10,20" in entries
    assert "secret" not in entries


def test_blocked_app_in_front_stops_every_action(phone):
    run, arm, log, _home = phone
    arm()
    focus = "mCurrentFocus=Window{1 u0 com.bKash.customerapp/.Main}"
    for args in (("tap", "1", "1"), ("text", "hi"), ("key", "enter"), ("screen",)):
        result = run(*args, FAKE_FOCUS=focus)
        assert result.returncode == 1, args
        assert "protected list" in result.stdout
    assert not any("input" in call for call in _adb_calls(log))


def test_unknown_foreground_fails_closed(phone):
    run, arm, log, _home = phone
    arm()
    result = run("tap", "1", "1", FAKE_FOCUS="mCurrentFocus=null")
    assert result.returncode == 1
    assert not any("input" in call for call in _adb_calls(log))


def test_launch_refuses_protected_package(phone):
    run, arm, log, _home = phone
    arm()
    assert run("launch", "com.whatsapp").returncode == 1
    assert run("launch", "org.mozilla.firefox").returncode == 0
    assert any("monkey -p org.mozilla.firefox" in call for call in _adb_calls(log))


def test_text_with_shell_characters_is_refused(phone):
    run, arm, log, _home = phone
    arm()
    assert run("text", "a;rm -rf /").returncode == 1
    assert not any("input text" in call for call in _adb_calls(log))


def test_arming_cannot_be_done_without_a_terminal(phone):
    run, _arm, _log, home = phone
    for args in (("arm", "30"), ("setpin",)):
        result = run(*args)
        assert result.returncode == 1
        assert "person at a terminal" in result.stdout
    assert not (home / "device-control").exists()


def test_unknown_commands_and_raw_shell_do_not_exist(phone):
    run, arm, log, _home = phone
    arm()
    for args in (("shell", "rm", "-rf", "/sdcard"), ("adb", "devices"), ()):
        assert run(*args).returncode == 2
    assert _adb_calls(log) == []


def test_fetch_refuses_other_hosts_before_any_network_use(phone):
    run, _arm, _log, _home = phone
    result = run("fetch", "https://example.org/x.apk", "x.apk")
    assert result.returncode == 1
    assert "refused" in result.stdout
