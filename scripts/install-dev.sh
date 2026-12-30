#!/usr/bin/env bash
# install-dev.sh — instalación de desarrollo de Portap (sin tocar el sistema).
#
# Escribe SOLO dentro del home del usuario:
#   ~/.local/bin                              enlaces a los ejecutables
#   ~/.local/share/glib-2.0/schemas           esquema GSettings compilado
#   ~/.local/share/icons/hicolor/scalable/apps icono
#   ~/.local/share/applications               lanzadores
#   ~/.config/autostart                       arranque del servicio
#   ~/.local/share/portap                     datos (base de datos, imágenes)
#   ~/.config/portap                          configuración JSON de respaldo
#   dconf/gsettings (ámbito de usuario)       atajos de Cinnamon
#
# Limpia además los restos de la versión 0.x (comandos clipmint-*, .desktop
# antiguos y esquema org.clipmint) y migra los datos y ajustes existentes.
#
# Opciones: --no-keybinding | --no-autostart | --start
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN_DIR="$HOME/.local/bin"
SCHEMA_DIR="$HOME/.local/share/glib-2.0/schemas"
ICON_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"
APPS_DIR="$HOME/.local/share/applications"
AUTOSTART_DIR="$HOME/.config/autostart"

DO_KEYBINDING=1
DO_AUTOSTART=1
DO_START=0

for arg in "$@"; do
  case "$arg" in
    --no-keybinding) DO_KEYBINDING=0 ;;
    --no-autostart)  DO_AUTOSTART=0 ;;
    --start)         DO_START=1 ;;
    -h|--help)       sed -n '2,20p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) echo "opción desconocida: $arg" >&2; exit 2 ;;
  esac
done

echo "== Portap: instalación de desarrollo =="
echo "proyecto: $PROJECT_DIR"

for tool in python3 glib-compile-schemas gsettings; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "falta $tool; es necesario y no se instala sin tu permiso." >&2
    exit 1
  fi
done

python3 - <<'PY'
import sys
missing = []
try:
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gtk, Gdk, Gio, GLib, GdkPixbuf  # noqa: F401
except Exception as exc:  # pragma: no cover
    missing.append(f"PyGObject/GTK3: {exc}")
try:
    import sqlite3  # noqa: F401
except Exception as exc:  # pragma: no cover
    missing.append(f"sqlite3: {exc}")
if missing:
    print("dependencias ausentes: " + "; ".join(missing), file=sys.stderr)
    raise SystemExit(1)
print("dependencias Python/GTK OK")
PY

mkdir -p "$BIN_DIR" "$SCHEMA_DIR" "$ICON_DIR" "$APPS_DIR" "$AUTOSTART_DIR"
chmod +x "$PROJECT_DIR"/bin/*

echo "-- limpiando restos de la versión 0.x (desarrollo)"
rm -f "$BIN_DIR"/clipmintd "$BIN_DIR"/clipmintctl "$BIN_DIR"/clipmint-panel \
      "$BIN_DIR"/clipmint-toggle "$BIN_DIR"/clipmint-settings \
      "$BIN_DIR"/clipmint-private-toggle "$BIN_DIR"/clipmint-keybinding
rm -f "$SCHEMA_DIR"/org.clipmint.clipboard.gschema.xml
rm -f "$ICON_DIR"/clipboard-native-mint.svg
rm -f "$APPS_DIR"/clipboard-native-mint-panel.desktop \
      "$APPS_DIR"/clipboard-native-mint-settings.desktop
rm -f "$AUTOSTART_DIR"/clipboard-native-mint-daemon.desktop

echo "-- enlaces en $BIN_DIR"
for name in portap portapd portapctl portap-settings; do
  ln -sfn "$PROJECT_DIR/bin/$name" "$BIN_DIR/$name"
done
ls -l "$BIN_DIR"/portap "$BIN_DIR"/portapd "$BIN_DIR"/portapctl "$BIN_DIR"/portap-settings | sed 's/^/   /'

echo "-- esquema GSettings en $SCHEMA_DIR"
cp -f "$PROJECT_DIR/data/org.portap.clipboard.gschema.xml" "$SCHEMA_DIR/"
glib-compile-schemas "$SCHEMA_DIR"
echo "   compilado: $SCHEMA_DIR/gschemas.compiled"

echo "-- icono y lanzadores"
cp -f "$PROJECT_DIR/data/icons/portap.svg" "$ICON_DIR/"
cp -f "$PROJECT_DIR/data/icons/portap-private.svg" "$ICON_DIR/"
cp -f "$PROJECT_DIR/data/portap.desktop" "$APPS_DIR/"
cp -f "$PROJECT_DIR/data/portap-settings.desktop" "$APPS_DIR/"
command -v update-desktop-database >/dev/null 2>&1 && \
  update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
command -v gtk-update-icon-cache >/dev/null 2>&1 && \
  gtk-update-icon-cache -q -t -f "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true

if [ "$DO_AUTOSTART" = 1 ]; then
  echo "-- autostart"
  PORTAP_LIB="$PROJECT_DIR/lib" "$PROJECT_DIR/bin/portapctl" setup | sed 's/^/   /'
else
  echo "-- autostart y atajos omitidos (--no-autostart)"
fi

if [ "$DO_KEYBINDING" = 0 ]; then
  echo "-- atajos omitidos (--no-keybinding)"
fi

cat <<EOF

Listo. Nada fuera de tu home ha cambiado.

Siguientes pasos:
  1) arranca el servicio:   portapd --verbose &
     (o cierra sesión y vuelve a entrar: el autostart lo lanza solo)
  2) copia algo con Ctrl+C
  3) pulsa Super+V          (o ejecuta: portap)
  4) ajustes:               portap-settings   (o el botón ⚙ del panel)
  5) estado:                portapctl status

Desinstalar:  $PROJECT_DIR/scripts/uninstall-dev.sh [--purge]
EOF

if [ "$DO_START" = 1 ]; then
  if pgrep -u "$USER" -f "bin/portapd" >/dev/null 2>&1; then
    echo "el servicio ya estaba en marcha"
  else
    nohup "$BIN_DIR/portapd" --verbose >"$HOME/.cache/portapd.log" 2>&1 &
    sleep 0.8
    "$BIN_DIR/portapctl" ping && echo "servicio arrancado (log: ~/.cache/portapd.log)"
  fi
fi
