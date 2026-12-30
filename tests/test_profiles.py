"""Perfiles de privacidad: almacenamiento, activación y exclusiones efectivas."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))

from portap import profiles  # noqa: E402
from portap.config import DEFAULTS, Config  # noqa: E402


def _json_config() -> tuple[Config, tempfile.TemporaryDirectory]:
    """Config con backend JSON en un directorio temporal (no toca GSettings)."""
    tmp = tempfile.TemporaryDirectory()
    config = Config()
    config._settings = None
    config._json = dict(DEFAULTS)
    config._json["privacy-profiles"] = ""
    config._json["active-profile"] = ""
    config._json_path = Path(tmp.name) / "config.json"
    return config, tmp


class ProfileModelTest(unittest.TestCase):
    def setUp(self) -> None:
        self.config, self._tmp = _json_config()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_guardar_y_leer(self) -> None:
        self.assertEqual(profiles.load_profiles(self.config), [])
        work = profiles.new_profile(
            "Trabajo",
            exclude_windows=["Slack", "Teams"],
            exclude_patterns=["TOKEN_.*"],
            private_mode=True,
        )
        profiles.save_profiles(self.config, [work])
        loaded = profiles.load_profiles(self.config)
        self.assertEqual(len(loaded), 1)
        self.assertEqual(loaded[0]["name"], "Trabajo")
        self.assertTrue(loaded[0]["private-mode"])
        self.assertEqual(loaded[0]["exclude-windows"], ["Slack", "Teams"])
        # ID estable y campos normalizados (sin duplicados ni vacíos)
        again = profiles.new_profile("X", exclude_windows=["a", " ", "a", "b"])
        self.assertEqual(again["exclude-windows"], ["a", "b"])

    def test_buscar_por_id_o_nombre(self) -> None:
        work = profiles.new_profile("Trabajo")
        loaded = [work]
        self.assertEqual(profiles.find_profile(loaded, "trabajo")["id"], work["id"])
        self.assertEqual(profiles.find_profile(loaded, work["id"])["name"], "Trabajo")
        self.assertIsNone(profiles.find_profile(loaded, "otro"))
        self.assertIsNone(profiles.find_profile(loaded, ""))

    def test_activar_y_desactivar(self) -> None:
        work = profiles.new_profile("Trabajo", private_mode=True)
        home = profiles.new_profile("Casa")
        profiles.save_profiles(self.config, [work, home])
        self.assertIsNone(profiles.active_profile(self.config))

        active = profiles.activate(self.config, "trabajo")
        self.assertEqual(active["id"], work["id"])
        self.assertEqual(self.config.get("active-profile"), work["id"])
        self.assertEqual(profiles.active_profile(self.config)["name"], "Trabajo")

        self.assertIsNone(profiles.activate(self.config, "off"))
        self.assertEqual(self.config.get("active-profile"), "")
        self.assertIsNone(profiles.activate(self.config, "inexistente"))
        self.assertEqual(self.config.get("active-profile"), "")

    def test_eliminar_el_activo_limpia_la_seleccion(self) -> None:
        work = profiles.new_profile("Trabajo")
        profiles.save_profiles(self.config, [work])
        profiles.activate(self.config, "Trabajo")
        profiles.save_profiles(self.config, [])
        self.assertEqual(self.config.get("active-profile"), "")
        self.assertIsNone(profiles.active_profile(self.config))

    def test_exclusiones_efectivas(self) -> None:
        self.config.set("exclude-windows", ["global-app"])
        self.config.set("exclude-patterns", ["GLOBAL_.*"])
        work = profiles.new_profile(
            "Trabajo",
            exclude_windows=["slack"],
            exclude_patterns=["SECRET_.*"],
        )
        profiles.save_profiles(self.config, [work])
        # sin perfil activo solo están las globales
        self.assertEqual(self.config.exclude_windows(), ["global-app"])
        self.assertEqual(self.config.exclude_patterns(), ["GLOBAL_.*"])
        profiles.activate(self.config, "Trabajo")
        self.assertEqual(self.config.exclude_windows(), ["global-app", "slack"])
        self.assertEqual(
            self.config.exclude_patterns(), ["GLOBAL_.*", "SECRET_.*"]
        )
        # sin duplicados si el perfil repite una global
        other = profiles.new_profile("Dup", exclude_windows=["global-app"])
        profiles.save_profiles(self.config, [work, other])
        profiles.activate(self.config, "Dup")
        self.assertEqual(self.config.exclude_windows(), ["global-app"])

    def test_claves_en_el_esquema(self) -> None:
        for key in ("privacy-profiles", "active-profile"):
            self.assertIn(key, DEFAULTS)


if __name__ == "__main__":
    unittest.main()
