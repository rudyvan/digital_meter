#!/bin/bash
# Keeps one script of the application running inside its tmux pane:  run_forever.sh src.dm
# A script that stops is started again; one that keeps failing right away is retried less and less often.

source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
[ -n "${1:-}" ] || die "missing <python module>"
cd "$APP_DIR" || exit 1
PYTHON="$VENV_DIR/bin/python"
[ -x "$PYTHON" ] || PYTHON="python3"

delay=15
while true; do
    started=$(date +%s)
    "$PYTHON" -u -m "$1"
    code=$?
    ran=$(( $(date +%s) - started ))
    if [ "$code" -eq 0 ]; then
        delay=5                                         # stopped on request
    elif [ "$ran" -ge 60 ]; then
        delay=15                                        # ran for a while, an occasional problem
    else
        delay=$(( delay * 2 > 300 ? 300 : delay * 2 ))  # fails right at the start: 30s, 60s, ... 5 minutes
    fi
    echo "$(date '+%F %T') $1 stopped with exit code $code after ${ran}s, starting again in ${delay}s"
    sleep "$delay"
done
