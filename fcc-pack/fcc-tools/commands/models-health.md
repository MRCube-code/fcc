---
description: Test which configured free models answer right now (uses a few requests of free quota)
allowed-tools: Bash(uv run python tools/verify_models.py*)
---

From the free-claude-code project folder (`cd ~/free-claude-code`), run
`uv run python tools/verify_models.py` and report, per model, whether it answered,
how fast, and whether it handled a tool call. Each check spends free-tier requests:
say so before running and run it once. If a model failed, name the error in a few
words and the next model of its tier group (the `MODEL_*` lines of `.env`, read with
`grep '^MODEL' .env`; never open the rest of `.env`, it holds API keys).
