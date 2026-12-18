#!/usr/bin/env bash
# Remove a printer. Keeps config + failed jobs unless --purge.
#   ./uninstall.sh [--printer b21pro] [--purge]      (default: t02)
set -uo pipefail

# shellcheck source=printer.env.sh
source "$(cd "$(dirname "$0")" && pwd)/printer.env.sh"
PRINTER="t02"
PURGE=0
while (( $# )); do
  case "$1" in
    --purge) PURGE=1 ;;
    --printer)  PRINTER="${2:-}"; shift ;;
    --printer=*) PRINTER="${1#*=}" ;;
    *) echo "Option inconnue : $1" >&2; exit 64 ;;
  esac
  shift
done
select_printer "$PRINTER" || exit 64
HOME_DIR="$HOME/Library/Application Support/$DATA"

launchctl bootout "gui/$(id -u)/$LABEL" >/dev/null 2>&1 && echo "✓ pont arrêté"
launchctl bootout "gui/$(id -u)/$MENU_LABEL" >/dev/null 2>&1 && echo "✓ icône de barre de menus retirée"
rm -f "$HOME/Library/LaunchAgents/$MENU_LABEL.plist"
rm -rf "$HOME/Applications/$NAME.app"
rm -f "$HOME/Library/LaunchAgents/$LABEL.plist"
lpstat -p "$QUEUE" >/dev/null 2>&1 && sudo lpadmin -x "$QUEUE" && echo "✓ imprimante supprimée"
rm -rf "$HOME/Applications/$NAME Bridge.app" "$HOME_DIR/venv" "$HOME_DIR/app"
tccutil reset Bluetooth "$LABEL" >/dev/null 2>&1 || true

if (( PURGE )); then
  rm -rf "$HOME_DIR" "$HOME/Library/Logs/$DATA"
  echo "✓ config, spool et logs effacés"
else
  echo "  (config et jobs en échec conservés dans $HOME_DIR — --purge pour tout effacer)"
fi
