"""Política de confirmación de acciones destructivas.

- Por defecto (`confirm-delete`) hay que confirmar antes de borrar uno o todo.
- El ajuste permite desactivarlo (y el diálogo tiene «No volver a preguntar»).
- El esquema GSettings declara la clave con su tipo y valor por defecto.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))

from portap import dialogs  # noqa: E402
from portap.config import DEFAULTS, TYPES  # noqa: E402
from portap.settings_spec import all_config_keys  # noqa: E402


class ConfirmPolicyTest(unittest.TestCase):
    def test_por_defecto_pide_confirmacion(self) -> None:
        self.assertIn("confirm-delete", DEFAULTS)
        self.assertIs(DEFAULTS["confirm-delete"], True)
        self.assertEqual(TYPES["confirm-delete"], "b")
        self.assertTrue(dialogs.requires_confirmation(dict(DEFAULTS)))
        self.assertTrue(dialogs.requires_confirmation({}))

    def test_se_puede_desactivar(self) -> None:
        self.assertFalse(dialogs.requires_confirmation({"confirm-delete": False}))

    def test_aparece_en_la_ventana_de_ajustes(self) -> None:
        self.assertIn("confirm-delete", all_config_keys())

    def test_esquema_gsettings(self) -> None:
        xml = (ROOT / "data" / "org.portap.clipboard.gschema.xml").read_text(
            encoding="utf-8"
        )
        self.assertIn('<key name="confirm-delete" type="b">', xml)
        block = xml.split('<key name="confirm-delete"', 1)[1].split("</key>", 1)[0]
        self.assertIn("<default>true</default>", block)

    def test_esquema_cubre_todas_las_claves(self) -> None:
        xml = (ROOT / "data" / "org.portap.clipboard.gschema.xml").read_text(
            encoding="utf-8"
        )
        import re

        declared = dict(
            re.findall(r'<key name="([^"]+)" type="([^"]+)">', xml)
        )
        self.assertEqual(set(declared), set(DEFAULTS))
        for key, gtype in TYPES.items():
            self.assertEqual(declared[key], gtype, key)


if __name__ == "__main__":
    unittest.main()
