---
description: Save, list, compare or restore undo points of the working tree (includes untracked files, never touches your branch)
argument-hint: save [message] | list | diff [name] | restore <name>
---

Run: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/checkpoint.py" $ARGUMENTS`

Make a checkpoint before any large or risky change (`save before refactor`). `restore` needs the user's explicit
go-ahead: show the user `diff` first, then run it with `--yes` only if they agree. It saves the current state first,
and never deletes files. Ignored files (`.env`, keys) are never captured.
