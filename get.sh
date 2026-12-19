#!/usr/bin/env bash
# get.sh: one command that checks what Free Claude Code needs, installs what is missing
# (after asking), downloads the project and sets it up.
#
#   curl -fsSL https://raw.githubusercontent.com/MRCube-code/fcc/main/get.sh | bash
#
# Options (after `bash -s --` when piped):
#   --check      only list what is needed and what is missing; changes nothing
#   -y, --yes    do not ask before installing missing programs
#   --dir PATH   where to put the project (default ~/fcc, or $FCC_DIR)
#
# What it may install: git and curl (apt-get on Debian/Ubuntu, brew on macOS), uv
# (https://astral.sh/uv), and Claude Code (https://claude.ai/install.sh). Python 3.14
# comes from uv and is downloaded by `uv sync` into uv's own folder. Nothing is paid
# for and no account is needed; the free API keys are pasted later in the browser.
set -eu

REPO_URL="${FCC_REPO:-https://github.com/MRCube-code/fcc.git}"
DIR="${FCC_DIR:-$HOME/fcc}"
YES="${FCC_YES:-}"
CHECK=""

while [ $# -gt 0 ]; do
    case "$1" in
        --check) CHECK=1 ;;
        -y | --yes) YES=1 ;;
        --dir)
            [ $# -ge 2 ] || { echo "--dir needs a folder" >&2; exit 2; }
            DIR="$2"
            shift
            ;;
        -h | --help)
            sed -n '2,15p' "$0" 2>/dev/null | sed 's/^# \{0,1\}//'
            exit 0
            ;;
        *) echo "Unknown option: $1 (try --help)" >&2; exit 2 ;;
    esac
    shift
done

have() { command -v "$1" >/dev/null 2>&1; }
say() { printf '%s\n' "$*"; }

# Programs installed below land here; make this run see them.
export PATH="$HOME/.local/bin:$PATH"

case "$(uname -s 2>/dev/null)" in
    MINGW* | MSYS* | CYGWIN*)
        say "This is the Linux/macOS installer. On Windows, in the VS Code terminal:" >&2
        say "  1. winget install --id=astral-sh.uv -e    and    winget install Anthropic.ClaudeCode" >&2
        say "  2. git clone https://github.com/MRCube-code/fcc.git" >&2
        say "  3. cd fcc   then   install.cmd   then open a new terminal and type  fcc" >&2
        say "(No WSL needed; see the README section 'Windows'.)" >&2
        exit 1
        ;;
esac
if [ -n "${TERMUX_VERSION:-}" ] && [ ! -f "${FCC_DEBIAN_FILE:-/etc/debian_version}" ]; then
    say "This looks like Termux itself. Free Claude Code runs inside Debian in Termux:" >&2
    say "    pkg install proot-distro" >&2
    say "    proot-distro install debian" >&2
    say "    proot-distro login debian" >&2
    say "Then run this command again inside Debian." >&2
    exit 1
fi

SUDO=""
if [ "$(id -u)" != "0" ] && have sudo; then SUDO="sudo"; fi
PM=""
if have apt-get; then PM="apt"; elif have brew; then PM="brew"; fi

missing=""
row() { # name, state, note
    printf '  %-12s %-9s %s\n' "$1" "$2" "$3"
}
need() { # name, command, what it is for
    if have "$2"; then
        row "$1" "ok" "$(command -v "$2")"
    else
        row "$1" "MISSING" "$3"
        missing="$missing $1"
    fi
}

say "Free Claude Code needs:"
need git git "to download and update the project"
need curl curl "to download the installers and talk to the gateway"
need uv uv "runs the gateway and installs Python 3.14 by itself"
need claude claude "Claude Code, the coding agent"
if have python3; then
    row python3 "info" "$(python3 --version 2>&1); not used, uv brings Python 3.14"
else
    row python3 "info" "not needed, uv brings Python 3.14"
fi
if have node; then
    row node "optional" "$(node --version 2>&1) (only for the browser plugin)"
else
    row node "optional" "not installed (only the browser plugin needs it)"
fi
if have fzf; then row fzf "optional" "installed (claude-pick)"; else row fzf "optional" "not installed (only claude-pick needs it)"; fi
say "  Also: Linux (Debian/Ubuntu, 4 GB RAM) or macOS, an internet connection, and one"
say "  free API key from Groq, OpenRouter or Google AI Studio (pasted later in the browser)."

if [ -n "$CHECK" ]; then
    if [ -n "$missing" ]; then
        say ""
        say "Missing:$missing. Run this without --check to install them."
        exit 1
    fi
    say ""
    say "Everything needed is installed."
    exit 0
fi

ask() {
    [ -n "$YES" ] && return 0
    if [ -r /dev/tty ] && : </dev/tty 2>/dev/null; then
        printf '%s [Y/n] ' "$1" >/dev/tty
        read -r answer </dev/tty || answer=n
        case "$answer" in "" | y | Y | yes | YES) return 0 ;; *) return 1 ;; esac
    fi
    say "Cannot ask here. Run again with --yes to allow the installs." >&2
    return 1
}

if [ -n "$missing" ]; then
    say ""
    say "Missing:$missing"
    say "These will be installed: git/curl with the system package manager, uv and"
    say "Claude Code with their official installers, each into your home folder."
    ask "Install them now?" || { say "Nothing was changed."; exit 1; }
fi

pkgs=""
have git || pkgs="$pkgs git"
have curl || pkgs="$pkgs curl ca-certificates"
if [ -n "$pkgs" ]; then
    case "$PM" in
        apt)
            [ "$(id -u)" = "0" ] || [ -n "$SUDO" ] || {
                say "Need root to install$pkgs. Run as root, or: apt-get install$pkgs" >&2
                exit 1
            }
            $SUDO apt-get update -qq
            # shellcheck disable=SC2086
            $SUDO apt-get install -y $pkgs
            ;;
        brew)
            # shellcheck disable=SC2086
            brew install $pkgs
            ;;
        *)
            say "Install$pkgs with your package manager, then run this again." >&2
            exit 1
            ;;
    esac
fi

if ! have uv; then
    say "Installing uv..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
fi
have uv || { say "uv did not install. See https://docs.astral.sh/uv/" >&2; exit 1; }

if ! have claude; then
    say "Installing Claude Code..."
    curl -fsSL https://claude.ai/install.sh | bash
fi
if ! have claude; then
    say "Claude Code did not install. Options: https://code.claude.com/docs/en/setup" >&2
    say "(npm install -g @anthropic-ai/claude-code needs Node.js 18 or newer.)" >&2
    exit 1
fi

if [ -d "$DIR/.git" ]; then
    if [ -z "$(git -C "$DIR" status --porcelain 2>/dev/null)" ]; then
        say "Updating $DIR..."
        git -C "$DIR" pull --ff-only || say "Could not update; continuing with what is there."
    else
        say "$DIR has changes of yours; leaving the files exactly as they are."
    fi
elif [ -e "$DIR" ] && [ -n "$(ls -A "$DIR" 2>/dev/null)" ]; then
    say "$DIR exists and is not an empty git checkout. Use --dir OTHER_FOLDER." >&2
    exit 1
else
    say "Downloading to $DIR..."
    git clone --depth 1 "$REPO_URL" "$DIR"
fi

cd "$DIR"
./install.sh
say ""
say 'Last step: open a NEW terminal (or run:  exec $SHELL ) and type   fcc'
