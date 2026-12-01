#!/bin/bash
# Starts or stops the tmux sessions of the application:  sessions.sh start | stop | status
# systemd calls this at boot (see digital-meter.service), it is safe to call by hand as well.
# Look at the application with:  tmux a -t dm   (and  tmux a -t log  for the log)

source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
export LANG="${LANG:-C.UTF-8}"      # systemd starts us without a language setting, the screens need UTF-8
cd "$APP_DIR" || exit 1

case "${1:-}" in
    start)
        for entry in $SESSIONS; do
            session="${entry%%:*}"; script="${entry#*:}"
            # the session may exist already (console login attaches to it), then only the program is restarted
            tmux_cmd has-session -t "=$session" 2>/dev/null || tmux_cmd new-session -d -s "$session" -c "$APP_DIR"
            tmux_cmd respawn-pane -k -t "=$session:" "'$APP_DIR/scripts/run_forever.sh' '$script'"
            echo "session $session: $script started"
        done
        ;;
    stop)
        for entry in $SESSIONS; do
            tmux_cmd kill-session -t "=${entry%%:*}" 2>/dev/null && echo "session ${entry%%:*} stopped"
        done
        tmux_cmd kill-session -t "=log" 2>/dev/null     # the log session is created by the dm application itself
        exit 0
        ;;
    status)
        tmux_cmd list-sessions 2>/dev/null || echo "no tmux sessions"
        ;;
    *)
        die "use: sessions.sh start | stop | status"
        ;;
esac
