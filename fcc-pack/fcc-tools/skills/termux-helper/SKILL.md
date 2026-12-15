---
name: termux-helper
description: Facts about running this setup on a phone (Debian under Termux): paths, copying files, restarting the gateway, Python version limits. Use for any file transfer, path, port or command problem on the phone.
---

# Debian under Termux

- Two shells exist. The Termux prompt looks like `~ $`; Debian looks like
  `root@localhost:~#`. They have separate home folders. `proot-distro login debian`
  enters Debian.
- From Debian the phone's storage is `/sdcard` (Downloads: `/sdcard/Download`), and
  Termux's own home is `/data/data/com.termux/files/home`.
- To hand a file to the user, copy it to `/sdcard/Download/`. If that is refused, copy
  it to Termux's home and tell the user to run `cp ~/file ~/storage/downloads/` in
  Termux.
- Long pasted commands get mangled in the terminal. Give short commands, one per block.
- The gateway listens on 127.0.0.1:8082. "address already in use" means an older copy
  still runs: stop it with Ctrl+C in its session or `pkill -f "uvicorn server:app"`.
- Standalone scripts (outside the project's Python 3.14) must avoid 3.14-only syntax
  such as `except A, B:` without parentheses; Debian's `python3` may be older.
- The phone sleeps: long jobs stop when Termux is closed or the screen locks for
  long. Say so rather than assuming a job finished.

## Node projects (npm run build fails with a rollup / "android" error)

Termux's Node reports its platform as `android`, so tools that ship per-platform binaries
(rollup, esbuild, swc) often cannot load inside Debian. Check with `node -p process.platform`.
Two fixes, neither tested on this phone yet; try the first:

1. Use Debian's own Node, which reports `linux`: `apt install nodejs npm`, then delete
   `node_modules` and `package-lock.json` and run `npm install` again. If `which node` still points
   at `/data/data/com.termux/...`, put `/usr/bin` first in PATH for the shell.
2. Keep Termux's Node and make rollup use its WebAssembly build: in the project's `package.json`
   add `"overrides": { "rollup": "npm:@rollup/wasm-node" }`, then reinstall. Slower, but no
   native binary is needed. This changes the project's dependencies, so tell the user first.

Run npm from the folder that holds `package.json`; "ENOENT package.json" means the wrong folder.
