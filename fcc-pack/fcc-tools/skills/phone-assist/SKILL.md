---
name: phone-assist
description: Use when the user asks Claude to do something on their phone (open an app, list or fetch files, notify, copy to clipboard, or control the screen). Explains the three levels and the guarded phone tool.
---

# Phone assist

Use only `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/phone.py <verb>`. Never run raw `adb`,
`am`, `pm`, `su` or `input` yourself, and never try to read or bypass the arm file.

Levels:
1. Project: normal file and command work in the project folder. No phone tool needed.
2. Phone-assist (Termux:API, each action asks first): `status`, `files`, `notify`,
   `open`, `clip`, `fetch` (allow-listed hosts only).
3. Device control (ADB, needs the owner to run `phone arm` with the passphrase on their own
   keyboard): `screen`, `shot`, `tap`, `swipe`, `text`, `key`, `apps`, `launch`, `install`.

Rules:
- If a verb says "not armed", stop and tell the user to run `phone arm` themselves. Do not retry.
- If it refuses because a banking, messaging or settings app is in front, stop and say so.
- Never type passwords, codes or card numbers. Never `install` unless the user named the app.
- Run `phone doctor` first when anything fails and report its output as is.
- Say what you will do before each device action, one line.
