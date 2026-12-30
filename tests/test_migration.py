"""Migración desde la versión 0.x (datos, JSON y claves renombradas)."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))

from portap import migration, paths  # noqa: E402
from portap.config import DEFAULTS, LEGACY_KEY_MAP, Config, _convert_legacy  # noqa: E402


class LegacyKeyMapTest(unittest.TestCase):
    def test_destinos_existen(self) -> None:
        for old_key, new_key in LEGACY_KEY_MAP.items():
            self.assertIn(new_key, DEFAULTS, f"{old_key} → {new_key}")

    def test_conversiones(self) -> None:
        self.assertEqual(_convert_legacy("animation-type", True), "fade")
        self.assertEqual(_convert_legacy("animation-type", False), "none")
        self.assertEqual(_convert_legacy("shadow-intensity", True), 60)
        self.assertEqual(_convert_legacy("shadow-intensity", False), 0)
        self.assertEqual(_convert_legacy("bg-opacity", 85), 85)


class JsonAndDataMigrationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.env = {
            "XDG_CONFIG_HOME": str(base / "config"),
            "XDG_DATA_HOME": str(base / "data"),
        }
        self.patcher = mock.patch.dict(os.environ, self.env, clear=False)
        self.patcher.start()
        os.environ.pop("PORTAP_DATA_DIR", None)
        self.base = base

    def tearDown(self) -> None:
        self.patcher.stop()
        self.tmp.cleanup()

    def test_rutas_nuevas_y_heredadas(self) -> None:
        self.assertEqual(paths.config_dir(), self.base / "config" / "portap")
        self.assertEqual(paths.data_dir(), self.base / "data" / "portap")
        self.assertEqual(
            paths.legacy_data_dirs()[0], self.base / "data" / "clipboard-native-mint"
        )
        self.assertEqual(
            paths.legacy_config_dirs()[0], self.base / "config" / "clipboard-native-mint"
        )

    def test_migra_directorio_de_datos(self) -> None:
        legacy = paths.legacy_data_dirs()[0]
        (legacy / "images").mkdir(parents=True)
        (legacy / "clipboard.db").write_text("bd-falsa", encoding="utf-8")
        (legacy / "images" / "x.png").write_bytes(b"png")
        moved = migration.migrate_data_dir()
        self.assertEqual(moved, str(paths.data_dir()))
        self.assertTrue((paths.data_dir() / "clipboard.db").exists())
        self.assertTrue((paths.data_dir() / "images" / "x.png").exists())
        self.assertFalse(legacy.exists())
        # segunda vez no hace nada
        self.assertIsNone(migration.migrate_data_dir())

    def test_migra_json_y_claves_renombradas(self) -> None:
        legacy_dir = paths.legacy_config_dirs()[0]
        legacy_dir.mkdir(parents=True)
        (legacy_dir / "config.json").write_text(
            json.dumps(
                {
                    "max-items": 77,
                    "opacity": 85,
                    "animation": False,
                    "shadow": True,
                    "exclude-windows": ["keepassxc"],
                    "clave-desconocida": 1,
                }
            ),
            encoding="utf-8",
        )
        self.assertIsNotNone(migration.migrate_json_config())
        self.assertTrue((paths.config_dir() / "config.json").exists())

        config = Config()
        # Se fuerza el backend JSON para probar la conversión sin tocar GSettings
        config._settings = None
        config._json = config._load_json()
        self.assertEqual(config.get("max-items"), 77)
        self.assertEqual(config.get("bg-opacity"), 85)
        self.assertEqual(config.get("animation-type"), "none")
        self.assertEqual(config.get("shadow-intensity"), 60)
        self.assertEqual(config.get("exclude-windows"), ["keepassxc"])
        self.assertNotIn("clave-desconocida", config._json)

    def test_migracion_completa_es_idempotente(self) -> None:
        legacy_dir = paths.legacy_config_dirs()[0]
        legacy_dir.mkdir(parents=True)
        (legacy_dir / "config.json").write_text("{}", encoding="utf-8")
        first = migration.run()
        self.assertIn("json_config", first)
        second = migration.run()
        self.assertEqual(second, {})
        self.assertTrue(migration._marker().exists())

    def test_borra_autostart_heredado(self) -> None:
        legacy_autostart = paths.autostart_dir() / "clipboard-native-mint-daemon.desktop"
        legacy_autostart.parent.mkdir(parents=True)
        legacy_autostart.write_text("[Desktop Entry]\n", encoding="utf-8")
        removed = migration.remove_legacy_autostart()
        self.assertEqual(removed, [str(legacy_autostart)])
        self.assertFalse(legacy_autostart.exists())


if __name__ == "__main__":
    unittest.main()
