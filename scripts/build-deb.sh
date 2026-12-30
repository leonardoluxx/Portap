#!/usr/bin/env bash
# build-deb.sh — construye dist/portap_<versión>_all.deb sin debhelper.
#
# Lee debian/control, debian/install (manifiesto "origen destino") y los
# scripts de maintiner de debian/, monta el árbol en build/ y empaqueta con
# dpkg-deb --root-owner-group.
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"

VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' lib/portap/__init__.py)"
if [ -z "$VERSION" ]; then
  echo "no se pudo leer la versión de lib/portap/__init__.py" >&2
  exit 1
fi

PACKAGE="portap"
BUILD_ROOT="$PROJECT_DIR/build/${PACKAGE}_${VERSION}_all"
DIST_DIR="$PROJECT_DIR/dist"
OUT="$DIST_DIR/${PACKAGE}_${VERSION}_all.deb"

for tool in dpkg-deb python3; do
  command -v "$tool" >/dev/null 2>&1 || { echo "falta $tool" >&2; exit 1; }
done

echo "== Construyendo $PACKAGE $VERSION =="
rm -rf "$BUILD_ROOT"
mkdir -p "$BUILD_ROOT/DEBIAN" "$DIST_DIR"

# -- ficheros del paquete según debian/install --------------------------------
while read -r src dest; do
  case "$src" in ''|\#*) continue ;; esac
  [ -e "$src" ] || { echo "debian/install: no existe $src" >&2; exit 1; }
  target="$BUILD_ROOT/${dest#/}"
  mkdir -p "$(dirname "$target")"
  if [ -d "$src" ]; then
    mkdir -p "$target"
    cp -a "$src/." "$target/"
    # sin cachés de Python en el paquete
    find "$target" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true
    find "$target" -name '*.pyc' -delete 2>/dev/null || true
  else
    cp -a "$src" "$target"
  fi
done < debian/install

# -- doc: copyright y changelog -------------------------------------------------
DOC_DIR="$BUILD_ROOT/usr/share/doc/$PACKAGE"
mkdir -p "$DOC_DIR"
cp -a debian/copyright "$DOC_DIR/copyright"
chmod 0644 "$DOC_DIR/copyright"
gzip -9n -c debian/changelog > "$DOC_DIR/changelog.Debian.gz"
chmod 0644 "$DOC_DIR/changelog.Debian.gz"

# -- permisos -------------------------------------------------------------------
find "$BUILD_ROOT/usr/lib" -type d -exec chmod 0755 {} +
find "$BUILD_ROOT/usr/lib" -type f -exec chmod 0644 {} +
chmod 0755 "$BUILD_ROOT/usr/bin/"*
chmod 0644 "$BUILD_ROOT/usr/share/glib-2.0/schemas/"*.gschema.xml \
           "$BUILD_ROOT/usr/share/icons/hicolor/scalable/apps/"*.svg \
           "$BUILD_ROOT/usr/share/applications/"*.desktop \
           "$BUILD_ROOT/etc/xdg/autostart/"*.desktop
find "$DOC_DIR" -type d -exec chmod 0755 {} +
find "$DOC_DIR" -type f -exec chmod 0644 {} +

# -- control y scripts del paquete ----------------------------------------------
cp debian/control "$BUILD_ROOT/DEBIAN/control"
chmod 0644 "$BUILD_ROOT/DEBIAN/control"
for script in postinst prerm postrm; do
  cp "debian/$script" "$BUILD_ROOT/DEBIAN/$script"
  chmod 0755 "$BUILD_ROOT/DEBIAN/$script"
done

(cd "$BUILD_ROOT" && find . -path ./DEBIAN -prune -o -type f -print | sed 's|^\./||' | sort | xargs md5sum > DEBIAN/md5sums)
chmod 0644 "$BUILD_ROOT/DEBIAN/md5sums"

# -- empaquetado -----------------------------------------------------------------
rm -f "$OUT"
dpkg-deb --root-owner-group --build "$BUILD_ROOT" "$OUT" >/dev/null
echo "paquete: $OUT ($(du -h "$OUT" | cut -f1))"
