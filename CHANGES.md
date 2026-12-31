# Changes since fcc-public-9

## fcc-public-24
- Changed: `fcc` now starts in lite mode with six core tools (Bash, Read, Edit, Write, Glob, Grep) and no MCP servers. Measured with Claude Code 2.1.358 and the plugin: about 13,900 to 4,800 tokens on the first request. `fcc --full` or `FCC_FULL=1` restores agents, `/parallel-build` and MCP tools.
- Changed: Groq and other lean providers may answer with up to 3,000 tokens (was 1,500) when the request is small, so file writes are less often cut off. Not tested against the real Groq limit.

## fcc-public-23
- Fixed: `/checkpoint` restore did not bring back a tracked file that `.gitignore` also matched.
- Fixed: restore listed new files with spaces or accented names in broken pieces.
- Fixed: auto-verify blocked Claude when pytest found no tests, and did nothing after Claude moved into a subfolder.
- Fixed: the design check passed an unreadable light theme when the file also had a dark theme.
- Fixed: the header check treated a cookie named like `secure_id` as having the Secure flag.
- Added: the security audit now finds NVIDIA and Hugging Face keys.
- Fixed: the publish script missed a token written as `export NAME=...`.
- Verified in the sandbox: each bug reproduced first; ruff format and check; `tests/tools` (381 passed). Not run: `tests/api`, `ty check`, anything on a phone.

## fcc-public-22
- Fixed: a chain that named a provider without a key (for example the default Gemini, OpenRouter, Groq chain with only a Groq key) failed with "GEMINI_API_KEY is not set" instead of using the model you do have a key for. A keyless fallback could also break a reply mid-stream.
- Fixed: "Test all models" said a model sees images when it only wrote a word containing "red" (rendered, referred, colored). No text now shows as "?".
- Fixed: `tools/verify_models.py` could pass a broken model because a fallback answered for it.
- Fixed: `tools/probe_models.py` ignored a custom `PROXY_AUTH_TOKEN` from `.env`.
- Fixed: `export NAME=...` lines in `secrets.env` showed as "not set" on the keys page and could not be removed there.
- Verified in the sandbox: ruff format and check, `tests/tools` (373 passed). Not run: `tests/api`, `ty check`, a live gateway.

## fcc-public-21
- `/update` and `fcc update`: update in place from GitHub, with backups and `--undo`. fcc checks every 12 hours and only tells you.
- `/model` rows showing `auto` / `Custom Sonnet model` are fixed for fcc sessions (leftover `ANTHROPIC_DEFAULT_*_MODEL=auto` from another tool).
- Claude Code no longer assumes a 1M-token window for the four tier models.
- Fixed: `PROXY_AUTH_TOKEN` with `export` or a trailing comment in `.env` broke `fcc-start`.
- Fixed: a screenshot returned by a tool was token-counted as its base64 text.
- Fixed: restarting could kill another project's `uvicorn server:app` on a different port.

Everything below is in this version. Verified in the sandbox: ruff format and check, `tests/tools` (355 passed), parser and converter tests in an isolated harness. Not run here: `tests/api`, `ty check`, anything on a phone, Windows or macOS.

## Launcher and CLI
- `/model` lists the gateway's real models: `CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY=1` is set by `fcc-start`, `fcc_launcher.py` and `.vscode/settings.json`.
- `fcc run|resume|continue|stats|models|paths|completion|map|checkpoint` (`fcc_cli.py`).
- `fcc_home.py`: copies plugin agents and commands to `~/.claude` (short names), writes runtime settings and passes `--settings` and `--plugin-dir`. Never overwrites files you wrote.
- Faster cold start (1.58 s to 0.48 s with a stub gateway), usage stats written in batches.

## Plugin fcc-tools
- Commands: parallel-build, review-changes, init-agents, handoff, ctf, secaudit, palette, fix-bug, test-gen, explain-code, map, checkpoint, commit-msg.
- Skills: ctf-solver, secure-coding.
- Scripts (Python 3.9+, stdlib only): ctf_triage, palette, secaudit, headers, repomap (0.86 s to 0.39 s), checkpoint (git snapshots under `refs/fcc/checkpoints`), verify (pytest detection), publish (wider secret patterns and blocked file names).

## Bug fixes
- Tool results: text in the same user turn is sent after the tool messages, not between the tool calls and their results.
- Control tokens like `<|x|>` split across stream chunks no longer leak; a lone `<` is held until the next chunk.
- A text-parsed tool call no longer adds a blank text block.
- 14 earlier fixes: palette, shot, read, ctf_triage, mode.py, statusline, verify, publish, sync, `.env` parsing, Python 3.9 syntax in scripts, and more.

## Known and left alone
- Junk text between a text-style tool call's name and its parameters can parse differently depending on chunking. An existing test expects text between parameters to be kept, so I did not change it.
- Dead code: only 4 unused methods found, nothing large to delete. `messaging/` and `cli/` (bots) are optional and still present.
