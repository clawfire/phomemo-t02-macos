# Per-printer names, sourced by install.sh and uninstall.sh. Mirrors t02bridge/printers.py.
# shellcheck shell=bash disable=SC2034
select_printer() {
  case "$1" in
    t02)
      NAME="Phomemo T02"; SHORT="T02"; DATA="PhomemoT02"; QUEUE="Phomemo_T02"
      LABEL="net.clawfire.t02bridge"; MENU_LABEL="net.clawfire.t02menu"
      PORT=9100; PPD="Phomemo-T02.ppd"; TEST_MEDIA="Receipt48" ;;
    b21pro)
      NAME="NIIMBOT B21 Pro"; SHORT="B21 Pro"; DATA="NiimbotB21Pro"; QUEUE="NIIMBOT_B21_Pro"
      LABEL="net.clawfire.b21probridge"; MENU_LABEL="net.clawfire.b21promenu"
      PORT=9101; PPD="NIIMBOT-B21-Pro.ppd"; TEST_MEDIA="Label50x30" ;;
    *) echo "Imprimante inconnue : $1 (choix : t02, b21pro)" >&2; return 1 ;;
  esac
  PRINTER="$1"
}

# Templates are written for the T02; every other printer gets its own names.
render() {
  sed -e "s#Phomemo T02#$NAME#g" -e "s#PhomemoT02#$DATA#g" \
      -e "s#net.clawfire.t02bridge#$LABEL#g" -e "s#net.clawfire.t02menu#$MENU_LABEL#g" \
      -e "s#@PRINTER@#$PRINTER#g" "$1"
}
