import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[2]


def _load(name: str, relative: str):
    spec = importlib.util.spec_from_file_location(name, REPO / relative)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


keys = _load("fcc_keys", "providers/common/keys.py")


def _settings(**values: str) -> SimpleNamespace:
    empty = dict.fromkeys(("gemini_api_key", "groq_api_key", "open_router_api_key"), "")
    return SimpleNamespace(**{**empty, **values})


def test_keyless_providers_are_skipped_and_requested_recounted():
    chain = ["gemini/a", "open_router/b", "groq/c", "open_router/d"]
    assert keys.drop_keyless(chain, 3, _settings(groq_api_key="k")) == (["groq/c"], 1)


def test_nothing_is_dropped_when_no_requested_model_has_a_key():
    chain = ["gemini/a", "groq/c"]
    assert keys.drop_keyless(chain, 1, _settings(groq_api_key="k")) == (chain, 1)


def test_local_providers_need_no_key():
    assert keys.has_credentials("ollama", _settings())
    assert keys.has_credentials("lmstudio", _settings())


def test_export_lines_in_hand_edited_files_are_understood(tmp_path):
    # api/local_page.py imports FastAPI, so only its plain file helpers are run here
    source = (REPO / "api/local_page.py").read_text(encoding="utf-8")
    start, end = source.index("def _name_of"), source.index("def keep_previous")
    space: dict = {"Path": Path, "os": os}
    exec(source[start:end], space)
    path = tmp_path / "secrets.env"
    path.write_text("export GROQ_API_KEY='abc'\nOTHER=1\n", encoding="utf-8")
    assert space["read_env_file"](path)["GROQ_API_KEY"] == "abc"
    space["remove_env_value"](path, "GROQ_API_KEY")
    assert path.read_text(encoding="utf-8") == "OTHER=1\n"
