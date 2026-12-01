#!/bin/bash
# Sets up the digital meter application on a Raspberry Pi. Run it as the user that will run the application
# (not as root), from the folder the repository was cloned in:
#
#     ./scripts/install.sh               everything: system packages, python, service
#     ./scripts/install.sh --os-upgrade  the same, and first bring all system packages to their latest version
#     ./scripts/install.sh --python-only only (re)build the python environment
#
# It can be run again at any time, steps that are done already are skipped or simply repeated.
# It does not start the application: do that with  sudo systemctl start digital-meter  or a reboot.

set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

OS_UPGRADE=no; PYTHON_ONLY=no
for arg in "$@"; do
    case "$arg" in
        --os-upgrade)  OS_UPGRADE=yes ;;
        --python-only) PYTHON_ONLY=yes ;;
        *) die "unknown option $arg, see the top of this script" ;;
    esac
done
[ "$(id -u)" -ne 0 ] || die "run this as the user of the application, not as root (sudo is asked for where needed)"
APP_USER="$(id -un)"

install_uv() {
    if ! command -v uv >/dev/null 2>&1; then
        say "Installing uv, which manages python $PY_VERSION and the packages"
        curl -LsSf https://astral.sh/uv/install.sh | sh
    fi
}

if [ "$PYTHON_ONLY" = yes ]; then
    install_uv
    python_env
    exit 0
fi

# 1. which system is this
say "Checking the system"
. /etc/os-release
echo "$PRETTY_NAME on $(uname -m)"
os_version="${VERSION_ID:-}"
if [ -n "$os_version" ] && [ "${os_version%%.*}" -lt 13 ] 2>/dev/null; then
    warn "This is an older Raspberry Pi OS / Debian (version $os_version)."
    warn "This script does not move a system to a new major release: write the latest Raspberry Pi OS"
    warn "to the SD card with Raspberry Pi Imager and run this script again. Continuing on the current system."
fi

# 2. system packages
say "System packages"
sudo apt-get update
[ "$OS_UPGRADE" = no ] || sudo apt-get -y full-upgrade
sudo apt-get install -y tmux git curl ca-certificates

# 3. the P1 cable is a serial port, reading it needs the dialout group
if ! id -nG "$APP_USER" | tr ' ' '\n' | grep -qx dialout; then
    say "Giving $APP_USER access to the serial port (active after the next login or reboot)"
    sudo usermod -aG dialout "$APP_USER"
fi

# 4. python
install_uv
python_env
mkdir -p "$APP_DIR/history"

# 5. start at boot
say "Service $SERVICE_NAME"
sed -e "s|__APP_USER__|$APP_USER|g" -e "s|__APP_DIR__|$APP_DIR|g" "$APP_DIR/scripts/$SERVICE_NAME.service" \
    | sudo tee "/etc/systemd/system/$SERVICE_NAME.service" >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable "$SERVICE_NAME.service"

# 6. the previous way of starting (a crontab line that runs startup_cron.sh at boot) is taken out, the service
#    does that job now and the application must not run twice on the same serial port
remove_cron_start() {       # remove_cron_start <whose crontab, for the messages> <crontab command...>
    local whose="$1" current backup
    shift
    current="$("$@" -l 2>/dev/null || true)"
    case "$current" in
        *startup_cron.sh*) ;;
        *) return 0 ;;
    esac
    backup="$HOME/crontab-of-$whose-before-$SERVICE_NAME-service.txt"
    printf '%s\n' "$current" > "$backup"
    printf '%s\n' "$current" | { grep -v 'startup_cron.sh' || true; } | "$@" -
    echo "Removed the start of startup_cron.sh from the crontab of $whose, the crontab as it was is kept in $backup"
}
say "Crontab"
remove_cron_start "$APP_USER" crontab
remove_cron_start root sudo crontab

say "Done"
cat <<TXT
Start now:        sudo systemctl start $SERVICE_NAME      (stops/starts the tmux sessions)
Look at it:       tmux a -t dm        and        tmux a -t log
Later updates:    ./scripts/update.sh
Own settings:     put them in src/settings_local.py, see the end of src/settings.py
TXT
