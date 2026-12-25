---
description: Show a compact outline of this repo (files, classes, functions) instead of reading everything
argument-hint: [folder] [--detail FILE]
---

Run: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/repomap.py" ${ARGUMENTS:-.} --max-tokens 2000`

One line per file, most-used files first. Use it before opening files in a large repo: pick the few files that matter,
then read only those. `--detail path/to/file.py` prints that file's full outline (methods and signatures). Free models
have small context windows, so prefer this to reading whole folders.
