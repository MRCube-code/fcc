---
description: Turn self-testing on or off for this project (runs the tests before Claude stops)
allowed-tools: Bash(python3 *)
argument-hint: on | off | status
---

Run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/verify.py $ARGUMENTS` (use `status` if no argument was given)
and show its output unchanged.

If it says no test command was found, tell the user in one line that they can set one with
`/verify on <command>`, for example `/verify on python3 -m pytest -x -q`. Do not guess a command.
When on: after each edit to a Python file it is syntax- and lint-checked, style files are checked
against `.claude/design.json` if present, and before Claude stops the tests run. Failing tests send
Claude back to fix them, at most twice in a row.
