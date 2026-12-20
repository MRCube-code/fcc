---
description: Review uncommitted changes, a commit or a branch for real defects, without editing anything
argument-hint: [commit | branch | blank for uncommitted changes]
allowed-tools: Bash(git diff:*), Bash(git status:*), Bash(git log:*), Bash(git show:*), Read, Grep, Glob
---

Review code changes read-only. Do not edit, stage, commit or stash anything.

Target: `$ARGUMENTS`. If blank, review the uncommitted changes (`git status --short`, `git diff`, `git diff --staged`).
If it names a commit, use `git show <commit>`. If it names a branch, use `git diff <default-branch>...<branch>`.

For each changed file read enough surrounding code to judge the change. Report only defects you can
point to: wrong behaviour on an edge case, missing error handling, broken call sites, security problems
(secrets, injection, unsafe paths), missing or wrong tests. Skip style opinions.

Format: one line per finding: `file:line | high/med/low | what is wrong | how to fix`.
Then one line: what you checked and what you could not check. If you found nothing, say so plainly.
