"""design_lint.py: raw colours, unapproved fonts, low contrast, and the do-nothing default."""

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = (
    Path(__file__).parents[2] / "fcc-pack" / "fcc-tools" / "scripts" / "design_lint.py"
)
spec = importlib.util.spec_from_file_location("design_lint", SCRIPT)
assert spec is not None
assert spec.loader is not None
lint = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lint)

TOKENS = """
:root {
  --bg: #fbfaf7;
  --text: #1c1b19;
  --muted: #6b6a66;
  --accent: #0b6e4f;
}
"""

CONFIG = {
    "tokens_file": "src/tokens.css",
    "fonts": ["Bricolage Grotesque", "Source Serif 4"],
    "allow_hex": ["#000", "#ffffff"],
    "contrast": [["--text", "--bg"], ["--muted", "--bg"]],
}


def _project(tmp_path, config=CONFIG, tokens=TOKENS):
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "design.json").write_text(json.dumps(config))
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "tokens.css").write_text(tokens)
    return tmp_path


def test_contrast_ratio_known_values():
    assert lint.contrast_ratio("#000000", "#ffffff") == pytest.approx(21.0)
    assert lint.contrast_ratio("#fff", "#fff") == pytest.approx(1.0)
    assert lint.contrast_ratio("#777777", "#ffffff") == pytest.approx(4.48, abs=0.02)


def test_normal_hex_expands_short_form():
    assert lint.normal_hex("#ABC") == "#aabbcc"


def test_raw_hex_is_flagged_and_allowed_hex_is_not():
    text = "a { color: #ff00aa; background: #fff; border-color: #000; }"
    problems = lint.check_text("a.css", text, CONFIG, is_tokens_file=False)
    assert len(problems) == 1
    assert "#ff00aa" in problems[0]
    assert problems[0].startswith("a.css:1:")


def test_tokens_file_may_hold_hex():
    assert lint.check_text("src/tokens.css", TOKENS, CONFIG, is_tokens_file=True) == []


@pytest.mark.parametrize(
    "line",
    [
        '<a href="#add">top</a>',
        '<div id="#fab"></div>',
        "fill: url(#grad);",
        "&#123; entity",
        "a { color: var(--accent); }",
        "/* color: #ff0000; */",
    ],
)
def test_things_that_are_not_colours_pass(line):
    assert lint.check_text("a.html", line, CONFIG, is_tokens_file=False) == []


def test_unapproved_font_is_flagged():
    css = "body { font-family: 'Inter', sans-serif; }"
    problems = lint.check_text("a.css", css, CONFIG, is_tokens_file=False)
    assert len(problems) == 1
    assert "'Inter'" in problems[0]


def test_approved_generic_and_variable_fonts_pass():
    css = (
        "a { font-family: 'Bricolage Grotesque', sans-serif; }\n"
        "b { font-family: system-ui; }\n"
        "c { font-family: var(--font-body); }\n"
        "d { font-family: source serif 4, serif; }\n"
    )
    assert lint.check_text("a.css", css, CONFIG, is_tokens_file=False) == []


def test_js_font_family_is_checked():
    js = "const s = { fontFamily: 'Papyrus, fantasy' };"
    problems = lint.check_text("a.tsx", js, CONFIG, is_tokens_file=False)
    assert len(problems) == 1


def test_no_fonts_configured_skips_font_check():
    config = {"tokens_file": "src/tokens.css"}
    css = "body { font-family: Comic Sans MS; }"
    assert lint.check_text("a.css", css, config, is_tokens_file=False) == []


def test_contrast_failure_and_missing_token():
    tokens = "--bg: #ffffff;\n--text: #cccccc;\n--muted: #6b6a66;"
    problems = lint.check_contrast(tokens, CONFIG)
    assert len(problems) == 1
    assert "--text on --bg" in problems[0]
    assert lint.check_contrast("--bg: #fff;", CONFIG)[0].startswith("contrast:")


def test_main_does_nothing_without_a_config(tmp_path, monkeypatch, capsys):
    (tmp_path / "a.css").write_text("a { color: #ff0000; }")
    monkeypatch.chdir(tmp_path)
    assert lint.main(["design_lint.py", "a.css"]) == 0
    assert capsys.readouterr().err == ""


def test_main_reports_problems_with_exit_2(tmp_path, monkeypatch, capsys):
    _project(tmp_path)
    (tmp_path / "src" / "app.css").write_text("a { color: #ff0000; }\n")
    monkeypatch.chdir(tmp_path)
    assert lint.main(["design_lint.py", "src/app.css"]) == 2
    err = capsys.readouterr().err
    assert "src/app.css:1" in err
    assert "#ff0000" in err


def test_main_clean_project_passes(tmp_path, monkeypatch, capsys):
    _project(tmp_path)
    (tmp_path / "src" / "app.css").write_text("a { color: var(--text); }\n")
    monkeypatch.chdir(tmp_path)
    assert lint.main(["design_lint.py", "src/app.css"]) == 0
    assert capsys.readouterr().err == ""


def test_all_skips_node_modules_and_caps_output(tmp_path, monkeypatch, capsys):
    _project(tmp_path)
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "x.css").write_text("a { color: #ff0000; }")
    (tmp_path / "src" / "many.css").write_text(
        "\n".join(f"a{i} {{ color: #12345{i % 10}; }}" for i in range(30))
    )
    monkeypatch.chdir(tmp_path)
    assert lint.main(["design_lint.py", "--all"]) == 2
    err = capsys.readouterr().err
    assert "node_modules" not in err
    assert "and 10 more" in err


def test_bad_config_is_ignored(tmp_path, monkeypatch):
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "design.json").write_text("{not json")
    monkeypatch.chdir(tmp_path)
    assert lint.main(["design_lint.py", "--all"]) == 0
