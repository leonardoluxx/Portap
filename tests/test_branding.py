"""Marca y limpieza del repositorio: Portap, sin restos de la v0.x ni
rutas personales en el código y los datos del paquete."""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))

from portap import __version__  # noqa: E402

# Ficheros donde "clipmint" es legítimo: los que implementan la migración desde
# la v0.x, los tests y la documentación que la describe.
ALLOWED_LEGACY = {
    # Ficheros que implementan o limpian la migración desde la versión 0.x
    "lib/portap/paths.py",
    "lib/portap/migration.py",
    "lib/portap/config.py",
    "lib/portap/keybindings.py",
    "scripts/install-dev.sh",
    "scripts/uninstall-dev.sh",
    "debian/postinst",
    "CHANGELOG.md",
}
ALLOWED_LEGACY_PREFIXES = ("tests/", "docs/", ".freepi/", "build/", "dist/")
SCAN_SUFFIXES = {".py", ".sh", ".desktop", ".xml", ".svg", ".css", ".md", ".json"}
SKIP_DIRS = {"__pycache__", ".git", ".freepi", "build", "dist"}


def _iter_files():
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT).as_posix()
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.suffix not in SCAN_SUFFIXES and path.name not in {
            "portap",
            "portapd",
            "portapctl",
            "portap-settings",
            "control",
            "rules",
            "changelog",
            "copyright",
            "install",
            "postinst",
            "prerm",
            "postrm",
            "LICENSE",
        }:
            continue
        yield rel, path


class BrandingTest(unittest.TestCase):
    def test_version_coherente(self) -> None:
        from portap import paths

        self.assertRegex(__version__, r"^\d+\.\d+\.\d+$")
        self.assertEqual(paths.VERSION, __version__)
        control = (ROOT / "debian" / "control").read_text(encoding="utf-8")
        self.assertIn(f"Version: {__version__}", control)

    def test_sin_restos_clipmint_en_codigo_y_datos(self) -> None:
        offenders = []
        for rel, path in _iter_files():
            if rel in ALLOWED_LEGACY or rel.startswith(ALLOWED_LEGACY_PREFIXES):
                continue
            text = path.read_text(encoding="utf-8", errors="replace").lower()
            if "clipmint" in text or "clipboard-native-mint" in text:
                offenders.append(rel)
            if "clipboard native mint" in text:
                offenders.append(rel)
        self.assertEqual(sorted(set(offenders)), [])

    def test_sin_rutas_personales(self) -> None:
        offenders = []
        for rel, path in _iter_files():
            if rel.startswith(".freepi/"):
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            if re.search(r"/home/(?!\*|<)[A-Za-z0-9_.-]+", text) or re.search(
                r"/Users/[a-z]", text
            ):
                offenders.append(rel)
        self.assertEqual(sorted(set(offenders)), [])

    def test_ajustes_muestran_portap(self) -> None:
        from portap import settings_spec

        titles = [c["title"] for c in settings_spec.CATEGORIES]
        self.assertIn("Acerca de", titles)
        about = [c for c in settings_spec.CATEGORIES if c["id"] == "about"][0]
        self.assertEqual([r["type"] for r in about["rows"]], ["about"])

    def test_marca_en_ficheros_de_datos(self) -> None:
        for name in ("portap.desktop", "portap-settings.desktop"):
            text = (ROOT / "data" / name).read_text(encoding="utf-8")
            self.assertIn("Name=Portap", text)
            self.assertIn("Icon=portap", text)
        schema = (ROOT / "data" / "org.portap.clipboard.gschema.xml").read_text(
            encoding="utf-8"
        )
        self.assertIn('id="org.portap.clipboard"', schema)
        self.assertIn('path="/org/portap/clipboard/"', schema)
        svg = (ROOT / "data" / "icons" / "portap.svg").read_text(encoding="utf-8")
        self.assertIn("<title>Portap</title>", svg)


if __name__ == "__main__":
    unittest.main()
