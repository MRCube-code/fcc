---
description: Show today's requests and tokens used per free model, and what is left where known
allowed-tools: Bash(python3 *)
---

Run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/usage.py` and show its output unchanged.
Then add at most two lines: which provider is closest to its limit, and which
model in the same tier group could take over. Do not guess limits that the table
does not show; say "limit unknown" instead. Counts cover only this gateway.
