---
description: Update fcc to the newest version without reinstalling
argument-hint: "[--check | --force | --undo]"
allowed-tools: Bash(uv run:*)
---

The fcc updater already ran; this is its output:

!`uv run --no-project python "${CLAUDE_PLUGIN_ROOT}/../../fcc_update.py" $ARGUMENTS 2>&1 || true`

Repeat that output to the user in plain words. Do not run anything else, and never add
`--force` yourself: it replaces files the user edited.
