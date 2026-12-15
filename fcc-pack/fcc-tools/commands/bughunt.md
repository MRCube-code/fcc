---
description: Find and fix real bugs in this project on its own, proving each one with a failing test first
allowed-tools: Bash, Read, Grep, Glob, Edit, Write
argument-hint: [folder or feature to focus on]
---

Hunt for bugs in: $ARGUMENTS (the whole project if empty). Work like this and stop after 3 bugs fixed or
when you run out of real findings; never invent a bug to have something to report.

1. Run the project's tests and linter first. Note what already fails. Do not touch those unless asked.
2. If it is a web app: start it, then `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/shot.py <url>` and
   Read the PNGs. Look for broken layout at 390px, text you cannot read, empty states, console errors.
3. Read the code for edge cases: empty input, huge input, missing fields, timeouts, off-by-one,
   unhandled errors. Pick the likeliest real failure, not a style complaint.
4. For each suspected bug: write a test that fails because of it and run it to see it fail. If you cannot
   make a test fail, it is not a confirmed bug; say so and move on.
5. Fix the cause, run that test and then the whole suite. Keep the test.
6. Finish with a table: bug, file and line, test name, result. List suspected problems you could not
   prove under "not confirmed". Never weaken or delete an existing test to get green.
