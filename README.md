<div align="center">

# Free Claude Code

### Use Claude Code CLI & VSCode for free. No Anthropic API key required.

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg?style=for-the-badge)](https://opensource.org/licenses/MIT)
[![Python 3.14](https://img.shields.io/badge/python-3.14-3776ab.svg?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/downloads/)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json&style=for-the-badge)](https://github.com/astral-sh/uv)
[![Tested with Pytest](https://img.shields.io/badge/testing-Pytest-00c0ff.svg?style=for-the-badge)](https://github.com/MRCube-code/fcc/actions/workflows/tests.yml)
[![Type checking: Ty](https://img.shields.io/badge/type%20checking-ty-ffcc00.svg?style=for-the-badge)](https://pypi.org/project/ty/)
[![Code style: Ruff](https://img.shields.io/badge/code%20formatting-ruff-f5a623.svg?style=for-the-badge)](https://github.com/astral-sh/ruff)
[![Logging: Loguru](https://img.shields.io/badge/logging-loguru-4ecdc4.svg?style=for-the-badge)](https://github.com/Delgan/loguru)

A lightweight proxy that routes Claude Code's Anthropic API calls to **NVIDIA NIM** (40 req/min free), **OpenRouter** (hundreds of models), or **LM Studio** (fully local).

[Features](#features) · [Quick Start](#quick-start) · [How It Works](#how-it-works) · [Discord Bot](#discord-bot) · [Configuration](#configuration)

---

</div>

<div align="center">
  <img src="pic.png" alt="Free Claude Code in action" width="700">
  <p><em>Claude Code running via NVIDIA NIM, completely free</em></p>
</div>

## Features

| Feature                    | Description                                                                                                          |
| -------------------------- | -------------------------------------------------------------------------------------------------------------------- |
| **Zero Cost**              | 40 req/min free on NVIDIA NIM. Free models on OpenRouter. Fully local with LM Studio                                 |
| **Drop-in Replacement**    | Set 2 env vars. No modifications to Claude Code CLI or VSCode extension needed                                       |
| **10 Providers**           | NVIDIA NIM, OpenRouter, LM Studio, Ollama, Groq, Gemini, Cerebras, Mistral, DeepSeek, Together + any OpenAI-compatible API |
| **Per-Model Mapping**      | Route Opus / Sonnet / Haiku requests to different models and providers. Mix providers freely per model               |
| **Model Picker**           | Your configured models appear in Claude Code’s `/model` picker; switch backend models mid-session without restarting |
| **Thinking Token Support** | Parses `<think>` tags and `reasoning_content` into native Claude thinking blocks                                     |
| **Robust Tool Calls**      | Native and text-written tool calls become real tool use, even when providers stream ids and names in pieces          |
| **Image Input**            | Pasted screenshots reach vision models; text-only models automatically get the request without images                |
| **Request Optimization**   | 5 categories of trivial API calls intercepted locally, saving quota and latency                                      |
| **Discord Bot**            | Remote autonomous coding with tree-based threading, session persistence, and live progress (Telegram also supported) |
| **Fallback Chains**        | `MODEL_SONNET="a,b,c"`: if a model fails before answering, the next one takes over, seamlessly                       |
| **Smart Rate Limiting**    | Rolling-window throttle, 429 backoff and a concurrency cap, separately per provider                                  |
| **Stream Keepalive**       | SSE pings while a slow model thinks, so Claude Code never drops a quiet stream                                       |
| **Secure by Default**      | Listens on localhost only; optional `PROXY_AUTH_TOKEN`; bots ignore everyone not on the allowlist                    |
| **Parallel Subagents**     | Preserves background Task requests; project agents can work in isolated Git worktrees and be reviewed before integration |
| **Web Home and Chat**      | Open `http://127.0.0.1:8082`: status, keys, models, usage, and a streaming chat with any free model              |
| **Extensible**             | Clean `BaseProvider` and `MessagingPlatform` ABCs. Add new providers or platforms easily                             |

## Quick Start

Pick your system and type the commands in order, top to bottom. Every guide is complete: nothing is assumed except the first line. After the first start, add one free API key in the browser (step "Add a key" at the end of each guide).

<details open>
<summary><strong>Android (Termux)</strong></summary>

Free Claude Code runs inside Debian inside Termux. Plain Termux is not enough.

1. Install **Termux from F-Droid** (<https://f-droid.org/packages/com.termux/>), not from the Play Store.
2. In Termux:
   ```bash
   pkg update -y && pkg upgrade -y
   pkg install -y proot-distro
   proot-distro install debian
   proot-distro login debian
   ```
   Your prompt changes to `root@localhost`. You are now in Debian. Everything below runs there.
3. Install everything and download the project (asks before installing):
   ```bash
   apt update && apt install -y curl ca-certificates
   curl -fsSL https://raw.githubusercontent.com/MRCube-code/fcc/main/get.sh | bash
   ```
4. Open a new session, or run `exec $SHELL`, then:
   ```bash
   fcc
   ```
5. **Add a key:** open <http://127.0.0.1:8082/fcc/secrets> in your phone's browser, paste one free key (Groq, OpenRouter or Gemini), press Save, then **Restart gateway**.

Next time: open Termux, run `proot-distro login debian`, then `fcc`. To update: `cd ~/fcc && git pull`.

**VS Code (code-server or a remote window) connected to this Debian:** open the folder `~/fcc`, open the terminal (<kbd>Ctrl</kbd>+<kbd>`</kbd>) and type `fcc`. The commands are the same as in the Linux guide.

</details>

<details open>
<summary><strong>Windows (VS Code terminal, PowerShell or cmd)</strong></summary>

No WSL and no bash needed. In PowerShell the Linux commands (`curl ... | bash`, `./install.sh`) do **not** work; use these:

1. Open VS Code, then the terminal (<kbd>Ctrl</kbd>+<kbd>`</kbd>). Install the three programs (skip any you have):
   ```powershell
   winget install --id Git.Git -e
   winget install --id=astral-sh.uv -e
   winget install Anthropic.ClaudeCode
   ```
2. **Close VS Code and open it again** so the terminal sees them. Then, in any folder:
   ```powershell
   git clone https://github.com/MRCube-code/fcc.git
   cd fcc
   .\install.cmd
   ```
   (In cmd use `install.cmd`. No git? Press **Code, Download ZIP** on GitHub, unzip, open the folder in a terminal.)
3. **Close VS Code and open it again** (this loads the new `fcc` command), open your project folder and type in the terminal:
   ```powershell
   fcc
   ```
   The first start takes a few minutes while uv downloads Python and packages.
4. **Add a key:** open <http://127.0.0.1:8082/fcc/secrets> in your browser, paste one free key, press Save, then **Restart gateway**.

If `fcc` is still "not recognized", run it by path once: `& "$HOME\fcc\fcc.cmd"` (or whatever folder you cloned into), or `uv run python fcc_launcher.py` inside the `fcc` folder. Opening the `fcc` folder itself in VS Code also starts the gateway for you (allow automatic tasks once).

The plugin's hooks call `python3`, which Windows usually lacks, so its automatic lint/test hooks stay quiet there; commands and agents still work. This Windows path is verified on Linux only, so please report the first step that fails.

</details>

<details open>
<summary><strong>macOS (Terminal or VS Code terminal)</strong></summary>

1. Open Terminal, or VS Code and its terminal (<kbd>Ctrl</kbd>+<kbd>`</kbd>). Get git and curl (a popup installs the developer tools; skip if you have them):
   ```bash
   xcode-select --install
   ```
2. Install everything and download the project (asks before installing):
   ```bash
   curl -fsSL https://raw.githubusercontent.com/MRCube-code/fcc/main/get.sh | bash
   ```
3. Open a **new** terminal (or run `exec $SHELL`), go to any project folder and type:
   ```bash
   fcc
   ```
4. **Add a key:** open <http://127.0.0.1:8082/fcc/secrets>, paste one free key, press Save, then **Restart gateway**.

**VS Code:** `code ~/fcc` (or File, Open Folder) opens the project; the gateway starts by itself when you allow automatic tasks once, and `fcc` works in every integrated terminal.

</details>

<details open>
<summary><strong>Linux (any terminal or VS Code terminal)</strong></summary>

Debian and Ubuntu are handled for you. On other distributions install `git`, `curl` and `ca-certificates` first with your package manager.

1. Open a terminal, or VS Code and its terminal (<kbd>Ctrl</kbd>+<kbd>`</kbd>). Install everything and download the project (asks before installing; needs `sudo` for `apt`):
   ```bash
   sudo apt update && sudo apt install -y curl ca-certificates
   curl -fsSL https://raw.githubusercontent.com/MRCube-code/fcc/main/get.sh | bash
   ```
2. Open a **new** terminal (or run `exec $SHELL`), go to any project folder and type:
   ```bash
   fcc
   ```
3. **Add a key:** open <http://127.0.0.1:8082/fcc/secrets>, paste one free key, press Save, then **Restart gateway**.

**VS Code:** `code ~/fcc` opens the project. Allow automatic tasks once and the gateway starts by itself; `fcc` works in every integrated terminal (the `.vscode` settings also add `~/.local/bin` to the terminal PATH).

</details>

**Without get.sh** (any Linux, macOS or Termux Debian that already has `git`, `uv` and Claude Code): `git clone https://github.com/MRCube-code/fcc.git`, `cd fcc`, `./install.sh`, new terminal, `fcc`. To only list what is missing: `curl -fsSL https://raw.githubusercontent.com/MRCube-code/fcc/main/get.sh | bash -s -- --check`.

### What you need

| Needed | Why | Where it comes from |
| ------ | --- | ------------------- |
| Android (Termux + Debian), Debian 10+, Ubuntu 20.04+, macOS 13+ or Windows 10/11, 4 GB RAM, internet | Claude Code's own requirements | the guides above |
| `git`, `curl` | download and update the project | the guides above (`get.sh` installs them on Debian/Ubuntu) |
| [uv](https://github.com/astral-sh/uv) | runs the gateway and installs **Python 3.14** itself, so you never install Python | `get.sh`, `winget install --id=astral-sh.uv -e`, or `pip install uv` |
| [Claude Code](https://code.claude.com/docs/en/setup) | the coding agent | `get.sh`, or `winget install Anthropic.ClaudeCode` |
| One free API key | the models | [Groq](https://console.groq.com/keys), [OpenRouter](https://openrouter.ai/keys) or [Google AI Studio](https://aistudio.google.com/apikey); no card |
| Node.js 18+ (optional) | only the browser plugin | your package manager |

### The web home page and chat

With the gateway running, open <http://127.0.0.1:8082> in a browser on the same device. It is the front door to everything:

- **Chat** (`/fcc/chat`): talk to any free model in the browser. Pick *Automatic* (fast, balanced or strongest tier, with fallback) or one exact model. Replies stream in, code blocks have a Copy button, **Stop** cancels, **Download** saves the chat as Markdown. Your conversation stays in this browser only.
- **Models and settings** (`/fcc`): what each tier uses, change it, usage today, test every model, restart.
- **API keys** (`/fcc/secrets`): add or remove keys; saved values are never shown again.
- Gateway status, key counts per provider, and how to use the gateway from other apps (base URL plus the key `freecc`, or your `PROXY_AUTH_TOKEN`).

These pages only answer the device the gateway runs on (loopback plus a local `Host` header); other programs asking `/` still get the small JSON status. The chat goes through the gateway itself, so the free-only check, fallbacks and rate-limit handling apply, and your proxy token never reaches the browser.

### Choose models by hand (optional)

You do not need this section: after you add a key on `/fcc/secrets` the gateway picks working models itself, and `/fcc/models` lets you change them in the browser. To set models yourself, edit `.env` in the repo (it is ignored by git; `install.sh` created it):

Choose your provider and edit `.env`:

<details>
<summary><b>NVIDIA NIM</b> (free tier, 40 req/min)</summary>

```dotenv
NVIDIA_NIM_API_KEY="nvapi-your-key-here"

MODEL_OPUS="nvidia_nim/z-ai/glm4.7"
MODEL_SONNET="nvidia_nim/moonshotai/kimi-k2-thinking"
MODEL_HAIKU="nvidia_nim/stepfun-ai/step-3.5-flash"
MODEL="nvidia_nim/z-ai/glm4.7"                     # fallback
```

</details>

<details>
<summary><b>OpenRouter</b> (hundreds of models)</summary>

```dotenv
OPENROUTER_API_KEY="sk-or-your-key-here"

MODEL_OPUS="open_router/deepseek/deepseek-r1-0528:free"
MODEL_SONNET="open_router/openai/gpt-oss-120b:free"
MODEL_HAIKU="open_router/stepfun/step-3.5-flash:free"
MODEL="open_router/stepfun/step-3.5-flash:free"     # fallback
```

</details>

<details>
<summary><b>LM Studio</b> (fully local, no API key)</summary>

```dotenv
MODEL_OPUS="lmstudio/unsloth/MiniMax-M2.5-GGUF"
MODEL_SONNET="lmstudio/unsloth/Qwen3.5-35B-A3B-GGUF"
MODEL_HAIKU="lmstudio/unsloth/GLM-4.7-Flash-GGUF"
MODEL="lmstudio/unsloth/GLM-4.7-Flash-GGUF"         # fallback
```

</details>

<details>
<summary><b>Groq, Gemini, Ollama & any OpenAI-compatible API</b></summary>

Built-in presets only need an API key; use the provider name as the `MODEL` prefix:

```dotenv
GROQ_API_KEY="gsk_..."            # also: GEMINI_, CEREBRAS_, MISTRAL_, DEEPSEEK_, TOGETHER_API_KEY
MODEL="groq/llama-3.3-70b-versatile"
MODEL_HAIKU="gemini/gemini-2.5-flash"   # needs GEMINI_API_KEY
```

Local Ollama needs no key (`OLLAMA_BASE_URL` defaults to `http://localhost:11434/v1`):

```dotenv
MODEL="ollama/qwen3-coder"
```

Anything else that speaks the OpenAI chat API (vLLM, llama.cpp server, a company gateway, ...):

```dotenv
CUSTOM_BASE_URL="https://llm.example.com/v1"
CUSTOM_API_KEY="..."              # optional
MODEL="custom/my-model"
```

</details>

<details>
<summary><b>Mix providers</b> (use multiple providers together)</summary>

Each `MODEL_*` variable can use a different provider. `MODEL` is the default for Claude models without their own setting.

```dotenv
NVIDIA_NIM_API_KEY="nvapi-your-key-here"
OPENROUTER_API_KEY="sk-or-your-key-here"

MODEL_OPUS="nvidia_nim/moonshotai/kimi-k2.5"
MODEL_SONNET="open_router/deepseek/deepseek-r1-0528:free"
MODEL_HAIKU="lmstudio/unsloth/GLM-4.7-Flash-GGUF"
MODEL="nvidia_nim/z-ai/glm4.7"                      # default
```

</details>

<details>
<summary><b>Fallback chains</b> (never get stuck on a down or rate-limited model)</summary>

Any `MODEL*` variable can list several models, separated by commas. They are tried in order: if a model fails **before it sends any output** (server error, rate limit after retries, timeout, connection error), the request is replayed on the next one. Claude Code just sees a normal answer.

```dotenv
MODEL_SONNET="nvidia_nim/z-ai/glm4.7,open_router/arcee-ai/trinity-large-preview:free,lmstudio/qwen3-coder"
```

- Mix providers freely: each one keeps its own rate limits, so a 429 on NIM doesn't slow down OpenRouter.
- An error after the answer has started, or on the last model, is shown as usual.
- The proxy logs every switch as `MODEL_FALLBACK` in `server.log`.

</details>

### Manual run (advanced)

Normally just type `fcc`. To run the pieces yourself:

```bash
fcc --gateway          # gateway only, keeps running; other terminals (and VS Code) reuse it
fcc --restart          # stop the old gateway and start a fresh one
fcc run "explain main.py"   # one-shot answer, no interactive session (claude -p)
fcc resume / fcc continue   # reopen a previous session / the latest one
fcc stats [--json]     # requests, errors and tokens per free model today
fcc models [--json]    # each tier's model chain: free or refused, keys, cooldown
fcc paths              # where fcc keeps its files (existence only)
fcc map [folder]       # outline of a repo (one line per file) sized for small free-model context windows
fcc checkpoint save|list|diff|restore   # undo points for the working tree, git-based, never touches your branch
fcc update             # newest version, no reinstall (also /update inside Claude Code)
fcc completion bash    # also zsh, powershell: tab completion (eval "$(fcc completion bash)")
```

Without the `fcc` command, in two terminals:

```bash
uv run uvicorn server:app --host 127.0.0.1 --port 8082      # terminal 1
ANTHROPIC_AUTH_TOKEN="freecc" ANTHROPIC_BASE_URL="http://127.0.0.1:8082" claude   # terminal 2
```

If you set `PROXY_AUTH_TOKEN` in `.env`, use that value instead of `freecc` (`fcc` does this for you).

**Something not working?** Run the doctor. It checks your `.env`, that every configured model's provider has a key, is reachable and really offers that model, that Claude Code is installed, that the proxy is running, and common security mistakes:

```bash
uv run python doctor.py
```

```
 ✓ .env found
 ✓ nvidia_nim/z-ai/glm4.7 is available
 ✗ groq: GROQ_API_KEY is not set. Add it to your .env file. Get a key at https://console.groq.com/keys
 ✓ Claude Code 2.1.292 (Claude Code)
 ✓ proxy is running on port 8082
 ✓ no security issues found
```

<details>
<summary><b>Run with Docker</b></summary>

With your `.env` in place:

```bash
docker compose up -d --build
```

The proxy is then at `http://localhost:8082`, published on this machine only. Point Claude Code at it as above.

- LM Studio or Ollama running on your machine (not in Docker) is reached through `host.docker.internal`, e.g. `LM_STUDIO_BASE_URL="http://host.docker.internal:1234/v1"`.
- The image runs the proxy only; the Discord/Telegram bot needs the Claude Code CLI and runs outside Docker.

</details>

<details>
<summary><b>Remote access & security</b> (WSL, Docker, another machine)</summary>

By default the proxy only accepts connections from this machine. To reach it from elsewhere:

```dotenv
PROXY_AUTH_TOKEN="pick-a-long-random-string"
```

```bash
uv run uvicorn server:app --host 0.0.0.0 --port 8082
ANTHROPIC_AUTH_TOKEN="pick-a-long-random-string" ANTHROPIC_BASE_URL="http://<proxy-ip>:8082" claude
```

When `PROXY_AUTH_TOKEN` is set, every API call must send it (`Authorization: Bearer` or `x-api-key`); `/health` stays open. Never expose the proxy without it: anyone who can reach it could spend your provider quota.

</details>

<details>
<summary><b>VSCode Extension Setup</b></summary>

Opening this folder in VS Code already does the setup: the `.vscode/` files start the gateway when the folder opens (VS Code asks once to allow automatic tasks), set the Claude Code extension's environment, and turn on `claudeCode.disableLoginPrompt` so a free account is not asked to sign in to Anthropic. `claudeCode.useTerminal` is on, so the Claude icon opens the CLI in the integrated terminal (it needs the `claude` CLI installed). In any other folder add the same settings yourself:

1. Start the proxy (`fcc --gateway`, or just `fcc`).
2. Open Settings (`Ctrl + ,`), search for `claudeCode.environmentVariables`, click **Edit in settings.json** and add:

```json
"claudeCode.environmentVariables": [
  { "name": "ANTHROPIC_BASE_URL", "value": "http://127.0.0.1:8082" },
  { "name": "ANTHROPIC_AUTH_TOKEN", "value": "freecc" }
],
"claudeCode.disableLoginPrompt": true
```

If you set `PROXY_AUTH_TOKEN` in `.env`, put that value instead of `freecc` in both places, otherwise the gateway answers 401.

Older extension versions used the name `claude-code.environmentVariables`; the current documentation uses `claudeCode.`. Environment variables can also go in the `env` block of `~/.claude/settings.json`, which the extension and the CLI share.

**Linux and macOS:** nothing extra. The integrated terminal is your normal shell, so `fcc` works there once `install.sh` has run (the `.vscode` settings also put `~/.local/bin` on the terminal's PATH).

**Windows (no WSL, no PowerShell scripts):** the launcher is Python, so it runs in any VS Code terminal (cmd, PowerShell or Git Bash). *This path has been tested on Linux only; I could not run Windows, so tell me if a step fails.*

1. Install the two programs, from any terminal: `winget install --id=astral-sh.uv -e` and `winget install Anthropic.ClaudeCode` (or `pip install uv`). Open a new terminal afterwards.
2. `git clone https://github.com/MRCube-code/fcc.git`, or press **Code, Download ZIP** on GitHub and unzip it.
3. `cd fcc`, then `install.cmd`. It installs the Python packages (uv fetches Python 3.14 itself), creates `.env`, puts the folder on your user PATH and adds the plugin.
4. Close VS Code and open it again, open any project, and in its terminal type `fcc`. The first run needs a few minutes while uv downloads packages.
5. Open <http://127.0.0.1:8082/fcc/secrets>, paste one free key, press Save, then Restart gateway.

Without the PATH step you can always run `uv run python fcc_launcher.py` inside the `fcc` folder. Opening the `fcc` folder itself in VS Code also works: its tasks use that command. Limits on Windows: the plugin's hooks call `python3`, which Windows usually lacks, so its automatic checks and lint hooks stay quiet (the commands and agents still work).

*Prefer Linux tools on Windows?* WSL works too: `wsl --install -d Ubuntu`, run the one-command install inside Ubuntu, then `code ~/fcc`.

Several terminals are fine: `fcc` reuses a gateway that is already running (and leaves it running when it did not start it). `fcc --restart` replaces it, `fcc --gateway` starts only the gateway. Tasks in the Command Palette (*Tasks: Run Task*): gateway, restart gateway, Claude Code in the terminal, and the four checks. In Termux itself run `proot-distro login debian` first; everything here runs inside Debian.

</details>

<details>
<summary><b>Switch models inside Claude Code</b> (<code>/model</code> picker)</summary>

The proxy lists every model from your `MODEL*` settings (fallback chains included) at `/v1/models`. Turn on Claude Code's gateway model discovery and they show up in `/model`, labelled with the setting that uses them:

```bash
CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY=1 ANTHROPIC_AUTH_TOKEN="freecc" ANTHROPIC_BASE_URL="http://localhost:8082" claude
```

Picking one (its ID looks like `claude-fcc/groq/llama-3.3-70b-versatile`) sends that session's requests straight to that model; you can also start with it: `claude --model claude-fcc/<provider>/<model>`. Claude Code refreshes the list at each startup.

</details>

<details>
<summary><b>Multi-Model Support (Model Picker)</b></summary>

`claude-pick` lets you choose any model a provider offers, its full catalog, each time you launch Claude, without editing `MODEL` in `.env`. It works with every provider (NIM, OpenRouter, LM Studio, Ollama, Groq, Gemini, …): the running proxy fetches the list with the key from your `.env`.

https://github.com/user-attachments/assets/9a33c316-90f8-4418-9650-97e7d33ad645

**1. Install [fzf](https://github.com/junegunn/fzf)** (required for the interactive picker):

```bash
brew install fzf        # macOS/Linux
```

**2. Add the alias to `~/.zshrc` or `~/.bashrc`:**

```bash
# Change the path if you cloned the repo somewhere else
alias claude-pick="$HOME/fcc/claude-pick"
```

Then reload your shell (`source ~/.zshrc` or `source ~/.bashrc`), start the proxy, and run:

```bash
claude-pick              # models of the provider in your MODEL setting
claude-pick groq         # or name a provider: groq, gemini, open_router, ollama, ...
claude-pick gemini -c    # extra arguments go to claude
```

It launches `claude --model claude-fcc/<provider>/<model>`, which the proxy routes to that model.

**Skip the picker with a fixed model** (no picker needed):

```bash
alias claude-kimi='ANTHROPIC_BASE_URL="http://localhost:8082" ANTHROPIC_AUTH_TOKEN="freecc:nvidia_nim/moonshotai/kimi-k2.5" claude'
```

</details>

---

## How It Works

```
┌─────────────────┐        ┌──────────────────────┐        ┌──────────────────┐
│  Claude Code    │───────>│  Free Claude Code    │───────>│  LLM Provider    │
│  CLI / VSCode   │<───────│  Proxy (:8082)       │<───────│  NIM / OR / LMS  │
└─────────────────┘        └──────────────────────┘        └──────────────────┘
   Anthropic API                     │                       OpenAI-compatible
   format (SSE)              ┌───────┴────────┐                format (SSE)
                             │ Optimizations  │
                             ├────────────────┤
                             │ Quota probes   │
                             │ Title gen skip │
                             │ Prefix detect  │
                             │ Suggestion skip│
                             │ Filepath mock  │
                             └────────────────┘
```

- **Transparent proxy**: Claude Code sends standard Anthropic API requests to the proxy server
- **Per-model routing**: Opus / Sonnet / Haiku requests are resolved to their model-specific backend and provider, with the default `MODEL` as fallback
- **Request optimization**: 5 categories of trivial requests (quota probes, title generation, prefix detection, suggestions, filepath extraction) are intercepted and responded to instantly without using API quota (including the session-title request newer Claude Code sends)
- **Model tiers**: Claude Code's `/model` lists Haiku, Sonnet, Opus and Fable. Each maps to its own group of free models: `MODEL_HAIKU` (fastest, lightest), `MODEL_SONNET` (average), `MODEL_OPUS` (stronger, slower), `MODEL_FABLE` (strongest, slowest). A group is a comma-separated chain; when its first model is rate limited, too large or down, the next one in the same group answers, and `MODEL` is the last resort. A tier with no group uses `MODEL`. The groups in `.env.example` are a judgement from model size, speed and each vendor's own description, not a benchmark: check them with `tools/verify_models.py` and reorder to taste. Models picked by name in `/model` (`claude-fcc/...`) are used as picked, with the same fallback.
- **Lean mode (Groq)**: Groq's free plan allows 8k tokens a minute for `gpt-oss-20b`, `gpt-oss-120b` and `qwen3.8-27b`, less than one normal Claude Code request (about 12k tokens). Requests to providers in `LEAN_PROVIDERS` are shrunk first: rarely used tools (Agent, Skill, Workflow, ...) are dropped, tool descriptions cut to one line, `<system-reminder>` blocks removed, the system prompt cut to 3000 characters and output capped at 1500 tokens. A real request went from about 12k to about 2k tokens (estimated as characters/4). The model sees a thinner prompt, so use Groq for short tasks and keep it last in a group.
- **Slow or failing free models**: Claude Code's first request is large (about 12k tokens: system prompt plus 12 tool definitions), and with thinking on, reasoning models spend a long time on a trivial message. `.claude/settings.json` turns thinking off (`MAX_THINKING_TOKENS=0`). Providers with a small tokens-per-minute limit (Groq's free `gpt-oss-120b` allows 8k) answer HTTP 413, which Claude Code shows as "Request too large (max 32MB)"; the gateway then skips that model for 5 minutes and uses the next one in `MODEL`. Put those models last in `MODEL`.
- **Context size**: `claude-pick` and `model_browser.py` tell Claude Code each model's context window (128k when unknown). If you start `claude` yourself, set `CLAUDE_CODE_MAX_CONTEXT_TOKENS`, or it assumes 1M and compacts too late
- **Format translation**: real requests are translated from Anthropic format to the provider's OpenAI-compatible format and streamed back. Mid-conversation `system` messages that current Claude Code sends become user turns, since many models only accept a leading system prompt
- **Thinking tokens**: `<think>` tags and `reasoning_content` fields are converted into native Claude thinking blocks so Claude Code renders them correctly. Reasoning is only switched on (NIM, OpenRouter) when Claude Code asks for thinking (`adaptive` or `enabled`), so side requests like compaction don't spend reasoning tokens
- **Output limits**: Claude Code asks for up to 128k output tokens, more than many models allow. When a provider rejects that and states its limit (Groq, DeepSeek, OpenAI-style errors), the request is retried with that limit and the model is remembered. To pick a lower value yourself, set `CLAUDE_CODE_MAX_OUTPUT_TOKENS` when starting Claude Code
- **Images**: pasted images are sent as OpenAI `image_url` parts. If a model rejects them, the request is retried once without images and that model is remembered as text-only. Images inside tool results (e.g. `Read` on a PNG) become a short placeholder instead of raw base64
- **Tool calls**: native tool calls and tool calls a model writes as text become Anthropic `tool_use` blocks; a turn with tool calls always ends with `stop_reason: tool_use`
- **Fallback chains**: a model that fails before answering is skipped for the next model in its `MODEL*` chain
- **Errors**: provider failures reach Claude Code as real Anthropic errors (an SSE `error` event, or an HTTP error status for `stream: false`), so Claude Code's own retries kick in instead of the error being shown as model output
- **Keepalive**: the stream carries an SSE `ping` every 15s, so Claude Code's idle watchdog never cuts off a slow model

---

## Lite mode (default)

`fcc` gives the model six tools (Bash, Read, Edit, Write, Glob, Grep) and no MCP servers, so each request is much smaller and small models are less confused. Use `fcc --full` (or `FCC_FULL=1`) for agents, `/parallel-build`, web tools and MCP servers. The VS Code extension is not affected.

## Updating

Type `/update` inside Claude Code, or run `fcc update`. Then reopen fcc (`fcc --restart`).

- fcc checks GitHub every 12 hours and only **tells** you; nothing is installed until you ask.
- Your keys, `.env` and settings are left alone. Every replaced file is backed up, and
  `fcc update --undo` puts them back.
- If you edited fcc's own files, the update stops and lists them; `--force` replaces them.
- `fcc update --check` only checks. `FCC_UPDATE_CHECK=0` turns the automatic check off.
- Updates run code from the repository in `FCC_UPDATE_REPO` (default `MRCube-code/fcc`),
  so only use a repository you trust.
- A copy from before the updater existed needs one last manual update (re-run `get.sh`
  in a fresh folder, or unzip the new version over it).

### `/model` shows `auto` instead of Opus, Sonnet, Haiku

Another router left `ANTHROPIC_DEFAULT_*_MODEL=auto` in your shell or
`~/.claude/settings.json`. `fcc` overrides it for its own sessions. For plain `claude` or the
VS Code extension, delete those lines.

## Safety defaults

- Claude Code started by the Telegram/Discord bot runs with `--permission-mode acceptEdits`, not with permissions skipped. Add allow rules to the workspace's `.claude/settings.json` for commands the bot should run.
- Without `ALLOWED_DIR`, the bot works in `CLAUDE_WORKSPACE`, not in the proxy's own folder, and does not receive `*_API_KEY`, `*_TOKEN` or `*_SECRET` variables.
- The proxy answers 403 to requests carrying a non-local `Origin` header (web pages).

---

## Free-only mode

`FREE_MODELS_ONLY=true` (the default) stops the proxy from sending requests to models that may be billed, and hides them from `/model`:

- **OpenRouter**: only IDs ending in `:free`
- **Gemini**: known paid-only models (`*-pro*`, Gemini 4 Carbon/Neon/Argon) are refused
- **Groq, NVIDIA NIM, Cloudflare, LM Studio, Ollama**: allowed
- **Custom**: only models you wrote in `MODEL*` yourself
- **DeepSeek, Together, Cerebras, Mistral**: always refused. Cerebras only gives trial credits that need a payment method, and Mistral's free mode returns 402 for API calls (checked 9 Dec 2026, see the Cerebras and Mistral usage docs). Set `FREE_MODELS_ONLY=false` to use them anyway.

This checks model IDs, not your billing settings: a key with billing enabled can still be charged. It also caps OpenRouter at 20 and Groq at 30 requests per minute. OpenRouter free models are further limited to 50 requests per day for accounts that have bought less than $10 of credits.

On a 429 the proxy does not retry by itself: it moves to the next model in the chain, or returns the error for Claude Code to retry. Only that model is cooled down, honouring `Retry-After`, and no request is sent to it meanwhile. While free-only mode is on, a client's `extra_body` is ignored.

List models without the interactive picker with `python3 model_browser.py --list`, and check streaming, tool calls and a small coding task with `python3 tools/verify_models.py`.

---

## Providers

| Provider                                                | Cost              | Rate Limit | Models                            | Best For                             |
| ------------------------------------------------------- | ----------------- | ---------- | --------------------------------- | ------------------------------------ |
| **NVIDIA NIM**                                          | Free              | 40 req/min | Kimi K2, GLM5, Devstral, MiniMax  | Daily driver, generous free tier     |
| **OpenRouter**                                          | Free / Paid       | Varies     | 200+ (GPT-4o, Claude, Step, etc.) | Model variety, fallback options      |
| **LM Studio**                                           | Free (local)      | Unlimited  | Any GGUF model                    | Privacy, offline use, no rate limits |
| **Ollama**                                              | Free (local)      | Unlimited  | Any Ollama model                  | Local models with a simple CLI       |
| **Groq, Gemini, Cerebras, Mistral, DeepSeek, Together** | Free tiers / Paid | Varies     | Each provider's catalog           | Fast inference, fallback chains      |

Switch providers by changing `MODEL` in `.env`. Use the prefix format `provider/model/name`. Invalid prefix causes an error. A provider whose key is missing answers with a clear error naming the variable to set.

| Provider              | MODEL prefix      | API Key Variable            | Base URL                                          |
| --------------------- | ----------------- | --------------------------- | ------------------------------------------------- |
| NVIDIA NIM            | `nvidia_nim/...`  | `NVIDIA_NIM_API_KEY`        | `integrate.api.nvidia.com/v1`                     |
| OpenRouter            | `open_router/...` | `OPENROUTER_API_KEY`        | `openrouter.ai/api/v1`                            |
| LM Studio             | `lmstudio/...`    | (none)                      | `localhost:1234/v1` (`LM_STUDIO_BASE_URL`)        |
| Ollama                | `ollama/...`      | (none)                      | `localhost:11434/v1` (`OLLAMA_BASE_URL`)          |
| Groq                  | `groq/...`        | `GROQ_API_KEY`              | `api.groq.com/openai/v1`                          |
| Cerebras              | `cerebras/...`    | `CEREBRAS_API_KEY`          | `api.cerebras.ai/v1`                              |
| Google Gemini         | `gemini/...`      | `GEMINI_API_KEY`            | `generativelanguage.googleapis.com/v1beta/openai` |
| Mistral               | `mistral/...`     | `MISTRAL_API_KEY`           | `api.mistral.ai/v1`                               |
| Cohere (trial key)    | `cohere/...`      | `COHERE_API_KEY`            | `api.cohere.ai/compatibility/v1`                  |
| DeepSeek              | `deepseek/...`    | `DEEPSEEK_API_KEY`          | `api.deepseek.com/v1`                             |
| Together AI           | `together/...`    | `TOGETHER_API_KEY`          | `api.together.xyz/v1`                             |
| Any OpenAI-compatible | `custom/...`      | `CUSTOM_API_KEY` (optional) | `CUSTOM_BASE_URL`                                 |

LM Studio runs locally. Start the server in the Developer tab or via `lms server start`, load a model, and set `MODEL` to the model identifier.

---

## Discord Bot

Control Claude Code remotely from Discord. Send tasks, watch live progress, and manage multiple concurrent sessions. Telegram is also supported.

**Capabilities:**

- Tree-based message threading: reply to a message to fork the conversation
- Session persistence across server restarts, crash-safe: `sessions.json` (in `CLAUDE_WORKSPACE`) is written atomically, and an unreadable file is kept as `sessions.json.corrupt-<time>` instead of being overwritten
- Live streaming of thinking tokens, tool calls, and results
- Many conversations in parallel; at most `MAX_CONCURRENT_CLI` Claude Code processes run at once (default 4), further tasks wait for a free slot
- **Voice notes**: send voice messages; they are transcribed and processed like regular prompts (see [Voice Notes](#voice-notes))
- Commands: `/stop` (cancel tasks; reply to a message to stop only that task), `/clear` (standalone: reset all sessions; reply to a message to clear that branch downwards), `/stats`

### Setup

1. **Create a Discord Bot**: Go to [Discord Developer Portal](https://discord.com/developers/applications), create an application, add a bot, and copy the token. Enable **Message Content Intent** under Bot settings.

2. **Edit `.env`:**

```dotenv
MESSAGING_PLATFORM="discord"
DISCORD_BOT_TOKEN="your_discord_bot_token"
ALLOWED_DISCORD_CHANNELS="123456789,987654321"
```

> Enable Developer Mode in Discord (Settings → Advanced), then right-click a channel and "Copy ID" to get channel IDs. Comma-separate multiple channels. If empty, no channels are allowed.

3. **Configure the workspace** (where Claude will operate):

```dotenv
CLAUDE_WORKSPACE="./agent_workspace"
ALLOWED_DIR="C:/Users/yourname/projects"
```

4. **Start the server:**

```bash
uv run uvicorn server:app --port 8082
```

5. **Invite the bot** (OAuth2 URL Generator, scopes: `bot`, permissions: Read Messages, Send Messages, Manage Messages, Read Message History). Send a task to an allowed channel and Claude responds with live thinking tokens and tool calls. Use commands above to cancel or clear.

### Telegram (Alternative)

To use Telegram instead, set `MESSAGING_PLATFORM=telegram` and configure:

```dotenv
TELEGRAM_BOT_TOKEN="your_telegram_bot_token"
ALLOWED_TELEGRAM_USER_ID="your_telegram_user_id"
```

Get a token from [@BotFather](https://t.me/BotFather); find your user ID via [@userinfobot](https://t.me/userinfobot).

### Voice Notes

Send voice messages on Telegram or Discord; they are transcribed to text and processed as regular prompts. Two transcription backends are available:

- **Local Whisper** (default): Uses [Hugging Face transformers Whisper](https://huggingface.co/openai/whisper-large-v3-turbo) — free, no API key, works offline, CUDA compatible. No ffmpeg required.
- **NVIDIA NIM**: Uses NVIDIA NIM Whisper/Parkeet models via gRPC — requires `NVIDIA_NIM_API_KEY`.

Install the optional voice extras:

```bash
# For local Whisper (cpu/cuda)
uv sync --extra voice_local

# For NVIDIA NIM transcription
uv sync --extra voice

# Install both
uv sync --extra voice --extra voice_local
```

**Configuration:**

| Variable             | Description                                                                 | Default |
| -------------------- | --------------------------------------------------------------------------- | ------- |
| `VOICE_NOTE_ENABLED` | Enable voice note handling                                                  | `true`  |
| `WHISPER_DEVICE`     | `cpu` \| `cuda` \| `nvidia_nim`                                             | `cpu`   |
| `WHISPER_MODEL`      | See supported models below                                                  | `base`  |
| `HF_TOKEN`           | Hugging Face token for faster model downloads (optional, for local Whisper) | —       |
| `NVIDIA_NIM_API_KEY` | API key for NVIDIA NIM (required for `nvidia_nim` device)                   | —       |

**Supported `WHISPER_MODEL` values:**

| Model                                                                       | Device         | Description                            |
| --------------------------------------------------------------------------- | -------------- | -------------------------------------- |
| `tiny`, `base`, `small`, `medium`, `large-v2`, `large-v3`, `large-v3-turbo` | `cpu` / `cuda` | Local Whisper (Hugging Face)           |
| `openai/whisper-large-v3`                                                   | `nvidia_nim`   | Auto language detection (best overall) |
| `nvidia/parakeet-ctc-1.1b-asr`                                              | `nvidia_nim`   | English-only                           |
| `nvidia/parakeet-ctc-0.6b-asr`                                              | `nvidia_nim`   | English-only                           |
| `nvidia/parakeet-ctc-0.6b-zh-cn`                                            | `nvidia_nim`   | Mandarin Chinese                       |
| `nvidia/parakeet-ctc-0.6b-zh-tw`                                            | `nvidia_nim`   | Traditional Chinese                    |
| `nvidia/parakeet-ctc-0.6b-es`                                               | `nvidia_nim`   | Spanish                                |
| `nvidia/parakeet-ctc-0.6b-vi`                                               | `nvidia_nim`   | Vietnamese                             |
| `nvidia/parakeet-1.1b-rnnt-multilingual-asr`                                | `nvidia_nim`   | Multilingual RNNT                      |

---

## Models

<details>
<summary><b>NVIDIA NIM</b></summary>

Full list in [`nvidia_nim_models.json`](nvidia_nim_models.json).

Popular models:

- `nvidia_nim/minimaxai/minimax-m2.5`
- `nvidia_nim/qwen/qwen3.5-397b-a17b`
- `nvidia_nim/z-ai/glm5`
- `nvidia_nim/stepfun-ai/step-3.5-flash`
- `nvidia_nim/moonshotai/kimi-k2.5`

Browse: [build.nvidia.com](https://build.nvidia.com/explore/discover)

Update model list:

```bash
curl "https://integrate.api.nvidia.com/v1/models" > nvidia_nim_models.json
```

</details>

<details>
<summary><b>OpenRouter</b></summary>

Hundreds of models from StepFun, OpenAI, Anthropic, Google, and more.

Popular models:

- `open_router/stepfun/step-3.5-flash:free`
- `open_router/deepseek/deepseek-r1-0528:free`
- `open_router/openai/gpt-oss-120b:free`

Browse: [openrouter.ai/models](https://openrouter.ai/models)

Browse free models: [https://openrouter.ai/collections/free-models](https://openrouter.ai/collections/free-models)

</details>

<details>
<summary><b>LM Studio</b></summary>

Run models locally with [LM Studio](https://lmstudio.ai). Load a model in the Chat or Developer tab, then set `MODEL` to its identifier.

Examples (native tool-use support):

- `LiquidAI/LFM2-24B-A2B-GGUF`
- `unsloth/MiniMax-M2.5-GGUF`
- `unsloth/GLM-4.7-Flash-GGUF`
- `unsloth/Qwen3.5-35B-A3B-GGUF`
- `LocoreMind/LocoOperator-4B`

Browse: [model.lmstudio.ai](https://model.lmstudio.ai)

</details>

---

## Configuration

| Variable                            | Description                                                                                     | Default                                           |
| ----------------------------------- | ----------------------------------------------------------------------------------------------- | ------------------------------------------------- |
| `MODEL`                             | Default model (`provider/model/name`); comma-separate a chain to fall back on errors            | `nvidia_nim/stepfun-ai/step-3.5-flash`            |
| `MODEL_OPUS`                        | Model for Claude Opus requests (optional, falls back to `MODEL`)                                | `nvidia_nim/z-ai/glm4.7`                          |
| `MODEL_SONNET`                      | Model for Claude Sonnet requests (optional, falls back to `MODEL`)                              | `open_router/arcee-ai/trinity-large-preview:free` |
| `MODEL_HAIKU`                       | Model for Claude Haiku requests (optional, falls back to `MODEL`)                               | `open_router/stepfun/step-3.5-flash:free`         |
| `NVIDIA_NIM_API_KEY`                | NVIDIA API key (NIM provider)                                                                   | required                                          |
| `OPENROUTER_API_KEY`                | OpenRouter API key (OpenRouter provider)                                                        | required                                          |
| `LM_STUDIO_BASE_URL`                | LM Studio server URL                                                                            | `http://localhost:1234/v1`                        |
| `OLLAMA_BASE_URL`                   | Ollama server URL                                                                               | `http://localhost:11434/v1`                       |
| `GROQ_API_KEY` … `TOGETHER_API_KEY` | Keys for the Groq, Cerebras, Gemini, Mistral, DeepSeek and Together presets                     | `""`                                              |
| `CUSTOM_BASE_URL`                   | Any OpenAI-compatible endpoint, used as `custom/<model>`                                        | `""`                                              |
| `CUSTOM_API_KEY`                    | API key for `CUSTOM_BASE_URL` (optional)                                                        | `""`                                              |
| `HOST`                              | Interface the proxy listens on (`python server.py`); use `0.0.0.0` only with `PROXY_AUTH_TOKEN` | `127.0.0.1`                                       |
| `PROXY_AUTH_TOKEN`                  | Token clients must send as `ANTHROPIC_AUTH_TOKEN` (empty = no check)                            | `""`                                              |
| `LOG_LEVEL`                         | `server.log` level; `DEBUG` also logs full request payloads (prompts, files)                    | `INFO`                                            |
| `FREE_MODELS_ONLY`                  | Refuse models that may be billed (see Free-only mode)                                           | `true`                                            |
| `AUTO_SWITCH`                       | When a model fails before output (rate limit, request too large, down), try the `MODEL` chain next. Also applies to a model picked in `/model`. Models whose provider has no key are skipped | `true` |
| `MODEL_FABLE`                       | Group for Claude Code's Fable entry: the strongest, slowest models. Comma-separated chain, tried in order | falls back to `MODEL` |
| `LEAN_PROVIDERS`                    | Providers whose requests are shrunk to fit a small tokens-per-minute limit (see Free-tier notes) | `groq` |
| `OPENROUTER_DAILY_LIMIT`            | Requests per day OpenRouter allows your account (50 under 10 credits, 1000 above); shown by the status line and `/fcc/usage` | `50` |
| `USAGE_FILE`                        | Where the gateway keeps today's request and token counts | `usage.json` |
| `PROVIDER_RATE_LIMIT`               | LLM API requests per window, per provider                                                       | `40`                                              |
| `PROVIDER_RATE_WINDOW`              | Rate limit window (seconds)                                                                     | `60`                                              |
| `PROVIDER_MAX_CONCURRENCY`          | Max simultaneous open streams, per provider                                                     | `5`                                               |
| `HTTP_READ_TIMEOUT`                 | Read timeout for provider API requests (seconds)                                                | `120`                                             |
| `PROVIDER_READ_TIMEOUTS`            | Read timeout per provider in seconds, e.g. `gemini=120,open_router=150`; unlisted providers use `HTTP_READ_TIMEOUT` | `""`                                              |
| `RATE_LIMIT_MAX_WAIT`               | When every model of a request is rate limited, wait up to this many seconds for the first to recover instead of answering 429 (Claude Code retries 429s with a growing delay, which is slower). `0` turns it off | `45` |
| `SPREAD_LOAD`                       | `true` rotates which ready model of a tier answers first (round robin) instead of always starting with the first: fewer rate limits, but the answering model varies. Pinned models and `x-fcc-no-fallback` requests are never rotated | `false` |
| `TOOL_RESULT_MAX_CHARS`             | Cut tool results (file reads, build logs) longer than this many characters when sending them on, keeping the start and end; older results are cut to 1500. `0` = off. Providers in `LEAN_PROVIDERS` always cut, at 6000 unless this is lower | `0` |
| `HTTP_WRITE_TIMEOUT`                | Write timeout for provider API requests (seconds)                                               | `10`                                              |
| `HTTP_CONNECT_TIMEOUT`              | Connect timeout for provider API requests (seconds)                                             | `10`                                              |
| `FAST_PREFIX_DETECTION`             | Enable fast prefix detection                                                                    | `true`                                            |
| `ENABLE_NETWORK_PROBE_MOCK`         | Enable network probe mock                                                                       | `true`                                            |
| `ENABLE_TITLE_GENERATION_SKIP`      | Skip title generation                                                                           | `true`                                            |
| `ENABLE_SUGGESTION_MODE_SKIP`       | Skip suggestion mode                                                                            | `true`                                            |
| `ENABLE_FILEPATH_EXTRACTION_MOCK`   | Enable filepath extraction mock                                                                 | `true`                                            |
| `MESSAGING_PLATFORM`                | Messaging platform: `discord` or `telegram`                                                     | `discord`                                         |
| `DISCORD_BOT_TOKEN`                 | Discord Bot Token                                                                               | `""`                                              |
| `ALLOWED_DISCORD_CHANNELS`          | Comma-separated channel IDs (empty = none allowed)                                              | `""`                                              |
| `TELEGRAM_BOT_TOKEN`                | Telegram Bot Token                                                                              | `""`                                              |
| `ALLOWED_TELEGRAM_USER_ID`          | Allowed Telegram User ID (empty = nobody allowed)                                               | `""`                                              |
| `VOICE_NOTE_ENABLED`                | Enable voice note handling                                                                      | `true`                                            |
| `WHISPER_MODEL`                     | Local Whisper model size                                                                        | `base`                                            |
| `WHISPER_DEVICE`                    | `cpu` \                                                                                         | `cuda`                                            |
| `MESSAGING_RATE_LIMIT`              | Messaging messages per window                                                                   | `1`                                               |
| `MESSAGING_RATE_WINDOW`             | Messaging window (seconds)                                                                      | `1`                                               |
| `MAX_CONCURRENT_CLI`                | Claude Code processes the bot runs at once; more tasks wait                                     | `4`                                               |
| `CLAUDE_WORKSPACE`                  | Directory for agent workspace                                                                   | `./agent_workspace`                               |
| `ALLOWED_DIR`                       | Allowed directories for agent                                                                   | `""`                                              |

See [`.env.example`](.env.example) for all supported parameters.

---

## Development

### Project Structure

```
free-claude-code/
├── server.py              # Entry point
├── api/                   # FastAPI routes, request detection, optimization handlers
├── providers/             # BaseProvider, OpenAICompatibleProvider, NIM, OpenRouter, LM Studio
│   └── common/            # Shared utils (SSE builder, message converter, parsers, error mapping)
├── messaging/             # MessagingPlatform ABC + Discord/Telegram bots, session management
├── config/                # Settings, NIM config, logging
├── cli/                   # CLI session and process management
└── tests/                 # Pytest test suite
```

### Commands

```bash
uv run ruff format     # Format code
uv run ruff check      # Code style checking
uv run ty check        # Type checking
uv run pytest          # Run tests
```

---

## Extending

### Adding a Provider

For **OpenAI-compatible APIs** (Groq, Together AI, etc.), extend `OpenAICompatibleProvider`:

```python
from providers.openai_compat import OpenAICompatibleProvider
from providers.base import ProviderConfig


class MyProvider(OpenAICompatibleProvider):
    def __init__(self, config: ProviderConfig):
        super().__init__(
            config,
            provider_name="MYPROVIDER",
            base_url="https://api.example.com/v1",
            api_key=config.api_key,
        )

    def _build_request_body(self, request):
        return build_request_body(request)  # Your request builder
```

For **fully custom APIs**, extend `BaseProvider` directly:

```python
from providers.base import BaseProvider, ProviderConfig


class MyProvider(BaseProvider):
    async def stream_response(self, request, input_tokens=0, *, request_id=None):
        # Yield Anthropic SSE format events
        ...
```

### Adding a Messaging Platform

Extend `MessagingPlatform` in `messaging/` to add Slack or other platforms:

```python
from messaging.base import MessagingPlatform


class MyPlatform(MessagingPlatform):
    async def start(self):
        # Initialize connection
        ...

    async def stop(self):
        # Cleanup
        ...

    async def send_message(
        self, chat_id, text, reply_to=None, parse_mode=None, message_thread_id=None
    ):
        # Send a message
        ...

    async def edit_message(self, chat_id, message_id, text, parse_mode=None):
        # Edit an existing message
        ...

    def on_message(self, handler):
        # Register callback for incoming messages
        ...
```

---

## Contributing

- Report bugs or suggest features via [Issues](https://github.com/MRCube-code/fcc/issues)
- Add new LLM providers (Groq, Together AI, etc.)
- Add new messaging platforms (Slack, etc.)
- Improve test coverage
- Not accepting Docker Integration for now
- New and interesting features

```bash
# Fork the repo, then:
git checkout -b my-feature
# Make your changes
uv run ruff format && uv run ruff check && uv run ty check && uv run pytest
# Open a pull request
```

---

## License

This project is licensed under the **MIT License**. See the [LICENSE](LICENSE) file for details.

Built with [FastAPI](https://fastapi.tiangolo.com/), [OpenAI Python SDK](https://github.com/openai/openai-python), [discord.py](https://github.com/Rapptz/discord.py), and [python-telegram-bot](https://python-telegram-bot.org/).

---

## Status line, plugin pack and phone tools

- **Status line**: `.claude/statusline.py` shows the model, context used, and today's requests and tokens per provider (with what is left where the limit is known) under the chat box. Counts cover only requests through this gateway.
- **Plugin pack**: `fcc-pack/` is a Claude Code marketplace with the `fcc-tools` plugin: `/fcc-tools:quota`, `/fcc-tools:models-health`, `/fcc-tools:phone-doctor`, four agents and the skills `free-model-tiers`, `new-project`, `termux-helper` and `phone-assist`. Install with `claude plugin marketplace add ./fcc-pack` then `claude plugin install fcc-tools@fcc-pack`.
- **Everything on by default (`fcc`, `fcc-start`, `fcc.cmd`)**: starting Claude Code through `fcc` sets `CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY=1` (so `/model` lists every real free model, not only Haiku/Sonnet/Opus/Fable/default), loads the `fcc-tools` plugin for that session (`--plugin-dir`), passes a status line and deny rules for `~/.config/fcc` (`--settings`, never `bypassPermissions`), and runs `fcc_home.py`, which copies the agents (`backend-builder`, `frontend-builder`, `test-engineer`, `integration-reviewer`, `scout`) and commands (`/parallel-build`, `/map` (repo outline), `/checkpoint` (save and restore undo points), `/commit-msg` (writes a commit message, never commits), `/review-changes` (read-only review of uncommitted changes, a commit or a branch), `/init-agents` (writes AGENTS.md from the real repo), `/handoff` (writes HANDOFF.md so a new session can continue), `/ctf` (CTF challenges: triage then method per category), `/secaudit` (leaked secrets and risky code in your own project), `/palette` (colour palette and type scale with checked contrast), `/fix-bug` (reproduce, root cause, test, fix), `/test-gen`, `/explain-code`, `/bughunt`, `/verify`, `/quota`, `/models-health`, `/phone-doctor`) into `~/.claude/` so they work in every folder under their short names. A file you wrote yourself with the same name is never overwritten. In the VS Code extension the discovery switch comes from `.vscode/settings.json`; run `python3 fcc_home.py sync` once to get the agents and commands there.
- **Speed**: usage counts are written to disk at most every 2 seconds, atomically, instead of on every request (3.5 µs instead of 147 µs per request on a fast disk, and no blocking write inside the event loop); a cold `fcc` start no longer sleeps when no old gateway was running and polls the health check every 0.1 s (1.58 s to 0.48 s with a stub gateway that takes 0.3 s to boot).
- **Security, CTF and design helpers** (`fcc-pack/fcc-tools/scripts`, standard library only, Python 3.9+): `ctf_triage.py FILE` (real file type, data hidden after the end of a file, embedded files, strings, flag-shaped text also inside base64/hex/rot13/reversed; it never runs the file), `secaudit.py [FOLDER]` (key-like text without printing values, secret files tracked by git or readable by others, `shell=True`, `eval`, pickle, TLS off, `innerHTML`, SQL built from strings), `headers.py URL` (one GET, reports missing security headers and weak cookies), `palette.py --seed "#hex"` (tinted neutrals, contrast at least 7:1 for text and 4.5:1 for muted text, CSS variables, `--check` for any pair, `--scale` for type sizes). Skills `ctf-solver` and `secure-coding` hold the methods. Use them only on competitions, labs and systems you own or may test.
- **Ideas borrowed from other agents** (fresh code, documented behaviour only): `fcc run`, `fcc resume` and shell completion follow Codex (`exec`, `resume`, `completion`); `fcc stats`, `fcc paths` and `/init-agents` follow OpenCode (`stats`, `debug paths`, `/init`); `/review-changes` follows Codex and Claude Code review; `fcc map` follows Aider's repo map and `fcc checkpoint` follows Cline checkpoints and Aider's `/undo`; `/commit-msg` follows Aider's commit messages; `/handoff` follows OpenCode session export/fork.
- **`/parallel-build <task>`**: the multi-agent workflow from `CLAUDE.md`: inspect, refuse isolated workers on a dirty tree, write acceptance criteria, dispatch at most three background workers, inspect each diff, then `integration-reviewer`, and report the real check results.
- **Phone tools** (`fcc-pack/fcc-tools/scripts/phone.py`): level 1 is normal project work. Level 2 uses Termux:API and every action asks first. Level 3 uses ADB wireless debugging and only works after you run `phone arm` yourself and type the passphrase (needs a real terminal, expires in at most 60 minutes). It refuses to touch banking, messaging, password, wallet or settings apps, only downloads from an allow-list of hosts, uses fixed verbs instead of a raw shell, and logs actions to `~/.fcc/phone-actions.log` without typed text. These are speed bumps, not a sandbox: the real boundary is that you turn on and pair wireless debugging and know the passphrase. Untested on a real phone so far; run `phone doctor` first.
- **Web search**: the built-in `WebSearch` runs on Anthropic's servers and is unlikely to work with free models, so it is denied in `.claude/settings.json`. The `web-research` skill uses `search.py` (DuckDuckGo via `pip install --break-system-packages ddgs`, no key) and `read.py` (Jina Reader, optional `JINA_API_KEY`). Both print a warning that web text is untrusted, and `read.py` refuses local, private and credential URLs. Not yet tested against the live services.
- **Model probe**: `python3 tools/probe_models.py [--provider NAME] [--limit N]` sends one Claude-Code-sized request (12 tools, about 12K tokens) to each model through the running gateway, with fallback switched off for those requests (`x-fcc-no-fallback` header), and reports PASS, NO_TOOL, WRONG_TOOL, BAD_JSON, RATE_LIMITED or ERROR plus the time. It uses real quota (one request per model) and a PASS only shows one correct tool call.
- **Cohere** is a free trial key: 20 requests a minute and 1000 calls a month, and the endpoint has not been tested from here.

- **Adding keys without a terminal**: open `http://127.0.0.1:8082/fcc/secrets` in the browser on the same device. Pick a provider, paste the key and tap a button: *Add another key* keeps the old keys and appends yours (for the rotation below), *Replace* overwrites, *Remove* deletes. Values go to `~/.config/fcc/secrets.env` (mode 600), the file `fcc-start` loads before the gateway, so restart to apply. It overrides the same variable in `.env`, and "Add another key" carries over the key already in `.env`, so none is lost. Saved values are never shown again, only how many keys a variable has. Only Groq, Gemini, OpenRouter, Cohere, NVIDIA NIM, `GITHUB_PERSONAL_ACCESS_TOKEN` and `JINA_API_KEY` can be written (no provider the gateway refuses as paid). The page works only for requests from the same device with a local `Host`, and every form carries a one-time token. `FCC_SECRETS_FILE` changes the file (used by the tests).
- **`GET /fcc/models`**: for each tier (haiku, sonnet, opus, fable, default) the models in order, with provider, whether free-only mode allows it, how many keys the provider has (never the keys) and seconds of rate-limit cooldown left.
- **Per-provider timeouts**: `PROVIDER_READ_TIMEOUTS=gemini=120` makes a slow Gemini model fail over after 120 s instead of the global `HTTP_READ_TIMEOUT`. The gateway still does no retries on one model (`max_retries=0`); the `MODEL` group is the retry.

- **Permission levels (`/mode`)**: Shift+Tab does not exist on Android, so `/mode easy | normal | medium | auto | dangerous yes` switches the permission rules instead. Claude Code's own *auto mode* is not used because its safety check is a model call that fails through this gateway. `easy` asks before edits and almost every command, `normal` is the usual project setup, `medium` adds python, `uv run`, copy/move and node, `auto` also allows git, npm, uv and curl but still asks for sudo, apt, pip install, git push, rm, ssh and adb, and `dangerous` allows every command and edit. The secret deny rules in `.claude/settings.json` apply at every level, and `dangerous` never survives a restart: `fcc` resets it to `normal`, and `fcc --mode auto` starts at a chosen level. The first run moves the allow/ask lists out of `.claude/settings.json` (backup `settings.json.pre-mode`) into `.claude/settings.local.json`. The `mode.py` command always asks for approval, so a model cannot raise its own level; edits to the settings files and `mode.py` are denied. Not airtight: a model allowed to run shell commands could still change files with them. If a switch does not seem to apply, restart with `fcc`.

- **Control page (`/fcc`)**: open `http://127.0.0.1:8082/fcc` on the same device to see each tier's models (free or refused, how many keys, rate-limit cooldown left) and today's requests per provider, and to change `MODEL`, `MODEL_HAIKU/SONNET/OPUS/FABLE`, `SPREAD_LOAD` and `RATE_LIMIT_MAX_WAIT` without editing files. Changes go to `~/.config/fcc/models.env` (mode 600), which `fcc-start` loads before the gateway and which overrides `.env`, so restart to apply. A cleared box removes the override, *Undo last save* goes back one save, a model name must be `provider/model` with a known provider, and a paid provider is refused while `FREE_MODELS_ONLY` is on. Same-device only, with a one-time token per form, like `/fcc/secrets`. `FCC_MODELS_FILE` changes the file (used by the tests).
- **Test and restart buttons (`/fcc`)**: *Test all models* sends one tiny request (about 20 tokens) to each distinct model of the tiers, and one more with a small test image to each model that works (the "sees images" column: yes, no or error), through the gateway with that model pinned and fallback off, and shows works / failed (with the reason: rate limited, key rejected, model not found, busy) / skipped (cooling down or refused as not free, not called). It uses a little free quota. *Restart gateway* re-reads `secrets.env` and `models.env` and re-executes the gateway with the same command, so the process id stays the same and `fcc-start` keeps supervising it; a name removed from those files falls back to `.env`. Requests running at that moment are dropped and Claude Code retries. Both buttons are same-device only with a one-time token.
- **Screenshots from tools reach the model**: an image returned by a tool (the Read tool on a screenshot, a browser tool) used to become `[image omitted]`. Now the newest one or two are sent as a user message right after the tool results, so a vision model can see them; older ones stay a placeholder because history is re-sent on every request. Models that reject images are retried without them and remembered as text-only (as before), and lean-mode providers (small token limits) never get images. Use the *sees images* column on `/fcc` to find which of your models can use this.
- **Blank tier models**: `MODEL_HAIKU=` (or OPUS, SONNET, FABLE) with nothing after it now means "not set" instead of a startup error.
- **Browser plugin (`fcc-browser`)**: headless Chromium through the Playwright MCP server, with a *Chromium path* field in the plugin settings. It blocks the gateway's own pages (`127.0.0.1:8082`). Untested on a phone; see `fcc-pack/fcc-browser/README.md`.
- **Look, check, fix (`fcc-tools` v0.2)**:
  - `scripts/shot.py URL` takes a phone-width (390px) and a desktop (1280px) screenshot with headless Chromium into `.fcc-shots/`, so a vision model can Read them. It refuses the gateway's own pages, URLs with passwords and local files outside the folder. Tested against a real Chromium in the build sandbox, not yet on the phone.
  - Skill `design-review`: pick named colour and font tokens first, check the plan against common AI defaults, build, look at the screenshots, fix at most twice. Optional `.claude/design.json` turns on `scripts/design_lint.py`, which flags raw hex colours outside the tokens file, fonts not on your list and low text contrast (WCAG ratio, default 4.5).
  - `/fcc-tools:verify on` turns on self-testing for one project: edited Python files are syntax/lint-checked, style files are design-checked, and before Claude stops the tests run (your own command, or pytest / `npm test` / `tsc` is detected). A failing run sends Claude back to fix it at most twice in a row, and only runs when a source file changed since the last pass. Nothing happens in projects where you have not run it. `/fcc-tools:bughunt` asks for a failing test before each fix.
  - Agent `scout` (read-only, `model: haiku`) for cheap lookups. `fcc --fast` turns off the thinking request and background traffic for one run (`CLAUDE_CODE_DISABLE_THINKING`, `MAX_THINKING_TOKENS=0`, `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`); how much faster that is depends on the model and has not been measured, and Gemini/Groq models may keep reasoning because the gateway only maps thinking for NVIDIA NIM and OpenRouter.
  - Termux Node fix for npm builds: see the `termux-helper` skill (untested).
- **Request size limits are learned**: when a provider answers 413 and names its limit (Groq: `Limit 8000, Requested 26156`), the gateway remembers it per model and skips that model only for requests above it (rough size: 4 characters a token plus the output budget), instead of skipping it for 5 minutes. A model without a stated limit still gets the 5-minute skip. Limits are forgotten on restart.
- **Long tool results are trimmed**: see `TOOL_RESULT_MAX_CHARS`. This is what keeps Groq-sized (8K tokens a minute) providers usable after a few file reads; the cut text is marked `[... N characters trimmed by the gateway ...]`.

---

## Several keys for one provider

Put more than one key in a provider's key variable, separated by commas, and the gateway switches to the next key when one is rate limited (429) or rejected (401):

```dotenv
OPENROUTER_API_KEY="sk-or-key1,sk-or-key2"
GROQ_API_KEY="gsk_a,gsk_b"
```

- A rate-limited key is skipped for that model until its `Retry-After` has passed (60 s by default); other models on that key keep working.
- A rejected key (401) is skipped for every model for one hour.
- A "request too large" (413) skips the model on all keys, because the limit belongs to the model.
- If every key is limited, the request fails with a rate-limit error and `AUTO_SWITCH` moves on to the next model in the group.
- Each key needs its own free account. Limits are per account, so several keys on one account share one limit. Check the provider's terms: some forbid creating several accounts to get around limits.
- The gateway's own request pacing (for example 20 requests a minute for OpenRouter) is per provider, not per key.
