---
name: publish-github
description: Use when the user asks to put a project folder on GitHub, create a repo and push, or publish code. One command does it; do not hand-write API calls or read tokens.
---

# Publish a folder to GitHub

Run one command, from anywhere:

`python3 ${CLAUDE_PLUGIN_ROOT}/scripts/publish.py NAME --dir FOLDER [--public] [--description "text"]`

- The repository is private unless the user asked for public. Pass `--public` only when they did.
- It reads the token itself (`GITHUB_PERSONAL_ACCESS_TOKEN` from the environment or the secrets
  page). Do not read, print or look for the token, do not read `.git/config` or `~/.config/fcc`,
  and do not call the GitHub API yourself.
- It refuses to publish secret-looking files or key-like text. If it refuses, tell the user which
  files, and offer to add them to `.gitignore`; do not work around it.
- If it says there is no token, tell the user to open `http://127.0.0.1:8082/fcc/secrets` and add
  one. Do not ask them to paste it into the chat.
- Report the one line it prints (URL, visibility, files, commit). Do not recap the steps.
