---
name: new-project
description: Set up a fresh project folder so Claude Code and /multi-agents can work in it safely, outside the gateway repo. Use when starting any new project or when parallel agents fail with "no commit" or "no base branch".
---

# New project folder

Never test projects or run parallel agents inside `~/free-claude-code`: a model once
overwrote `api/app.py` there. Use a separate folder:

1. `mkdir -p ~/projects/<name> && cd ~/projects/<name>`
2. `git init`, then `echo ".claude/worktrees/" > .gitignore`
3. Copy the gateway settings, which hold the gateway address and the permission rules:
   `cp -r ~/free-claude-code/.claude .`
4. Commit once, because worktrees branch from a commit:
   `git add -A && git -c user.name=Triobot -c user.email=triobot@localhost commit -m init`
5. Start `claude` from inside this folder. From another folder it cannot find the
   gateway and reports that the model does not exist.

Before dispatching workers run `git status --short`. Never commit, stash, reset or
discard the user's changes without being asked.
