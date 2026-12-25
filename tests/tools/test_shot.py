"""shot.py: refuses unsafe targets, finds a browser, and writes one PNG per width."""

import importlib.util
import stat
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / "fcc-pack" / "fcc-tools" / "scripts" / "shot.py"
spec = importlib.util.spec_from_file_location("shot", SCRIPT)
assert spec is not None
assert spec.loader is not None
shot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shot)

FAKE_BROWSER = """#!/bin/sh
# writes the file named by --screenshot=..., records the window size
for arg in "$@"; do
  case "$arg" in
    --screenshot=*) out="${arg#--screenshot=}" ;;
    --window-size=*) size="${arg#--window-size=}" ;;
  esac
done
printf 'png %s' "$size" > "$out"
"""

SILENT_BROWSER = "#!/bin/sh\nexit 0\n"


def _browser(tmp_path, body=FAKE_BROWSER):
    path = tmp_path / "fakebrowser"
    path.write_text(body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return str(path)


@pytest.mark.parametrize(
    "target",
    [
        "-oops",
        "https://user:pw@example.com/",
        "http://127.0.0.1:8082/fcc",
        "http://localhost:8082/fcc/secrets",
        "ftp://example.com/",
        "javascript:alert(1)",
        "http:///nohost",
    ],
)
def test_unsafe_targets_are_refused(target, tmp_path):
    url, problem = shot.check_target(target, cwd=tmp_path)
    assert url is None
    assert problem


def test_normal_urls_pass(tmp_path):
    for target in ("http://localhost:5173", "https://triobot.is-a.dev/x?y=1"):
        assert shot.check_target(target, cwd=tmp_path) == (target, None)


def test_local_file_inside_the_folder_passes(tmp_path):
    (tmp_path / "index.html").write_text("<p>hi</p>")
    url, problem = shot.check_target("index.html", cwd=tmp_path)
    assert problem is None
    assert url == (tmp_path / "index.html").resolve().as_uri()


def test_local_file_outside_the_folder_is_refused(tmp_path):
    inside = tmp_path / "site"
    inside.mkdir()
    (tmp_path / "secret.html").write_text("x")
    url, problem = shot.check_target("../secret.html", cwd=inside)
    assert url is None
    assert "inside the current folder" in problem


def test_missing_local_file_is_refused(tmp_path):
    url, problem = shot.check_target("nope.html", cwd=tmp_path)
    assert url is None
    assert "not a file" in problem


def test_find_browser_prefers_the_environment_variable():
    assert shot.find_browser({"CHROMIUM": "/x/chrome"}) == "/x/chrome"


def test_heights():
    assert shot.height_for(390) == 844
    assert shot.height_for(1280) == 800


def test_main_writes_one_png_per_width(tmp_path, monkeypatch, capsys):
    (tmp_path / "index.html").write_text("<p>hi</p>")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CHROMIUM", _browser(tmp_path))
    code = shot.main(["shot.py", "index.html", "--wait", "1"])
    out = capsys.readouterr().out
    assert code == 0
    assert (tmp_path / ".fcc-shots" / "shot-390.png").read_text() == "png 390,844"
    assert (tmp_path / ".fcc-shots" / "shot-1280.png").read_text() == "png 1280,800"
    assert "390px:" in out
    assert "1280px:" in out


def test_main_reports_a_browser_that_writes_nothing(tmp_path, monkeypatch, capsys):
    (tmp_path / "index.html").write_text("<p>hi</p>")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CHROMIUM", _browser(tmp_path, SILENT_BROWSER))
    code = shot.main(["shot.py", "index.html", "--widths", "390"])
    assert code == 1
    assert "failed: no screenshot was written" in capsys.readouterr().out


@pytest.mark.parametrize("widths", ["abc", "50", "390,1280,1,2,3", "", "5000"])
def test_bad_widths_are_refused(widths, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    code = shot.main(["shot.py", "http://localhost:3000", "--widths", widths])
    assert code == 1
    assert "refused" in capsys.readouterr().out


def test_gateway_page_is_refused_by_main(capsys):
    assert shot.main(["shot.py", "http://127.0.0.1:8082/fcc"]) == 1
    assert "gateway" in capsys.readouterr().out


def test_no_browser_gives_install_hint(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("CHROMIUM", raising=False)
    monkeypatch.setattr(shot.shutil, "which", lambda name: None)
    code = shot.main(["shot.py", "http://localhost:3000"])
    assert code == 1
    assert "apt install chromium" in capsys.readouterr().out


@pytest.mark.parametrize("wait", ["nan", "inf", "-5", "61"])
def test_wait_must_be_a_sane_number(wait, capsys):
    assert shot.main(["shot.py", "http://127.0.0.1:1", "--wait", wait]) == 1
    assert "--wait must be between 0 and 60" in capsys.readouterr().out
