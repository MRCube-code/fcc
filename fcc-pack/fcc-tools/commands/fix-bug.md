---
description: Fix a bug the disciplined way: reproduce, find the root cause, fix, prove with a test
argument-hint: <what goes wrong, error text, or failing test>
---

Bug: $ARGUMENTS

1. Reproduce it first with a command or a failing test, and show the actual output. If you cannot reproduce it, say so
   and ask for what is missing instead of guessing.
2. Find the root cause: read the code path, check recent changes with `git log -p -5 -- <file>`, add temporary prints
   only if needed and remove them afterwards. Name the cause in one sentence.
3. Write the failing test (or keep the reproduction) before changing code. Fix the cause, not the symptom, with the
   smallest change. Do not refactor unrelated code.
4. Run the new test and the existing suite. Report the real results. List related places that may have the same bug.
