#!/usr/bin/env python3
"""Interactive, categorized browser for the connected free-model catalogues."""

import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

BASE_URL = "http://127.0.0.1:8082"
ROOT = Path.home() / "free-claude-code"
PROVIDERS = {
    "groq": "Groq",
    "gemini": "Gemini",
    "open_router": "OpenRouter",
}

CATEGORY_ORDER = {
    "Coding": 0,
    "Reasoning": 1,
    "General chat": 2,
    "Vision / multimodal": 3,
    "Audio / speech": 4,
    "Embeddings / utility": 5,
}


def category(model):
    name = model.lower()

    if any(x in name for x in ("embedding", "embed-", "guard", "safeguard", "aqa")):
        return "Embeddings / utility"

    if any(
        x in name
        for x in ("whisper", "audio", "speech", "tts", "transcribe", "orpheus", "live")
    ):
        return "Audio / speech"

    if any(x in name for x in ("vision", "-vl", "omni", "image", "multimodal")):
        return "Vision / multimodal"

    if any(x in name for x in ("coder", "coding", "code-", "codestral", "devstral")):
        return "Coding"

    if any(
        x in name
        for x in ("reason", "thinking", "think", "deepseek-r1", "nemotron", " o1", "o3")
    ):
        return "Reasoning"

    return "General chat"


def read_env(key, default=""):
    value = os.environ.get(key)
    if value:
        return value

    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            if line.strip().startswith(key + "="):
                value = line.split("=", 1)[1].strip()
                return value.strip("\"'")
    return default


def fetch_catalog(provider, token):
    url = f"{BASE_URL}/v1/models?catalog={provider}"
    request = urllib.request.Request(
        url,
        headers={"x-api-key": token},
    )

    with urllib.request.urlopen(request, timeout=45) as response:
        return json.loads(response.read())


# Context windows Claude Code can't know for gateway IDs (it assumes 1M).
# Others get the default, so long sessions compact before the model overflows.
DEFAULT_CONTEXT_WINDOW = 128_000
CONTEXT_WINDOWS = {
    "open_router/recursive/flint-v1.1:free": 262_144,
    "groq/openai/gpt-oss-120b": 131_072,
    "groq/openai/gpt-oss-20b": 131_072,
}


def list_models(providers, token):
    """Print every route ID, one per line, without fzf or launching Claude Code."""
    found = False
    for provider in providers:
        try:
            result = fetch_catalog(provider, token)
        except Exception as error:
            print(f"Could not load {provider}: {error}", file=sys.stderr)
            continue
        for item in result.get("data", []):
            found = True
            print("claude-fcc/" + item["display_name"])
    return 0 if found else 1


def main():
    args = sys.argv[1:]
    listing = "--list" in args
    if listing:
        args.remove("--list")

    if not listing and shutil.which("fzf") is None:
        print("Install fzf first: sudo apt install fzf")
        return 1

    claude_bin = shutil.which("claude") or ""
    if not listing and not claude_bin:
        print("Claude Code executable not found.")
        return 1

    requested_provider = None

    if args and args[0] in PROVIDERS:
        requested_provider = args.pop(0)

    token = read_env("PROXY_AUTH_TOKEN", "freecc")

    rows = []

    providers = [requested_provider] if requested_provider else list(PROVIDERS)
    if listing:
        return list_models(providers, token)

    for provider in providers:
        print(f"Loading {PROVIDERS[provider]} catalogue...", file=sys.stderr)

        try:
            result = fetch_catalog(provider, token)
        except Exception as error:
            print(
                f"Could not load {provider}: {error}",
                file=sys.stderr,
            )
            continue

        for item in result.get("data", []):
            full_id = item.get("display_name", "")
            if not full_id:
                continue

            prefix = provider + "/"
            if not full_id.startswith(prefix):
                continue

            model_id = full_id[len(prefix) :]

            # Only show explicitly free OpenRouter models.
            if provider == "open_router" and not model_id.endswith(":free"):
                continue

            group = category(model_id)
            rows.append(
                (
                    group,
                    PROVIDERS[provider],
                    model_id,
                    full_id,
                )
            )

    if not rows:
        print("No models found. Check that the proxy is running.")
        return 1

    rows.sort(
        key=lambda row: (
            CATEGORY_ORDER[row[0]],
            row[1].lower(),
            row[2].lower(),
        )
    )

    print(f"\nLoaded {len(rows)} models.", file=sys.stderr)

    print(
        "Note: audio, embedding and utility models may not support coding chat.",
        file=sys.stderr,
    )
    print(
        "Groq/Gemini catalogue availability does not guarantee free inference quota.",
        file=sys.stderr,
    )

    input_text = "\n".join("\t".join(row) for row in rows) + "\n"

    picker = subprocess.run(
        [
            "fzf",
            "--delimiter=\t",
            "--with-nth=1,2,3",
            "--nth=1,2,3",
            "--header= CATEGORY | PROVIDER | EXACT MODEL ID",
            "--prompt=Select model > ",
            "--height=85%",
            "--layout=reverse",
            "--border",
            "--cycle",
        ],
        input=input_text,
        text=True,
        capture_output=True,
    )

    if picker.returncode != 0 or not picker.stdout.strip():
        print("Model selection cancelled.")
        return 0

    selected = picker.stdout.strip().split("\t")
    full_id = selected[3]

    route = "claude-fcc/" + full_id

    print(
        f"\nLaunching {selected[1]} / {selected[2]}",
        file=sys.stderr,
    )

    env = os.environ.copy()
    env["ANTHROPIC_BASE_URL"] = BASE_URL
    env["ANTHROPIC_AUTH_TOKEN"] = token
    env.pop("ANTHROPIC_API_KEY", None)
    env["CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY"] = "1"
    window = CONTEXT_WINDOWS.get(full_id, DEFAULT_CONTEXT_WINDOW)
    env.setdefault("CLAUDE_CODE_MAX_CONTEXT_TOKENS", str(window))

    os.execvpe(
        claude_bin,
        [claude_bin, "--model", route, *args],
        env,
    )


if __name__ == "__main__":
    raise SystemExit(main())
