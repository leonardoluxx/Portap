"""Geometría del panel: recordar posición y arrastrar."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))

from portap.panel import clamp_position  # noqa: E402


class ClampPositionTest(unittest.TestCase):
    AREA = (0, 32, 1920, 1048)  # x, y, ancho, alto útil (con barra superior)

    def test_posicion_dentro_del_area_se_respeta(self) -> None:
        self.assertEqual(clamp_position(300, 200, *self.AREA, 660, 540), (300, 200))

    def test_se_ajusta_si_queda_fuera(self) -> None:
        # Guardada en un monitor más grande que ya no existe
        self.assertEqual(clamp_position(5000, 4000, *self.AREA, 660, 540), (1260, 540))

    def test_coordenadas_negativas(self) -> None:
        self.assertEqual(clamp_position(-200, -50, *self.AREA, 660, 540), (0, 32))

    def test_panel_mas_grande_que_el_area(self) -> None:
        x, y = clamp_position(100, 100, *self.AREA, 4000, 4000)
        self.assertEqual((x, y), (0, 32))

    def test_area_con_origen_desplazado(self) -> None:
        # Segundo monitor a la derecha
        self.assertEqual(clamp_position(1800, 100, 1920, 0, 1920, 1080, 660, 540), (1920, 100))


if __name__ == "__main__":
    unittest.main()
