#!/usr/bin/env bash
# One-time setup: after this, typing `fcc` in any folder starts the gateway, the local
# pages and Claude Code together. Safe to run again. Needs no sudo and installs no system
# packages; it only writes inside this folder, ~/.local/bin/fcc and ~/.bashrc or ~/.zshrc (one line).
set -eu
REPO="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
cd "$REPO"

# Termux itself (not the Debian inside it) cannot run this: no Python 3.14 wheels there.
if [ -n "${TERMUX_VERSION:-}" ] && [ ! -f "${FCC_DEBIAN_FILE:-/etc/debian_version}" ]; then
    echo "This looks like Termux itself. Enter Debian first, then run this again:" >&2
    echo "    proot-distro login debian" >&2
    exit 1
fi

missing=""
for tool in uv claude curl git; do
    command -v "$tool" >/dev/null 2>&1 || missing="$missing $tool"
done
if [ -n "$missing" ]; then
    echo "Missing:$missing" >&2
    echo "uv:     curl -LsSf https://astral.sh/uv/install.sh | sh" >&2
    echo "claude: https://docs.claude.com/en/docs/claude-code/setup" >&2
    echo "curl/git: apt install curl git   (ask first; this changes the system)" >&2
    exit 1
fi

echo "1/4 Python packages (uv sync)..."
uv sync

echo "2/4 Settings file..."
if [ -f .env ]; then
    echo "    .env already exists, left alone."
else
    cp .env.example .env
    chmod 600 .env
    echo "    .env created. Add keys at http://127.0.0.1:8082/fcc/secrets after the first start,"
    echo "    or edit .env."
fi

echo "3/4 The fcc command..."
bin="$HOME/.local/bin"
mkdir -p "$bin"
target="$bin/fcc"
if [ -e "$target" ] && ! grep -q "$REPO/fcc-start" "$target" 2>/dev/null; then
    backup="$target.bak.$(date +%Y%m%d%H%M%S)"
    mv "$target" "$backup"
    echo "    the old $target was kept as $backup"
fi
printf '#!/usr/bin/env bash\nexec "%s/fcc-start" "$@"\n' "$REPO" >"$target"
chmod +x "$target" "$REPO/fcc-start"
line='export PATH="$HOME/.local/bin:$PATH"'
for rc in "$HOME/.bashrc" "$HOME/.zshrc"; do
    # macOS starts zsh by default and may have no ~/.zshrc yet, so create it for zsh users
    if [ "$rc" = "$HOME/.bashrc" ] || [ -f "$rc" ] || { [ "$rc" = "$HOME/.zshrc" ] && case "${SHELL:-}" in */zsh) true ;; *) false ;; esac; }; then
        grep -qxF "$line" "$rc" 2>/dev/null || printf '\n# added by free-claude-code install.sh\n%s\n' "$line" >>"$rc"
    fi
done

echo "4/4 Claude Code plugin (fcc-tools)..."
if claude plugin marketplace add "$REPO/fcc-pack" >/dev/null 2>&1; then
    echo "    marketplace added."
else
    echo "    marketplace already added or not available; continuing."
fi
if claude plugin install fcc-tools@fcc-local >/dev/null 2>&1; then
    echo "    fcc-tools installed."
else
    echo "    fcc-tools not installed now (already installed, or run it yourself:"
    echo "    claude plugin install fcc-tools@fcc-local)."
fi

echo
echo 'Done. Open a NEW terminal (or run:  exec $SHELL ) so it finds the new command, then type:  fcc'
echo "VS Code: open this folder in VS Code; the gateway starts by itself (allow automatic tasks once)."
