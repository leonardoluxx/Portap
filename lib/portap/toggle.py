"""Abrir/ocultar el panel de Portap (es lo que ejecuta el atajo Super+V).

Si el panel ya está registrado en D-Bus, pide `Toggle`. Si no, arranca el
proceso del panel con --show. Pensado para responder en milisegundos.
"""

from __future__ import annotations

import subprocess
import sys

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

import time

from . import paths
from .client import PANEL_BUS_NAME, PANEL_INTERFACE, PANEL_OBJECT_PATH, DaemonClient


def _panel_owner(bus: Gio.DBusConnection) -> bool:
    reply = bus.call_sync(
        "org.freedesktop.DBus",
        "/org/freedesktop/DBus",
        "org.freedesktop.DBus",
        "NameHasOwner",
        GLib.Variant("(s)", (PANEL_BUS_NAME,)),
        GLib.VariantType("(b)"),
        Gio.DBusCallFlags.NONE,
        1000,
        None,
    )
    return bool(reply.unpack()[0])


def _toggle(bus: Gio.DBusConnection) -> bool:
    try:
        bus.call_sync(
            PANEL_BUS_NAME,
            PANEL_OBJECT_PATH,
            PANEL_INTERFACE,
            "Toggle",
            None,
            None,
            Gio.DBusCallFlags.NONE,
            2000,
            None,
        )
        return True
    except GLib.Error:
        return False


def _spawn_panel() -> None:
    argv = paths.spawn_command("--panel") + ["--show"]
    subprocess.Popen(
        argv,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def _ensure_daemon(timeout: float = 2.0) -> None:
    """Si el servicio no está en el bus, se arranca (así el panel nunca sale vacío)."""
    client = DaemonClient()
    if client.ping():
        return
    launcher = paths.launcher_path("portapd")
    if launcher:
        argv = [launcher]
    else:
        argv = [sys.executable, "-c", "import sys; sys.path.insert(0, %r); from portap.daemon import main; main([])" % str(paths._lib_dir())]
    try:
        subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError:
        return
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(0.1)
        if client.ping():
            return


def toggle_panel() -> int:
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    if _panel_owner(bus) and _toggle(bus):
        _ensure_daemon()
        return 0
    _ensure_daemon()
    _spawn_panel()
    return 0


def main() -> int:
    return toggle_panel()


if __name__ == "__main__":
    raise SystemExit(main())
