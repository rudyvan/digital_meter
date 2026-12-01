#!/bin/bash
# Shared settings of the scripts in this folder. Not meant to be run on its own.

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SERVICE_NAME="digital-meter"
VENV_DIR="$APP_DIR/.venv"
# the python version to run on, "3.14" means the newest 3.14.x
PY_VERSION="${PY_VERSION:-$(cat "$APP_DIR/.python-version" 2>/dev/null || echo 3.14)}"

# tmux sessions to run, as "session:python module". The ev session is added once the charge controller exists.
SESSIONS="dm:src.dm"

# uv installs itself in ~/.local/bin, which is not on the PATH of cron or systemd
export PATH="$HOME/.local/bin:$PATH"

# DM_TMUX_SOCKET is only for trying the scripts out next to a running installation
if [ -n "${DM_TMUX_SOCKET:-}" ]; then
    tmux_cmd() { tmux -L "$DM_TMUX_SOCKET" "$@"; }
else
    tmux_cmd() { tmux "$@"; }
fi

say()  { printf '\n==> %s\n' "$*"; }
warn() { printf '\n!!  %s\n' "$*" >&2; }
die()  { printf '\n!!  %s\n' "$*" >&2; exit 1; }

# (re)build the python environment of the application from requirements.txt
python_env() {
    command -v uv >/dev/null 2>&1 || die "uv not found, run scripts/install.sh first"
    say "Python $PY_VERSION and the packages of requirements.txt"
    uv python install "$PY_VERSION"
    uv venv --quiet --allow-existing --python "$PY_VERSION" "$VENV_DIR"
    uv pip install --quiet --python "$VENV_DIR/bin/python" -r "$APP_DIR/requirements.txt"
    "$VENV_DIR/bin/python" --version
}
