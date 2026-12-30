"""Pruebas reales de X11: XTEST disponible y pegado inyectado en una ventana
propia (para no escribir en la ventana del usuario).

Requiere sesión X11 ($DISPLAY). Si no se consigue el foco en la ventana de
prueba, las pruebas de inyección se saltan en vez de teclear a ciegas.
"""

from __future__ import annotations

import os
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))

SKIP = os.environ.get("DISPLAY") is None


@unittest.skipIf(SKIP, "requiere sesión X11 ($DISPLAY)")
class X11Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gdk, Gtk

        Gtk.init_check(sys.argv[:1])
        cls.Gtk = Gtk
        cls.Gdk = Gdk
        from portap import x11

        cls.x11 = x11

    def test_xtest_disponible(self) -> None:
        inst = self.x11.instance()
        self.assertTrue(inst.ok, "libX11 no disponible")
        self.assertTrue(inst.xtest, "la extensión XTEST no está activa")

    def test_ventana_activa_legible(self) -> None:
        target = self.x11.active_window()
        # Sin ventanas activas puede ser 0, pero con sesión debe haber alguna
        self.assertTrue(target.valid, "no se pudo leer _NET_ACTIVE_WINDOW")
        self.assertTrue(target.wm_class or target.title)

    def test_pegado_inyectado_en_ventana_propia(self) -> None:
        from tests.screenlock import screen_locked

        if screen_locked():
            self.skipTest("pantalla bloqueada: no se puede probar el pegado con XTEST")
        Gtk, Gdk, x11 = self.Gtk, self.Gdk, self.x11
        marker = "clipmint-xtest-ok"
        clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        clipboard.set_text(marker, -1)
        clipboard.store()

        window = Gtk.Window(title="clipmint-xtest-scratch")
        entry = Gtk.Entry()
        window.add(entry)
        window.set_default_size(320, 80)
        window.show_all()
        window.present()
        window.get_window().focus(0)

        own_id = int(window.get_window().get_xid())
        deadline = time.time() + 3.0
        focused = False
        while time.time() < deadline:
            while Gtk.events_pending():
                Gtk.main_iteration_do(False)
            if x11.instance().active_window_id() == own_id:
                focused = True
                break
            time.sleep(0.05)
        if not focused:
            window.destroy()
            self.skipTest("no se pudo activar la ventana de prueba (WM ocupado)")

        self.assertTrue(x11.send_paste("ctrl-v"))
        deadline = time.time() + 2.0
        while time.time() < deadline and entry.get_text() != marker:
            while Gtk.events_pending():
                Gtk.main_iteration_do(False)
            time.sleep(0.05)
        text = entry.get_text()
        window.destroy()
        self.assertEqual(text, marker)


if __name__ == "__main__":
    unittest.main(verbosity=2)
