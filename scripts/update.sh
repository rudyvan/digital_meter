#!/bin/bash
# Brings an installed digital meter application up to date:
#
#     ./scripts/update.sh               newest source, packages of requirements.txt, restart
#     ./scripts/update.sh --os          the same, and bring all system packages to their latest version
#     ./scripts/update.sh --no-restart  do not restart the application at the end
#
# The meter data is safe: the state is saved when the application stops and read again when it starts.

set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

OS_UPGRADE=no; RESTART=yes
for arg in "$@"; do
    case "$arg" in
        --os)         OS_UPGRADE=yes ;;
        --no-restart) RESTART=no ;;
        *) die "unknown option $arg, see the top of this script" ;;
    esac
done
cd "$APP_DIR"

# 1. source. Files that were in git before and are local files now must survive the pull
say "Newest source"
keep="$(mktemp -d)"
for f in .secrets.json; do
    [ ! -f "$f" ] || cp -p "$f" "$keep/"
done
before="$(git rev-parse HEAD)"
git pull --ff-only
for f in .secrets.json; do
    [ -f "$f" ] || [ ! -f "$keep/$f" ] || { cp -p "$keep/$f" "$f"; echo "kept local file $f"; }
done
rm -rf "$keep"
if [ "$before" = "$(git rev-parse HEAD)" ]; then
    echo "source was up to date"
else
    git --no-pager log --oneline "$before..HEAD"
fi

# 2. system packages
if [ "$OS_UPGRADE" = yes ]; then
    say "System packages"
    sudo apt-get update
    sudo apt-get -y full-upgrade
fi

# 3. python and packages
python_env

# 4. restart, only when the service of scripts/install.sh is in place
if [ "$RESTART" = yes ]; then
    if [ -f "/etc/systemd/system/$SERVICE_NAME.service" ]; then
        say "Restarting $SERVICE_NAME"
        sudo systemctl restart "$SERVICE_NAME.service"
        "$APP_DIR/scripts/sessions.sh" status
    else
        warn "Service $SERVICE_NAME is not installed, run ./scripts/install.sh once. Nothing was restarted."
    fi
fi
[ ! -f /var/run/reboot-required ] || warn "The system asks for a reboot to finish its update."
say "Done"
