"""La ventana de ajustes cubre exactamente todas las claves de GSettings."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))

from portap.config import DEFAULTS, TYPES  # noqa: E402
from portap.settings_spec import CATEGORIES, all_config_keys  # noqa: E402

# Claves internas que no tienen fila propia en la UI (las gestiona el panel)
INTERNAL_KEYS = {
    "panel-x",
    "panel-y",
    "privacy-profiles",
    "active-profile",
}


class SettingsSpecTest(unittest.TestCase):
    def test_toda_clave_tiene_fila(self) -> None:
        keys = all_config_keys() + sorted(INTERNAL_KEYS)
        self.assertEqual(sorted(keys), sorted(DEFAULTS.keys()))

    def test_sin_claves_repetidas(self) -> None:
        keys = all_config_keys()
        self.assertEqual(len(keys), len(set(keys)))

    def test_tipos_coherentes(self) -> None:
        for category in CATEGORIES:
            for row in category["rows"]:
                key = row.get("key")
                if not key:
                    continue
                kind = row["type"]
                gtype = TYPES[key]
                if kind == "switch":
                    self.assertEqual(gtype, "b", key)
                elif kind == "spin":
                    self.assertEqual(gtype, "u", key)
                    self.assertIsInstance(DEFAULTS[key], int, key)
                    self.assertGreaterEqual(DEFAULTS[key] / row.get("scale", 1), row["min"], key)
                    self.assertLessEqual(DEFAULTS[key] / row.get("scale", 1), row["max"], key)
                elif kind == "combo":
                    self.assertEqual(gtype, "s", key)
                    values = [choice[0] for choice in row["choices"]]
                    self.assertIn(DEFAULTS[key], values, key)
                elif kind == "list":
                    self.assertEqual(gtype, "as", key)
                elif kind == "folder":
                    self.assertEqual(gtype, "s", key)
                elif kind == "shortcut":
                    self.assertEqual(gtype, "s", key)
                elif kind == "color":
                    self.assertEqual(gtype, "s", key)
                    self.assertEqual(DEFAULTS[key], "")
                else:
                    self.fail(f"tipo de fila desconocido: {kind}")
        # filas sin clave de configuración: tipos conocidos
        known_non_key = {
            "status",
            "conflicts",
            "action",
            "info",
            "about",
            "history",
            "profiles",
            "preview",
            "presets",
            "shortcuts-grid",
        }
        for category in CATEGORIES:
            for row in category["rows"]:
                if "key" not in row:
                    self.assertIn(row["type"], known_non_key)

    def test_categorias_minimas(self) -> None:
        ids = [c["id"] for c in CATEGORIES]
        for required in (
            "general",
            "history",
            "pinned",
            "privacy",
            "appearance",
            "behaviour",
            "advanced",
            "about",
        ):
            self.assertIn(required, ids)

    def test_valores_por_defecto_sensatos(self) -> None:
        self.assertTrue(DEFAULTS["paste-auto"])
        self.assertTrue(DEFAULTS["pinned-survive-clear"])
        self.assertTrue(DEFAULTS["autostart"])
        self.assertTrue(DEFAULTS["exclude-secret-hint"])
        self.assertEqual(DEFAULTS["shortcut"], "<Super>v")
        self.assertEqual(DEFAULTS["paste-mode"], "auto")
        self.assertGreaterEqual(DEFAULTS["max-items"], 10)
        self.assertLessEqual(DEFAULTS["max-items"], 10000)
        self.assertEqual(DEFAULTS["corner-radius"], 12)
        self.assertEqual(DEFAULTS["bg-opacity"], 100)
        self.assertEqual(DEFAULTS["animation-type"], "fade")
        self.assertEqual(DEFAULTS["row-density"], "normal")


if __name__ == "__main__":
    unittest.main()
