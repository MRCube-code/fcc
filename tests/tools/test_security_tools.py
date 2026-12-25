"""ctf_triage.py, palette.py, secaudit.py, headers.py (all standard library, Python 3.9 safe)."""

import base64
import codecs
import json
import struct
import subprocess
import sys
import threading
import zlib
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parents[2] / "fcc-pack" / "fcc-tools" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import ctf_triage  # noqa: E402
import headers  # noqa: E402
import palette  # noqa: E402
import secaudit  # noqa: E402


def png(extra=b""):
    def chunk(kind, body):
        crc = zlib.crc32(kind + body) & 0xFFFFFFFF
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00\xff\x00\x00")
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", idat)
        + chunk(b"IEND", b"")
        + extra
    )


# ---------- ctf_triage ----------
def test_triage_finds_data_hidden_after_png_end(tmp_path):
    f = tmp_path / "a.png"
    f.write_bytes(png(b"flag{hidden_after_end}"))
    report = ctf_triage.triage(f)
    assert report["type"] == "PNG image"
    assert report["trailing_data"]["bytes"] == len(b"flag{hidden_after_end}")
    assert any(h["flag"] == "flag{hidden_after_end}" for h in report["flags"])


def test_triage_finds_zip_embedded_in_an_image(tmp_path):
    f = tmp_path / "b.png"
    f.write_bytes(png(b"PK\x03\x04" + b"\x00" * 30))
    types = {e["type"] for e in ctf_triage.triage(f)["embedded"]}
    assert any(t.startswith("ZIP") for t in types)


@pytest.mark.parametrize(
    "encode,layer",
    [
        (lambda s: base64.b64encode(s.encode()).decode(), "base64"),
        (lambda s: s.encode().hex(), "hex"),
        (lambda s: codecs.encode(s, "rot13"), "rot13"),
        (lambda s: s[::-1], "reversed"),
    ],
)
def test_triage_decodes_flag_layers(tmp_path, encode, layer):
    f = tmp_path / "c.txt"
    f.write_text("hello there\n" + encode("CTF{layered_flag_123}") + "\n")
    layers = {(h["layer"], h["flag"]) for h in ctf_triage.triage(f)["flags"]}
    assert (layer, "CTF{layered_flag_123}") in layers


def test_triage_custom_regex_and_bad_regex(tmp_path, capsys):
    f = tmp_path / "d.txt"
    f.write_text("secret=HTB-12345-abc\n")
    assert ctf_triage.main([str(f), "--flag-regex", r"HTB-\d+-\w+", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["flags"][0]["flag"] == "HTB-12345-abc"
    assert ctf_triage.main([str(f), "--flag-regex", "("]) == 2


def test_triage_missing_file_and_usage(tmp_path, capsys):
    assert ctf_triage.main([str(tmp_path / "nope")]) == 1
    assert ctf_triage.main([]) == 2


def test_triage_flags_high_entropy_binary(tmp_path):
    f = tmp_path / "e.bin"
    f.write_bytes(bytes(range(256)) * 64)
    assert ctf_triage.triage(f)["entropy"] == 8.0
    assert ctf_triage.triage(f)["looks_encrypted_or_compressed"]


def test_triage_never_executes_the_file(tmp_path):
    marker = tmp_path / "ran"
    f = tmp_path / "x.sh"
    f.write_text(f"#!/bin/sh\ntouch {marker}\n")
    f.chmod(0o755)
    ctf_triage.triage(f)
    assert not marker.exists()


# ---------- palette ----------
def test_contrast_known_values():
    assert palette.contrast((0, 0, 0), (1, 1, 1)) == pytest.approx(21.0)
    assert palette.contrast(
        palette.parse_hex("#777"), palette.parse_hex("#fff")
    ) == pytest.approx(4.48, abs=0.01)


@pytest.mark.parametrize("mode", ["light", "dark"])
@pytest.mark.parametrize(
    "seed",
    ["#2f6fed", "#e8590c", "#12b886", "#ffd43b", "#7048e8", "#000000", "#ffffff"],
)
def test_palette_meets_contrast_targets(seed, mode):
    r = palette.build(palette.parse_hex(seed), mode)
    assert r["contrast"]["text/bg"] >= 7
    assert r["contrast"]["muted/bg"] >= 4.5
    assert r["contrast"]["accent/bg"] >= 3 or seed in ("#000000", "#ffffff")
    assert r["contrast"]["on-accent/accent"] >= 4.5


def test_palette_cli_errors(capsys):
    assert palette.main(["--seed", "nothex"]) == 2
    assert palette.main(["--mode", "blue", "--seed", "#fff"]) == 2
    assert palette.main([]) == 2
    assert palette.main(["--check", "#000", "#fff"]) == 0
    assert palette.main(["--check", "#777", "#888"]) == 1


def test_type_scale_and_css(capsys):
    assert palette.type_scale(16, 1.25)["base"] == 16
    assert palette.type_scale(16, 1.25)["lg"] == 20
    assert palette.main(["--hue", "28", "--scale", "1.2"]) == 0
    out = capsys.readouterr().out
    assert "--accent:" in out and "--text-lg:" in out


def test_palette_warns_on_neon_dark():
    assert palette.build(palette.parse_hex("#39ff14"), "dark")["notes"]


# ---------- secaudit ----------
def test_secaudit_finds_secret_without_printing_it(tmp_path, capsys):
    key = "gsk_" + "A1b2C3d4" * 5
    (tmp_path / "app.py").write_text(
        f'KEY = "{key}"\nsubprocess.run(cmd, shell=True)\n'
    )
    assert secaudit.main([str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "possible secret: Groq key" in out and "shell=True" in out
    assert key not in out and "A1b2C3d4" not in out


def test_secaudit_skips_examples_and_respects_audit_ok(tmp_path):
    (tmp_path / ".env.example").write_text("GROQ_API_KEY=gsk_" + "x" * 40 + "\n")
    (tmp_path / "a.py").write_text("eval(x)  # audit-ok reviewed\n")
    assert secaudit.audit(tmp_path) == []


def test_secaudit_secret_file_permissions_and_git_tracking(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    env = tmp_path / ".env"
    env.write_text("A=1\n")
    env.chmod(0o644)
    subprocess.run(["git", "add", "-f", ".env"], cwd=tmp_path, check=True)
    found = {f["what"] for f in secaudit.audit(tmp_path)}
    assert "secret file is tracked by git" in found
    assert "secret file readable by other users" in found


def test_secaudit_min_filter_and_bad_args(tmp_path, capsys):
    (tmp_path / "a.py").write_text("h = hashlib.md5(x)\n")
    assert secaudit.main([str(tmp_path), "--min", "high"]) == 0
    assert "0 finding" in capsys.readouterr().out
    assert secaudit.main([str(tmp_path), "--min", "bogus"]) == 2
    assert secaudit.main([str(tmp_path / "missing")]) == 2


def test_secaudit_flags_xss_sql_and_tls(tmp_path):
    (tmp_path / "x.js").write_text("el.innerHTML = user;\n")
    (tmp_path / "y.py").write_text(
        'cur.execute(f"select * from t where a={a}")\nrequests.get(u, verify=False)\n'
    )
    found = {f["what"].split(" ")[0] for f in secaudit.audit(tmp_path)}
    assert {"innerHTML", "SQL", "TLS"} <= found


# ---------- headers ----------
@pytest.fixture
def site():
    state = {"headers": {}}

    class H(BaseHTTPRequestHandler):
        def version_string(self):
            return state["headers"].pop("Server", "site")

        def do_GET(self):
            self.send_response(200)
            for key, value in state["headers"].items():
                for v in value if isinstance(value, list) else [value]:
                    self.send_header(key, v)
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield state, f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()


def test_headers_reports_missing_and_cookie_flags(site, capsys):
    state, url = site
    state["headers"] = {"Set-Cookie": "sid=1; Path=/", "Server": "nginx/1.18.0"}
    assert headers.main([url, "--json"]) == 0
    issues = {i["what"] for i in json.loads(capsys.readouterr().out)["issues"]}
    assert "no Content-Security-Policy" in issues
    assert "cookie sid lacks HttpOnly" in issues
    assert any(i.startswith("server software/version disclosed") for i in issues)


def test_headers_good_site_and_cors_high(site, capsys):
    state, url = site
    state["headers"] = {
        "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Permissions-Policy": "camera=()",
    }
    assert headers.main([url]) == 0
    assert "no header problems found" in capsys.readouterr().out
    state["headers"]["Access-Control-Allow-Origin"] = "*"
    state["headers"]["Access-Control-Allow-Credentials"] = "true"
    assert headers.main([url]) == 1


def test_headers_rejects_non_http_and_unreachable(capsys):
    assert headers.main(["file:///etc/passwd"]) == 2
    assert headers.main(["ftp://x"]) == 2
    assert headers.main(["http://127.0.0.1:9/"]) == 1
    assert headers.main([]) == 2


def test_scripts_parse_on_python_39():
    import ast

    for name in ("ctf_triage.py", "palette.py", "secaudit.py", "headers.py"):
        ast.parse((SCRIPTS / name).read_text(), feature_version=(3, 9))


@pytest.mark.parametrize(
    "args",
    [
        ["--scale", "0"],
        ["--scale", "-1"],
        ["--scale", "1"],
        ["--scale", "9"],
        ["--scale", "1.2", "--base", "0"],
        ["--scale", "1.2", "--base", "-4"],
        ["--hue", "nan"],
        ["--hue", "inf"],
        ["--hue", "720"],
    ],
)
def test_palette_rejects_out_of_range_numbers(args, capsys):
    assert palette.main(args) == 2
    assert "out of range" in capsys.readouterr().err


def test_triage_directory_is_an_error_with_no_blank_output(tmp_path, capsys):
    assert ctf_triage.main([str(tmp_path)]) == 1
    assert capsys.readouterr().out == ""
