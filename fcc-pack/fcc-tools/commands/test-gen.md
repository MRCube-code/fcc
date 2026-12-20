---
description: Write tests for a file or function, including edge cases, and run them
argument-hint: <file or function>
---

Target: $ARGUMENTS

1. Read the target and the project's existing tests to copy their framework, naming and fixtures. Find the test
   command from the manifest or CI, and confirm it runs before adding anything.
2. List the behaviours: normal use, empty and huge input, wrong types, boundaries, error paths, and anything that
   touches time, files or the network (use fakes). Write one focused test per behaviour.
3. Run the tests. A test that passes on the first run may test nothing: break the code on purpose once and confirm the
   test fails, then restore it. Report which tests exist, which edge cases they cover, and any real bug they found.
