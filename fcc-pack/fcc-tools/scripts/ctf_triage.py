#!/usr/bin/env python3
"""Static first look at a CTF challenge file. Never executes or opens it with a viewer.

    python3 ctf_triage.py FILE [FILE ...] [--json] [--flag-regex REGEX]

Reports type (magic bytes), hashes, entropy, data hidden after the end of an image/zip, other file
signatures inside, readable strings, and flag-shaped text, also inside base64, hex, rot13 and
reversed layers. Use it on challenge files from competitions or labs you are allowed to work on.
Works on Python 3.9 or newer, standard library only.
"""

import base64
import binascii
import codecs
import hashlib
import json
import math
import re
import sys
from pathlib import Path

MAX_BYTES = 16 * 1024 * 1024
FLAG = r"[A-Za-z0-9_]{2,16}\{[ -~]{4,100}?\}"
MAGICS = [
    (b"\x89PNG\r\n\x1a\n", "PNG image"),
    (b"\xff\xd8\xff", "JPEG image"),
    (b"GIF87a", "GIF image"),
    (b"GIF89a", "GIF image"),
    (b"PK\x03\x04", "ZIP archive (also docx/xlsx/jar/apk)"),
    (b"%PDF-", "PDF document"),
    (b"\x7fELF", "ELF executable"),
    (b"MZ", "Windows PE executable"),
    (b"\x1f\x8b\x08", "gzip data"),
    (b"BZh", "bzip2 data"),
    (b"\xfd7zXZ\x00", "xz data"),
    (b"7z\xbc\xaf\x27\x1c", "7-zip archive"),
    (b"Rar!\x1a\x07", "RAR archive"),
    (b"SQLite format 3\x00", "SQLite database"),
    (b"\xd4\xc3\xb2\xa1", "pcap capture"),
    (b"\xa1\xb2\xc3\xd4", "pcap capture"),
    (b"\x0a\x0d\x0d\x0a", "pcapng capture"),
    (b"\xca\xfe\xba\xbe", "Mach-O universal / Java class"),
    (b"\xcf\xfa\xed\xfe", "Mach-O executable"),
    (b"RIFF", "RIFF container (wav/avi/webp)"),
    (b"ID3", "MP3 audio"),
    (b"OggS", "Ogg container"),
    (b"fLaC", "FLAC audio"),
]
EMBEDDED = [(m, n) for m, n in MAGICS if len(m) >= 4 and m not in (b"RIFF", b"ID3")]


def entropy(data):
    if not data:
        return 0.0
    counts = [0] * 256
    for byte in data:
        counts[byte] += 1
    total = len(data)
    return -sum(c / total * math.log2(c / total) for c in counts if c)


def identify(data):
    for magic, name in MAGICS:
        if data.startswith(magic):
            return name
    if data[257:262] == b"ustar":
        return "tar archive"
    head = data[:512]
    if head and all(32 <= b < 127 or b in (9, 10, 13) for b in head):
        return "plain text"
    return "unknown binary"


def trailing_data(data, kind):
    """Bytes after the logical end of the file, a classic place to hide things."""
    end = None
    if kind == "PNG image":
        index = data.rfind(b"IEND")
        end = index + 8 if index >= 0 else None
    elif kind == "JPEG image":
        index = data.rfind(b"\xff\xd9")
        end = index + 2 if index >= 0 else None
    elif kind == "GIF image":
        index = data.rfind(b"\x3b")
        end = index + 1 if index >= 0 else None
    elif kind.startswith("ZIP"):
        index = data.rfind(b"PK\x05\x06")
        end = index + 22 if index >= 0 else None
    if end is not None and end < len(data):
        return {"offset": end, "bytes": len(data) - end, "preview": data[end : end + 48].hex()}
    return None


def embedded_signatures(data):
    found = []
    for magic, name in EMBEDDED:
        start = 1
        while len(found) < 40:
            index = data.find(magic, start)
            if index < 0:
                break
            found.append({"offset": index, "type": name})
            start = index + 1
    return sorted(found, key=lambda item: item["offset"])[:20]


def strings_in(data, minimum=6):
    return [m.group().decode("ascii") for m in re.finditer(rb"[ -~]{%d,}" % minimum, data)]


def decode_layers(text):
    """Cheap decodings of a string: (label, decoded text) for each that gives readable text."""
    out = []
    candidate = text.strip()
    if len(candidate) >= 8 and re.fullmatch(r"[A-Za-z0-9+/=_-]+", candidate):
        padded = candidate + "=" * (-len(candidate) % 4)
        for label, decoder in (("base64", base64.b64decode), ("base64url", base64.urlsafe_b64decode)):
            try:
                raw = decoder(padded)
            except (binascii.Error, ValueError):
                continue
            if raw and all(32 <= b < 127 or b in (9, 10, 13) for b in raw):
                out.append((label, raw.decode("ascii")))
                break
    if len(candidate) >= 8 and len(candidate) % 2 == 0 and re.fullmatch(r"[0-9a-fA-F]+", candidate):
        raw = bytes.fromhex(candidate)
        if all(32 <= b < 127 or b in (9, 10, 13) for b in raw):
            out.append(("hex", raw.decode("ascii")))
    out.append(("rot13", codecs.decode(text, "rot13")))
    out.append(("reversed", text[::-1]))
    return out


def find_flags(strings, pattern):
    regex = re.compile(pattern)
    hits = []
    for text in strings:
        for match in regex.finditer(text):
            hits.append({"layer": "plain", "flag": match.group()})
        for label, decoded in decode_layers(text):
            for match in regex.finditer(decoded):
                hits.append({"layer": label, "flag": match.group()})
    unique = {(h["layer"], h["flag"]): h for h in hits}
    return list(unique.values())


def triage(path, flag_regex=FLAG):
    path = Path(path)
    size = path.stat().st_size
    data = path.read_bytes()[:MAX_BYTES]
    kind = identify(data)
    strings = strings_in(data)
    return {
        "file": str(path),
        "size": size,
        "truncated": size > MAX_BYTES,
        "type": kind,
        "md5": hashlib.md5(data, usedforsecurity=False).hexdigest(),
        "sha256": hashlib.sha256(data).hexdigest(),
        "entropy": round(entropy(data), 2),
        "looks_encrypted_or_compressed": entropy(data) > 7.5 and kind == "unknown binary",
        "trailing_data": trailing_data(data, kind),
        "embedded": embedded_signatures(data),
        "string_count": len(strings),
        "interesting_strings": [
            s
            for s in strings
            if re.search(r"(?i)pass|secret|key|token|flag|admin|http|\.php|/bin/", s)
        ][:25],
        "flags": find_flags(strings, flag_regex),
    }


def render(report):
    lines = [
        "{file}  ({size} bytes)  {type}".format(**report),
        "  sha256 {sha256}".format(**report),
        "  entropy {entropy} / 8".format(**report),
    ]
    if report["truncated"]:
        lines.append("  (only the first 16 MiB were read)")
    if report["looks_encrypted_or_compressed"]:
        lines.append("  high entropy: encrypted or compressed data")
    if report["trailing_data"]:
        t = report["trailing_data"]
        lines.append(
            "  DATA AFTER END OF FILE: {} bytes at offset {} (starts {})".format(
                t["bytes"], t["offset"], t["preview"]
            )
        )
    for item in report["embedded"]:
        lines.append("  embedded {} at offset {}".format(item["type"], item["offset"]))
    for text in report["interesting_strings"]:
        lines.append("  string: " + text[:100])
    for hit in report["flags"]:
        lines.append("  FLAG-SHAPED ({}): {}".format(hit["layer"], hit["flag"]))
    if not report["flags"]:
        lines.append("  no flag-shaped text found ({} strings)".format(report["string_count"]))
    return "\n".join(lines)


def main(argv):
    args = list(argv)
    as_json = "--json" in args
    args = [a for a in args if a != "--json"]
    pattern = FLAG
    if "--flag-regex" in args:
        index = args.index("--flag-regex")
        try:
            pattern = args[index + 1]
            re.compile(pattern)
        except (IndexError, re.error) as error:
            print("bad --flag-regex: {}".format(error), file=sys.stderr)
            return 2
        del args[index : index + 2]
    if not args:
        print("usage: ctf_triage.py FILE [FILE ...] [--json] [--flag-regex REGEX]", file=sys.stderr)
        return 2
    reports, status = [], 0
    for name in args:
        try:
            reports.append(triage(name, pattern))
        except OSError as error:
            print("{}: {}".format(name, error), file=sys.stderr)
            status = 1
    if as_json:
        print(json.dumps(reports, indent=2))
    elif reports:
        print("\n\n".join(render(r) for r in reports))
    return status


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
