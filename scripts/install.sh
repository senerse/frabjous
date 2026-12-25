#!/bin/sh
# Sets Frabjous up for the current user: menu entry, start at login, still wallpaper.
#   ./scripts/install.sh [--no-autostart] [--no-wallpaper]
#   ./scripts/install.sh --uninstall
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
case "${1:-}" in
    --uninstall) exec "$root/bin/frabjous" --uninstall ;;
    *) exec "$root/bin/frabjous" --install "$@" ;;
esac
