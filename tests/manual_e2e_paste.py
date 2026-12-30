#!/usr/bin/env python3
"""Verificación manual de extremo a extremo del pegado automático de Portap.

No forma parte de la suite automática porque mueve el foco y abre ventanas.
Reproduce el flujo del usuario:

  1. copia un texto (dueño del portapapeles = este proceso),
  2. abre una ventana con un campo de texto y le da el foco,
  3. lanza `portap` (lo mismo que hace Super+V),
  4. pulsa Enter en el panel con XTEST (como haría el usuario),
  5. comprueba que el texto aparece en el campo sin pulsar Ctrl+V.

Requisitos: servicio en marcha, panel disponible (install-dev.sh), DISPLAY.
Uso:  python3 tests/manual_e2e_paste.py
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")

from gi.repository import Gdk, Gtk  # noqa: E402

from portap import paths, x11  # noqa: E402
from portap.config import Config  # noqa: E402


def pump(seconds: float) -> None:
    end = time.time() + seconds
    while time.time() < end:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.02)


def _toggle() -> None:
    launcher = shutil.which("portap") or str(ROOT / "bin" / "portap")
    env = dict(os.environ)
    env["PORTAP_LIB"] = str(ROOT / "lib")
    subprocess.run([launcher], check=False, env=env)


def main() -> int:
    if not os.environ.get("DISPLAY"):
        print("necesita DISPLAY")
        return 2
    Gtk.init_check(sys.argv[:1])
    config = Config()
    if not bool(config.get("paste-auto")):
        print("paste-auto está desactivado: actívalo para esta prueba")
        return 2
    if not x11.xtest_available():
        print("XTEST no disponible")
        return 2

    marker = f"pegado-automatico-{uuid.uuid4().hex[:6]}"
    clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
    clipboard.set_text(marker, -1)
    pump(0.9)  # deja que el servicio lo registre

    window = Gtk.Window(title="portap-e2e-scratch")
    entry = Gtk.Entry()
    window.add(entry)
    window.set_default_size(420, 90)
    window.show_all()
    window.present()
    window.get_window().focus(0)
    own_id = int(window.get_window().get_xid())
    deadline = time.time() + 3
    while time.time() < deadline:
        pump(0.05)
        if x11.instance().active_window_id() == own_id:
            break
    else:
        print("no se pudo dar el foco a la ventana de prueba")
        return 1

    _toggle()
    pump(1.0)  # el panel se muestra y recuerda esta ventana

    if not x11.send_key("Return"):
        print("no se pudo inyectar Return en el panel")
        return 1
    pump(1.8)  # copiar + verificar + ocultar + reactivar ventana + Ctrl+V

    text = entry.get_text()
    window.destroy()
    _toggle()  # por si quedó visible
    if text == marker:
        print(f"OK: pegado automático verificado (texto pegado: {text!r})")
        return 0
    print(f"FALLO: el campo contiene {text!r}, se esperaba {marker!r}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
