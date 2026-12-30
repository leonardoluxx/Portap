"""Detección de pantalla bloqueada para pruebas que necesitan foco real.

Si el salvapantallas de Cinnamon está activo (sesión bloqueada), XTEST no
entrega los eventos a las ventanas de prueba y los arrastres o el pegado
sintético fallan sin que el código tenga un problema. Estas pruebas se saltan
en ese caso.
"""

from __future__ import annotations


def screen_locked() -> bool:
    try:
        import gi

        gi.require_version("Gio", "2.0")
        from gi.repository import Gio, GLib
    except Exception:
        return False
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    except Exception:
        return False
    for name, path in (
        ("org.cinnamon.ScreenSaver", "/org/cinnamon/ScreenSaver"),
        ("org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver"),
    ):
        try:
            reply = bus.call_sync(
                name,
                path,
                name,
                "GetActive",
                None,
                GLib.VariantType("(b)"),
                Gio.DBusCallFlags.NONE,
                500,
                None,
            )
            if reply.unpack()[0]:
                return True
        except Exception:
            continue
    return False
