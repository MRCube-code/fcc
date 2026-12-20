---
description: Write HANDOFF.md so a fresh session (fcc resume / a new chat) can continue this work
argument-hint: [what the next session should do first]
---

Write `HANDOFF.md` in the project root for the next session. Facts only, from this conversation and the repo
(`git status --short`, `git log --oneline -5`):

- Goal, in two lines.
- Done: what is finished and how it was verified (commands and results).
- In progress: files half-edited, and what is left.
- Next steps, in order. The first one: $ARGUMENTS
- Decisions and constraints the user stated (so they are not asked again).
- Commands to run the tests and the app.
- Known problems and anything you did not verify.

Never put keys, tokens or passwords in it. If `HANDOFF.md` exists, update it instead of replacing the user's notes.
Tell the user the file path, and that `fcc continue` then "read HANDOFF.md" resumes the work.
