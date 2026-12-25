"""search.py, read.py and their shared safety checks (no network is used)."""

import importlib.util
import socket
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

SCRIPTS = Path(__file__).parents[2] / "fcc-pack" / "fcc-tools" / "scripts"
sys.path.insert(0, str(SCRIPTS))


def _load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


webtools = _load("webtools")
read = _load("read")
search = _load("search")


def _resolves_to(address):
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    return [(family, socket.SOCK_STREAM, 6, "", (address, 0))]


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com/x",
        "http://user:pass@example.com/",
        "http://localhost:8082/health",
        "http://printer.local/",
        "http:///nohost",
    ],
)
def test_check_url_refuses_unsafe_urls(url):
    assert webtools.check_url(url) is not None


@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.5", "192.168.1.9", "::1"])
def test_check_url_refuses_hosts_that_resolve_to_private_addresses(address):
    with patch.object(
        webtools.socket, "getaddrinfo", return_value=_resolves_to(address)
    ):
        assert webtools.check_url("https://sneaky.example/") is not None


def test_check_url_allows_a_public_address():
    with patch.object(
        webtools.socket, "getaddrinfo", return_value=_resolves_to("93.184.216.34")
    ):
        assert webtools.check_url("https://example.com/page") is None


def test_clip_marks_cut_text():
    assert webtools.clip("abc", 10) == "abc"
    cut = webtools.clip("a" * 50, 10)
    assert cut.startswith("a" * 10) and "40 more characters" in cut


def test_read_refuses_a_private_url_without_fetching(capsys):
    with patch.object(read, "fetch") as fetch:
        code = read.main(["read.py", "http://localhost/admin"])
    assert code == 1
    assert "refused" in capsys.readouterr().out
    fetch.assert_not_called()


def test_read_prints_the_page_behind_the_untrusted_banner(capsys):
    with (
        patch.object(
            webtools.socket, "getaddrinfo", return_value=_resolves_to("93.184.216.34")
        ),
        patch.object(read, "fetch", return_value="Hello page"),
    ):
        code = read.main(["read.py", "https://example.com"])
    out = capsys.readouterr().out
    assert code == 0
    assert out.startswith(webtools.BANNER)
    assert "Hello page" in out


def test_read_respects_the_character_limit(capsys):
    with (
        patch.object(
            webtools.socket, "getaddrinfo", return_value=_resolves_to("93.184.216.34")
        ),
        patch.object(read, "fetch", return_value="x" * 500),
    ):
        read.main(["read.py", "https://example.com", "100"])
    assert "400 more characters" in capsys.readouterr().out


def test_read_without_arguments_prints_usage(capsys):
    assert read.main(["read.py"]) == 2
    assert "Usage" in capsys.readouterr().out


def test_search_formats_numbered_results():
    text = search.format_results(
        [
            {"title": "One", "href": "https://a.example", "body": "first"},
            {"title": "Two", "url": "https://b.example", "body": ""},
        ]
    )
    assert text.startswith("1. One\n   https://a.example\n   first")
    assert "2. Two\n   https://b.example" in text


def test_search_reports_a_missing_package(capsys):
    with patch.dict(sys.modules, {"ddgs": None}):
        assert search.main(["search.py", "python"]) == 1
    assert "pip install" in capsys.readouterr().out


def test_search_without_arguments_prints_usage(capsys):
    assert search.main(["search.py"]) == 2
    assert "Usage" in capsys.readouterr().out


@pytest.mark.parametrize(
    "url",
    [
        "http://93.184.216.34/a b",
        "http://93.184.216.34/a\nb",
        "http://93.184.216.34/\x00",
    ],
)
def test_urls_with_spaces_or_control_characters_are_refused_not_a_crash(url):
    assert "control characters" in webtools.check_url(url)
