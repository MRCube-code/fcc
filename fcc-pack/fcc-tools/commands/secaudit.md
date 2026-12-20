---
description: Audit this project for leaked secrets and risky code patterns, then fix what is real
argument-hint: [folder]
---

Run the defensive audit on the user's own project: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/secaudit.py" ${ARGUMENTS:-.}`

Then for each finding open the code and decide: real problem or false alarm. Fix real ones in the smallest
safe way (for a leaked key: remove it from the file, tell the user to ROTATE it, since it stays in git history;
never print the key). Mark reviewed false alarms with `audit-ok` on that line. Re-run the audit and report the
before/after counts. For a site the user owns, `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/headers.py" <url>`
checks its response headers with one GET request.
