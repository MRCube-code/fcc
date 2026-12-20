---
description: Work a CTF challenge (competition or lab you may attack): triage the files, pick the category, solve step by step
argument-hint: <challenge file or description>
---

Only work on challenges from a CTF competition, a training lab or a system the user owns. If the target is
something else, stop and say so.

Challenge: $ARGUMENTS

1. Triage every provided file first: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/ctf_triage.py" <files>`.
   It reports the real file type, data hidden after the end of a file, embedded files, strings and flag-shaped text
   (also inside base64, hex, rot13 and reversed layers). Never run an unknown binary outside a sandbox.
2. Decide the category from the evidence (web, crypto, forensics, reversing, pwn, misc, OSINT) and say why.
3. Use the `ctf-solver` skill for the method of that category. Work in small steps and write down each
   hypothesis and what you tried, so dead ends are not repeated.
4. Check candidate flags against the stated flag format. Report the flag with the exact steps that produced it,
   so the user learns the technique. If you are stuck, say what you tried and give the next three ideas.
