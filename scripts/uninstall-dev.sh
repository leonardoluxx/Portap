#!/usr/bin/env bash
# uninstall-dev.sh — deshace install-dev.sh (solo dentro del home del usuario).
#
# Opciones:
#   --purge   además borra el historial (~/.local/share/portap) y la
#             configuración (~/.config/portap, ~/.cache/portap)
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN_DIR="$HOME/.local/bin"
SCHEMA_DIR="$HOME/.local/share/glib-2.0/schemas"
ICON_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"
APPS_DIR="$HOME/.local/share/applications"
AUTOSTART_DIR="$HOME/.config/autostart"

PURGE=0
for arg in "$@"; do
  case "$arg" in
    --purge) PURGE=1 ;;
    -h|--help) sed -n '2,9p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) echo "opción desconocida: $arg" >&2; exit 2 ;;
  esac
done

echo "== Portap: desinstalación de desarrollo =="

if pgrep -u "$USER" -f "bin/portapd|bin/portap --panel" >/dev/null 2>&1; then
  echo "-- deteniendo servicio y panel"
  pkill -u "$USER" -f "bin/portap --panel" || true
  pkill -u "$USER" -f "bin/portapd" || true
  sleep 0.4
fi

if [ -x "$PROJECT_DIR/bin/portapctl" ]; then
  echo "-- quitando los atajos de Cinnamon"
  PORTAP_LIB="$PROJECT_DIR/lib" "$PROJECT_DIR/bin/portapctl" remove-shortcuts || true
fi

echo "-- borrando enlaces de $BIN_DIR"
rm -f "$BIN_DIR"/portap "$BIN_DIR"/portapd "$BIN_DIR"/portapctl "$BIN_DIR"/portap-settings

echo "-- borrando esquema, icono, lanzadores y autostart"
rm -f "$SCHEMA_DIR/org.portap.clipboard.gschema.xml"
if [ -f "$SCHEMA_DIR/gschemas.compiled" ]; then
  glib-compile-schemas "$SCHEMA_DIR" || true
fi
rm -f "$ICON_DIR/portap.svg" "$ICON_DIR/portap-private.svg"
rm -f "$APPS_DIR"/portap.desktop "$APPS_DIR"/portap-settings.desktop
rm -f "$AUTOSTART_DIR"/portap-daemon.desktop

if [ "$PURGE" = 1 ]; then
  echo "-- purge: borrando historial y configuración"
  rm -rf "$HOME/.local/share/portap" "$HOME/.config/portap" "$HOME/.cache/portap"
  # restos de la versión 0.x, por si quedara algo
  rm -rf "$HOME/.local/share/clipboard-native-mint" \
         "$HOME/.config/clipboard-native-mint" \
         "$HOME/.cache/clipboard-native-mint"
else
  echo "-- el historial se conserva en ~/.local/share/portap"
  echo "   (usa --purge si también quieres borrarlo)"
fi

echo "Hecho. El proyecto sigue en $PROJECT_DIR (bórralo tú si quieres)."
