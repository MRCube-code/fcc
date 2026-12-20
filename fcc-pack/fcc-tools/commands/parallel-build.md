---
description: Plan a task, then build it with up to three parallel workers and review the result
argument-hint: <task to build>
---

Run the multi-agent protocol from CLAUDE.md for this task: $ARGUMENTS

1. Inspect the repository first. Do not create folders or scaffolding before confirming they are needed.
2. Run `git status --short`. If the tree is dirty, or the baseline is not on the default branch, do NOT
   launch isolated workers: say what checkpoint or branch step is needed and wait. Never commit, stash,
   reset or discard the user's changes yourself.
3. Write short acceptance criteria and the shared API/type contracts.
4. Dispatch at most THREE workers in one turn, each with `run_in_background: true`, using only the roles
   the task needs: `backend-builder` (APIs/services), `frontend-builder` (UI), `test-engineer` (independent
   tests). Give each a narrow brief: files it owns, files it must not touch, definition of done, and ask
   it to commit and report its branch and commit SHA. No overlapping file ownership.
5. Wait for all workers. Inspect every worker diff before merging; merge only commits for this task.
   Do not say a worker's code is integrated until its commit is in the current branch.
6. Then run `integration-reviewer` on the combined tree. Re-run the project checks after any fix.
7. Report the real results of the checks (what ran, what passed, what failed). Never claim a check you did not run.

For a small or tightly coupled change, skip the workers and do it yourself.
