# Changes since fcc-public-9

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
