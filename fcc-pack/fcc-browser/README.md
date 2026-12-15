# fcc-browser

Gives the model a headless browser through the Playwright MCP server (`@playwright/mcp`).

**Not tested on a phone yet.** Chromium inside Debian (proot) on Android often fails to start. If the
tools show up but every page errors, check the browser alone first:
`chromium --headless --no-sandbox --dump-dom https://example.com`.

## Setup
1. In Debian: `apt install chromium` (needs your approval, it is a system package) and note the path
   (`which chromium`).
2. In Claude Code: `/plugin`, install `fcc-browser` from the `fcc-local` marketplace, and paste the path
   into the **Chromium path** field.
3. Restart Claude Code. The tools are named `mcp__plugin_fcc-browser_browser__*`.

## Notes
- It runs headless with a throw-away profile (`--isolated`), so no sign-ins are kept.
- `--no-sandbox` is needed because proot runs as root. Only let it open sites you trust.
- The gateway's own pages (`127.0.0.1:8082`, `localhost:8082`) are blocked so the model cannot drive
  `/fcc/secrets`. Playwright says this list is not a hard security boundary (redirects are not covered).
- `@latest` means npx fetches the newest version when it starts. Pin a version in `plugin.json` if you prefer.
- Free tier note: plain page reading is also covered by `tools/read.py` and `tools/search.py` and needs no browser.
