---
description: Check which phone features work (Termux:API, ADB link, arm state) without changing anything
allowed-tools: Bash(python3 *)
---

Run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/phone.py doctor` and show its output unchanged.
Then list, in at most four lines, which level (phone-assist, device control) is usable now
and the single next step to enable the next one. Do not run `arm`, `connect` or `setpin`.
