---
name: secure-coding
description: Use when writing or reviewing code that handles input, files, auth, secrets, shell commands, web pages or network calls: a short checklist of the mistakes that cause vulnerabilities, plus the project audit script.
---

# Secure coding checklist

Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/secaudit.py" .` before finishing work that touches any of these.

- **Input**: validate type, length and allowed characters at the boundary; reject, do not "clean up".
- **Injection**: no string-built SQL (use parameters); no `shell=True` or `os.system` with user data (pass an argument
  list); no `eval`/`exec` of text; templates escape by default.
- **Web output**: set text with `textContent`, not `innerHTML`; set a Content-Security-Policy, `X-Content-Type-Options`,
  frame protection, and cookie flags `HttpOnly; Secure; SameSite`. Check a live page with `scripts/headers.py URL`.
- **Auth**: hash passwords with argon2/bcrypt/scrypt (never md5/sha1); compare secrets with `hmac.compare_digest`;
  check authorisation on every request on the server, not only in the UI; rotate sessions at login.
- **Files and paths**: resolve the path and confirm it stays inside the allowed folder; never trust file names or types
  from users; create secret files with mode 600.
- **Secrets**: never in code, logs, URLs, errors or git. Read them from the environment or a 600 file. If one leaked,
  rotate it: deleting it from the latest commit is not enough.
- **Network**: keep TLS verification on; set timeouts; bind local services to 127.0.0.1; do not fetch user-given URLs
  without blocking private addresses (SSRF).
- **Dependencies**: pin versions, prefer well-known packages, and run the ecosystem's audit (`pip-audit`, `npm audit`).
- **Errors**: log the detail, show the user a generic message.
