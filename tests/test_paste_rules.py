"""Pruebas unitarias de la lógica del pegado automático (sin X11)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))

from portap.paste_rules import (  # noqa: E402
    TargetWindow,
    plan_paste,
    resolve_modifier,
    window_excluded,
)

BASE = {
    "paste-auto": True,
    "paste-mode": "auto",
    "exclude-windows": [],
}
EDITOR = TargetWindow(1000, "gedit Gedit", "nota.txt")
TERMINAL = TargetWindow(2000, "gnome-terminal-server Gnome-terminal", "bash")


class ResolveModifierTest(unittest.TestCase):
    def test_modo_explicito(self) -> None:
        self.assertEqual(resolve_modifier("ctrl-v", "gnome-terminal-server"), "ctrl-v")
        self.assertEqual(resolve_modifier("ctrl-shift-v", "gedit"), "ctrl-shift-v")

    def test_auto_terminiales(self) -> None:
        for wm in ("gnome-terminal-server", "xterm", "tilix", "Alacritty"):
            self.assertEqual(resolve_modifier("auto", wm), "ctrl-shift-v", wm)

    def test_auto_no_terminal(self) -> None:
        for wm in ("gedit", "firefox", "code"):
            self.assertEqual(resolve_modifier("auto", wm), "ctrl-v", wm)

    def test_modo_desconocido_cae_a_auto(self) -> None:
        self.assertEqual(resolve_modifier("raro", "gedit"), "ctrl-v")


class WindowExcludedTest(unittest.TestCase):
    def test_coincide_por_clase(self) -> None:
        self.assertTrue(window_excluded(["keepassxc"], "keepassxc KeePassXC", ""))

    def test_coincide_por_titulo_sin_mayusculas(self) -> None:
        self.assertTrue(window_excluded(["Banco"], "firefox Firefox", "Mi BANCO online"))

    def test_no_coincide(self) -> None:
        self.assertFalse(window_excluded(["keepassxc"], "gedit Gedit", "notas.txt"))

    def test_lista_vacia_no_excluye(self) -> None:
        self.assertFalse(window_excluded([], "gedit", "x"))
        self.assertFalse(window_excluded([""], "gedit", "x"))


class PlanPasteTest(unittest.TestCase):
    def test_plan_ok_editor(self) -> None:
        plan = plan_paste(BASE, EDITOR, xtest_available=True)
        self.assertTrue(plan.enabled)
        self.assertEqual(plan.modifier, "ctrl-v")
        self.assertEqual(plan.reason, "ok")

    def test_plan_ok_terminal(self) -> None:
        plan = plan_paste(BASE, TERMINAL, xtest_available=True)
        self.assertTrue(plan.enabled)
        self.assertEqual(plan.modifier, "ctrl-shift-v")

    def test_desactivado_por_ajuste(self) -> None:
        settings = dict(BASE, **{"paste-auto": False})
        plan = plan_paste(settings, EDITOR, xtest_available=True)
        self.assertFalse(plan.enabled)
        self.assertEqual(plan.reason, "desactivado")

    def test_sin_xtest(self) -> None:
        plan = plan_paste(BASE, EDITOR, xtest_available=False)
        self.assertFalse(plan.enabled)
        self.assertEqual(plan.reason, "sin-XTEST")

    def test_sin_ventana_destino(self) -> None:
        plan = plan_paste(BASE, None, xtest_available=True)
        self.assertFalse(plan.enabled)
        self.assertEqual(plan.reason, "sin-ventana-destino")
        plan = plan_paste(BASE, TargetWindow(), xtest_available=True)
        self.assertFalse(plan.enabled)

    def test_no_pega_en_su_propia_ventana(self) -> None:
        plan = plan_paste(BASE, EDITOR, xtest_available=True, own_window_id=1000)
        self.assertFalse(plan.enabled)
        self.assertEqual(plan.reason, "ventana-propia")

    def test_ventana_excluida(self) -> None:
        settings = dict(BASE, **{"exclude-windows": ["gedit"]})
        plan = plan_paste(settings, EDITOR, xtest_available=True)
        self.assertFalse(plan.enabled)
        self.assertEqual(plan.reason, "ventana-excluida")


if __name__ == "__main__":
    unittest.main()
