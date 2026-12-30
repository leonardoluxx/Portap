"""Cobertura de traducciones: todo tr("…") y todo texto de la especificación
de ajustes debe tener entrada en el diccionario inglés."""

from __future__ import annotations

import ast
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))

from portap import i18n  # noqa: E402
from portap.settings_spec import CATEGORIES  # noqa: E402

SOURCES = [
    ROOT / "lib" / "portap" / "panel.py",
    ROOT / "lib" / "portap" / "settings_window.py",
    ROOT / "lib" / "portap" / "settings_spec.py",
    ROOT / "lib" / "portap" / "panel_main.py",
    ROOT / "lib" / "portap" / "settings_main.py",
    ROOT / "lib" / "portap" / "cli.py",
]


def _tr_literals(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = ""
        if isinstance(func, ast.Name):
            name = func.id
        elif isinstance(func, ast.Attribute):
            name = func.attr
        if name != "tr" or not node.args:
            continue
        arg = node.args[0]
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            found.add(arg.value)
    return found


class TranslationCoverageTest(unittest.TestCase):
    def test_literales_tr_traducidos(self) -> None:
        literals: set[str] = set()
        for path in SOURCES:
            if path.exists():
                literals |= _tr_literals(path)
        missing = sorted(text for text in literals if text not in i18n._EN)
        self.assertEqual(missing, [], f"faltan traducciones: {missing}")

    def test_etiquetas_de_la_especificacion_traducidas(self) -> None:
        missing = []
        for category in CATEGORIES:
            if category["title"] not in i18n._EN:
                missing.append(category["title"])
            for row in category["rows"]:
                for field in ("label", "help", "title", "placeholder", "value"):
                    value = row.get(field)
                    if value and value not in i18n._EN:
                        missing.append(value)
                for _value, label in row.get("choices", []):
                    if label not in i18n._EN:
                        missing.append(label)
        self.assertEqual(missing, [], f"faltan traducciones: {missing}")

    def test_paleta_de_colores_traducida(self) -> None:
        from portap import appearance

        missing = [name for name, _color in appearance.ACCENT_PALETTE if name not in i18n._EN]
        self.assertEqual(missing, [], f"faltan traducciones de colores: {missing}")

    def test_idioma_y_fallback(self) -> None:
        try:
            i18n.set_language("en")
            self.assertEqual(i18n.tr("Ajustes"), "Settings")
            i18n.set_language("es")
            self.assertEqual(i18n.tr("Ajustes"), "Ajustes")
            i18n.set_language("fr")  # no soportado -> español
            self.assertEqual(i18n.get_language(), "es")
            i18n.set_language("en")
            self.assertEqual(i18n.tr("texto inexistente"), "texto inexistente")
        finally:
            i18n.set_language("es")


if __name__ == "__main__":
    unittest.main()
