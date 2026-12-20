---
description: Inspect this repo and write a short AGENTS.md / CLAUDE.md (commands, layout, conventions)
argument-hint: [extra notes to include]
---

Create project instructions for coding agents, based only on what you can verify in this repository.

1. Inspect first: file layout, package manifests, CI files, existing README, existing `AGENTS.md` / `CLAUDE.md`.
   If one exists, improve it in place and keep the user's own rules; never delete them.
2. Find the real commands (install, run, test, lint, build) from manifests and CI. Run the cheap ones
   (`--help`, `--version`, a test dry run) to confirm they work. Do not list a command you did not confirm.
3. Write `AGENTS.md` (and make `CLAUDE.md` identical, or a one-line pointer to it) with: what the project
   is in two lines, directory map, exact commands, code conventions seen in the code, things not to touch
   (generated files, secrets, `.env`), and how to verify a change.
4. Keep it under 80 lines. No filler, no guesses. Mark anything uncertain as "unverified".

Extra notes from the user: $ARGUMENTS
