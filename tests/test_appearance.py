"""Aparibilidad: CSS dinámico, colores, validación."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))

from portap import appearance  # noqa: E402
from portap.config import DEFAULTS  # noqa: E402


class HexTest(unittest.TestCase):
    def test_normalize(self) -> None:
        self.assertEqual(appearance.normalize_hex("#8DD35F"), "#8dd35f")
        self.assertEqual(appearance.normalize_hex("8dd35f"), "#8dd35f")
        self.assertEqual(appearance.normalize_hex("  #8dd35f "), "#8dd35f")
        self.assertEqual(appearance.normalize_hex(""), "")
        self.assertEqual(appearance.normalize_hex("rojo"), "")
        self.assertEqual(appearance.normalize_hex("#12345"), "")
        self.assertEqual(appearance.normalize_hex("#1234567"), "")

    def test_rgba_y_contraste(self) -> None:
        self.assertEqual(appearance.rgba("#ff8000", 0.5), "rgba(255, 128, 0, 0.50)")
        self.assertEqual(appearance.contrast_color("#ffffff"), "#101010")
        self.assertEqual(appearance.contrast_color("#000000"), "#ffffff")
        self.assertEqual(appearance.contrast_color("#8dd35f"), "#101010")

    def test_paleta_valida(self) -> None:
        self.assertGreaterEqual(len(appearance.ACCENT_PALETTE), 6)
        for name, color in appearance.ACCENT_PALETTE:
            self.assertTrue(name)
            self.assertEqual(appearance.normalize_hex(color), color)


class CssTest(unittest.TestCase):
    def test_css_por_defecto_no_fuerza_colores(self) -> None:
        css = appearance.build_panel_css(dict(DEFAULTS))
        self.assertIn(".portap-surface", css)
        dynamic = css.split("/* --- personalización --- */")[-1]
        self.assertNotIn("background-color: rgba", dynamic)
        self.assertNotIn("box-shadow: none", dynamic)  # sombra por defecto activa
        self.assertIn("box-shadow: 0", dynamic)
        self.assertNotIn("font-size:", dynamic)  # 100% no se escribe

    def test_colores_y_geometria_personalizados(self) -> None:
        settings = dict(DEFAULTS)
        settings.update(
            {
                "bg-color": "#102030",
                "bg-opacity": 80,
                "fg-color": "#f0f0f0",
                "accent-color": "#5294e2",
                "border-color": "#445566",
                "border-width": 2,
                "corner-radius": 20,
                "shadow-intensity": 0,
                "font-scale": 120,
                "row-density": "compact",
            }
        )
        css = appearance.build_panel_css(settings)
        self.assertIn("background-color: rgba(16, 32, 48, 0.80)", css)
        self.assertIn("border-radius: 20px", css)
        self.assertIn("border-width: 2px", css)
        self.assertIn("border-color: #445566", css)
        self.assertIn("box-shadow: none", css)
        self.assertIn(".portap-list row:selected { background-color: #5294e2; color: #ffffff", css)
        self.assertIn("window.portap-panel { color: #f0f0f0; }", css)
        self.assertIn("font-size: 120%", css)
        self.assertIn("padding: 4px 10px", css)

    def test_opacidad_sin_color_usa_el_del_tema(self) -> None:
        settings = dict(DEFAULTS)
        settings["bg-opacity"] = 70
        css = appearance.build_panel_css(settings)
        self.assertIn("alpha(@theme_bg_color, 0.70)", css)

    def test_ajustes_fuera_de_rango_se_recortan(self) -> None:
        settings = dict(DEFAULTS)
        settings.update({"corner-radius": 999, "font-scale": 5, "border-width": -3})
        css = appearance.build_panel_css(settings)
        self.assertIn("border-radius: 28px", css)
        self.assertIn("font-size: 80%", css)
        self.assertIn("border-width: 0px", css)

    def test_css_es_valido_para_gtk(self) -> None:
        """GTK3 debe poder cargar todo el CSS (un error invalida el proveedor)."""
        import gi

        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk

        for css in (
            appearance.build_panel_css(dict(DEFAULTS)),
            appearance.build_settings_css(dict(DEFAULTS)),
        ):
            provider = Gtk.CssProvider()
            provider.load_from_data(css.encode("utf-8"))  # lanza GLib.Error si falla

    def test_css_de_ajustes(self) -> None:
        css = appearance.build_settings_css(dict(DEFAULTS))
        self.assertIn("undershoot", css)
        self.assertIn(".portap-sidebar", css)


if __name__ == "__main__":
    unittest.main()
