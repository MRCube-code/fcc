"""Cross-platform launcher: start the gateway if needed, then Claude Code.

This is `./fcc-start` for systems without bash: on Windows `fcc.cmd` runs it, so it works
in the VS Code terminal whether that is cmd, PowerShell or Git Bash (no WSL needed).
It also runs anywhere else:

    uv run python fcc_launcher.py [--restart] [--gateway] [--mode LEVEL] [--fast] [claude args]

Same behaviour as fcc-start: reuse a healthy gateway, otherwise start one (and stop it
again when Claude exits), load the keys and models saved by the local pages, point
Claude Code at the gateway, never pass it an Anthropic key.
"""

import contextlib
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from dotenv import dotenv_values

import fcc_cli
import fcc_update

REPO = Path(__file__).resolve().parent
HOST = "127.0.0.1"
PORT = 8082
BASE_URL = f"http://{HOST}:{PORT}"
READY = f"Gateway ready: {BASE_URL}  (chat: /fcc/chat, keys: /fcc/secrets)"
NO_KEYS = (
    f"No API keys yet. In a browser open {BASE_URL}/fcc/secrets , paste one free key\n"
    "(Groq, OpenRouter or Gemini), press Save, then press Restart gateway. "
    "Then ask Claude anything."
)
START_TIMEOUT_SECONDS = 30


def config_dir() -> Path:
    return Path.home() / ".config" / "fcc"


def pid_file() -> Path:
    cache = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(cache) / "fcc" / "gateway.pid"


def load_saved_env(env: dict[str, str]) -> None:
    """Add the keys and models saved by /fcc/secrets and /fcc; list their names for restarts."""
    names: list[str] = []
    for variable, default in (
        ("FCC_SECRETS_FILE", "secrets.env"),
        ("FCC_MODELS_FILE", "models.env"),
    ):
        path = Path(os.environ.get(variable) or config_dir() / default).expanduser()
        if not path.is_file():
            continue
        for name, value in dotenv_values(path).items():
            if value is not None:
                env[name] = value
                names.append(name)
    env["FCC_MANAGED_ENV"] = ",".join(names)


def healthy() -> bool:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"{BASE_URL}/health", timeout=3) as response:
            return response.status == 200
    except Exception:  # refused, timed out, bad reply: anything but 200 means not ready
        return False


def listening_pids(netstat_output: str, port: int) -> set[int]:
    """Process ids listening on `port`, from Windows `netstat -ano -p tcp` output."""
    pids = set()
    for line in netstat_output.splitlines():
        parts = line.split()
        if (
            len(parts) >= 5
            and parts[3] == "LISTENING"
            and parts[1].endswith(f":{port}")
            and parts[4].isdigit()
        ):
            pids.add(int(parts[4]))
    return pids


def _kill(pid: int) -> None:
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, check=False
        )
        return
    with contextlib.suppress(OSError):
        os.kill(pid, signal.SIGTERM)


def stop_gateway() -> None:
    """Stop the gateway recorded in the pid file (and, on Windows, whatever holds the port).

    The gateway restarts itself in place when the Restart button is pressed; on Windows
    that gives it a new process id, so the pid file alone is not enough there.
    """
    pids: set[int] = set()
    path = pid_file()
    if path.is_file():
        with contextlib.suppress(ValueError):
            pids.add(int(path.read_text().strip()))
    if os.name == "nt":
        listing = subprocess.run(
            ["netstat", "-ano", "-p", "tcp"],
            capture_output=True,
            text=True,
            check=False,
        )
        pids |= listening_pids(listing.stdout, PORT)
    for pid in pids:
        _kill(pid)
    path.unlink(missing_ok=True)
    if pids:
        time.sleep(1)


def gateway_command() -> list[str]:
    return [
        sys.executable,
        "-m",
        "uvicorn",
        "server:app",
        "--host",
        HOST,
        "--port",
        str(PORT),
    ]


def _log_tail() -> str:
    try:
        lines = (REPO / "server-now.log").read_text(errors="replace").splitlines()
    except OSError:
        return ""
    return "\n".join(lines[-20:])


def start_gateway(env: dict[str, str]) -> subprocess.Popen:
    with open(REPO / "server-now.log", "wb") as log:
        process = subprocess.Popen(
            gateway_command(),
            cwd=REPO,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
        )
    path = pid_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(process.pid))
    deadline = time.monotonic() + START_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        if healthy():
            return process
        if process.poll() is not None:
            _stop(process)
            raise SystemExit(f"Gateway failed to start. Last log lines:\n{_log_tail()}")
        time.sleep(0.1)
    _stop(process)
    raise SystemExit(
        f"Gateway did not answer in {START_TIMEOUT_SECONDS}s. Last log lines:\n{_log_tail()}"
    )


def _stop(process: subprocess.Popen) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
    pid_file().unlink(missing_ok=True)


def claude_environment(env: dict[str, str]) -> dict[str, str]:
    """Point Claude Code at this gateway and never hand it an Anthropic key.

    A token set beforehand (for example `freecc:groq/model` to pin a model) is kept.
    """
    result = dict(env)
    result["ANTHROPIC_BASE_URL"] = BASE_URL
    result.pop("ANTHROPIC_API_KEY", None)
    # /model lists the gateway's real free models instead of the five defaults.
    result["CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY"] = "1"
    if not result.get("ANTHROPIC_AUTH_TOKEN"):
        token = env.get("PROXY_AUTH_TOKEN") or dotenv_values(REPO / ".env").get(
            "PROXY_AUTH_TOKEN"
        )
        result["ANTHROPIC_AUTH_TOKEN"] = token or "freecc"
    return result


def home_flags() -> list[str]:
    """Load the fcc agents, commands, status line and deny rules in any folder."""
    try:
        import fcc_home

        fcc_home.sync_items()
        return fcc_home.claude_flags()
    except Exception as error:
        print(f"fcc: agents/commands not loaded: {error}", file=sys.stderr)
        return []


def has_api_key(env: dict[str, str]) -> bool:
    merged = {**dotenv_values(REPO / ".env"), **env}
    return any(name.endswith("_API_KEY") and value for name, value in merged.items())


LITE_NOTE = "Lite mode: 6 core tools, fewer tokens. For agents and MCP: fcc --full"


def apply_mode(args: list[str], folder: Path) -> list[str]:
    """`--mode LEVEL` sets the permission level; otherwise "dangerous" drops back to normal."""
    script = folder / ".claude" / "mode.py"
    if not script.is_file():
        return args[2:] if args[:1] == ["--mode"] and len(args) >= 2 else args
    if args[:1] == ["--mode"] and len(args) >= 2:
        level = ["dangerous", "yes"] if args[1] == "dangerous" else [args[1]]
        subprocess.run([sys.executable, str(script), *level], cwd=folder, check=False)
        return args[2:]
    subprocess.run(
        [sys.executable, str(script), "reset-danger"], cwd=folder, check=False
    )
    return args


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    restart = gateway_only = False
    while args and args[0] in ("--restart", "--gateway"):
        flag = args.pop(0)
        restart = restart or flag == "--restart"
        gateway_only = gateway_only or flag == "--gateway"

    if args[:1] and args[0] in fcc_cli.LOCAL:
        return fcc_cli.main(args)

    claude = shutil.which("claude")
    if not gateway_only and not claude:
        print(
            "'claude' is not installed or not on PATH. Install Claude Code "
            "(https://code.claude.com/docs/en/setup) and open a new terminal.",
            file=sys.stderr,
        )
        return 1

    start_dir = Path.cwd()
    env = dict(os.environ)
    load_saved_env(env)
    process: subprocess.Popen | None = None
    try:
        if not restart and healthy():
            print(
                f"Gateway already running on {HOST}:{PORT}; using it "
                "(fcc --restart replaces it)."
            )
        else:
            stop_gateway()
            process = start_gateway(env)

        if gateway_only:
            print(READY)
            while process is not None:
                process.wait()
                time.sleep(2)
                if not healthy():  # not just restarted in place by the Restart button
                    break
            return 0

        claude_env = claude_environment(env)
        print(READY)
        if not has_api_key(claude_env):
            print(NO_KEYS)
        args = apply_mode(args, start_dir)
        full = env.get("FCC_FULL") == "1"
        while args[:1] and args[0] in ("--fast", "--full"):
            if args.pop(0) == "--full":
                full = True
                continue
            claude_env.update(
                CLAUDE_CODE_DISABLE_THINKING="1",
                MAX_THINKING_TOKENS="0",
                CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
            )
        assert claude is not None
        fcc_update.notify()
        claude_args = fcc_cli.rewrite(args)
        lite = fcc_cli.lite_flags(claude_args, full)
        if lite:
            print(LITE_NOTE)
        return subprocess.run(
            [claude, *lite, *home_flags(), *claude_args],
            cwd=start_dir,
            env=claude_env,
            check=False,
        ).returncode
    except KeyboardInterrupt:
        return 130
    finally:
        if process is not None:
            _stop(process)


if __name__ == "__main__":
    sys.exit(main())
