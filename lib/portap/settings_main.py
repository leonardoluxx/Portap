"""Proceso de la ventana de Ajustes de Portap (instancia única)."""

from __future__ import annotations

import argparse
import signal
import sys

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")

from gi.repository import Gio, GLib, Gtk  # noqa: E402

from .client import SETTINGS_BUS_NAME, SETTINGS_INTERFACE, SETTINGS_OBJECT_PATH
from .settings_window import SettingsWindow

INTROSPECTION = """
<node>
  <interface name="org.portap.Settings">
    <method name="Present"/>
  </interface>
</node>
"""


def _existing_instance() -> bool:
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        reply = bus.call_sync(
            "org.freedesktop.DBus",
            "/org/freedesktop/DBus",
            "org.freedesktop.DBus",
            "NameHasOwner",
            GLib.Variant("(s)", (SETTINGS_BUS_NAME,)),
            GLib.VariantType("(b)"),
            Gio.DBusCallFlags.NONE,
            800,
            None,
        )
        if not reply.unpack()[0]:
            return False
        bus.call_sync(
            SETTINGS_BUS_NAME,
            SETTINGS_OBJECT_PATH,
            SETTINGS_INTERFACE,
            "Present",
            None,
            None,
            Gio.DBusCallFlags.NONE,
            800,
            None,
        )
        return True
    except GLib.Error:
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="portap-settings", description=__doc__)
    parser.add_argument("--category", default="")
    args = parser.parse_args(argv)

    if not Gtk.init_check(sys.argv[:1])[0]:
        print("portap-settings: no hay servidor X11 disponible.", file=sys.stderr)
        return 2
    if _existing_instance():
        return 0

    window = SettingsWindow(focus_category=args.category or None)
    window.connect("destroy", Gtk.main_quit)

    def on_method(
        connection, sender, object_path, interface_name, method_name, params, invocation
    ):
        if method_name == "Present":
            window.present()
        invocation.return_value(None)

    bus_owner = Gio.bus_own_name(
        Gio.BusType.SESSION,
        SETTINGS_BUS_NAME,
        Gio.BusNameOwnerFlags.NONE,
        lambda connection, _name: connection.register_object(
            SETTINGS_OBJECT_PATH,
            Gio.DBusNodeInfo.new_for_xml(INTROSPECTION).interfaces[0],
            on_method,
            None,
            None,
        ),
        None,
        None,
    )
    signal.signal(signal.SIGINT, lambda *_: Gtk.main_quit())
    signal.signal(signal.SIGTERM, lambda *_: Gtk.main_quit())
    window.show_all()
    window.present()
    Gtk.main()
    Gio.bus_unown_name(bus_owner)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
