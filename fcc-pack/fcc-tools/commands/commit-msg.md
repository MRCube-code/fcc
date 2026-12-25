---
description: Write a good commit message for the staged (or all) changes, without committing
argument-hint: [extra context]
allowed-tools: Bash(git diff:*), Bash(git status:*), Bash(git log:*)
---

Look at `git status --short`, `git diff --staged` (if nothing is staged, `git diff`) and `git log --oneline -5`
to copy the repository's message style. Write ONE commit message: an imperative subject of at most 72 characters,
a blank line, then a short body explaining WHY (not a file list). Mention breaking changes and tests run.
Do not run `git commit`, `git add` or anything that changes the repo; print the message so the user can use it.
Warn if the diff contains something that looks like a secret or an unrelated change that should be a separate commit.

Extra context: $ARGUMENTS
