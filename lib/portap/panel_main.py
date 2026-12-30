"""Proceso del panel de Portap (ventana GTK residente, oculta hasta mostrarse).

Se registra en D-Bus como org.portap.Panel para que `portap` (atajo Super+V)
pueda alternar su visibilidad sin volver a arrancar el proceso.
"""

from __future__ import annotations

import argparse
import signal
import sys

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")

from gi.repository import Gio, GLib, Gtk  # noqa: E402

from .client import PANEL_BUS_NAME, PANEL_INTERFACE, PANEL_OBJECT_PATH, DaemonClient
from .config import Config
from .panel import PanelWindow
from .tray import TrayIcon

INTROSPECTION = """
<node>
  <interface name="org.portap.Panel">
    <method name="Toggle"/>
    <method name="Show"/>
    <method name="Hide"/>
    <method name="Present"/>
    <method name="IsVisible">
      <arg type="b" name="visible" direction="out"/>
    </method>
  </interface>
</node>
"""


class PanelApp:
    def __init__(self, show_on_start: bool, verbose: bool = False) -> None:
        self.verbose = verbose
        self.show_on_start = show_on_start
        self.window = PanelWindow()
        self.config = Config()
        self.loop = GLib.MainLoop()
        self._connection: Gio.DBusConnection | None = None
        self._name_id = 0
        self.tray = TrayIcon(self.window, DaemonClient(), log=self._log)
        self._tray_enabled = False

    def _log(self, message: str) -> None:
        if self.verbose:
            print(f"[panel] {message}", flush=True)

    def _on_bus_acquired(self, connection, name) -> None:
        self._connection = connection
        node = Gio.DBusNodeInfo.new_for_xml(INTROSPECTION)
        connection.register_object(
            PANEL_OBJECT_PATH, node.interfaces[0], self._on_method_call, None, None
        )
        self._log(f"panel listo en {PANEL_OBJECT_PATH}")

    def _on_name_lost(self, connection, name) -> None:
        if connection is None:
            print("panel: sin bus de sesión", file=sys.stderr)
            self.loop.quit()

    def _on_method_call(
        self, connection, sender, object_path, interface_name, method_name, params, invocation
    ) -> None:
        if method_name == "Toggle":
            self.window.toggle()
            invocation.return_value(None)
        elif method_name == "Show":
            self.window.show_panel()
            invocation.return_value(None)
        elif method_name == "Hide":
            self.window.hide_panel()
            invocation.return_value(None)
        elif method_name == "Present":
            self.window.show_panel()
            invocation.return_value(None)
        elif method_name == "IsVisible":
            invocation.return_value(
                GLib.Variant("(b)", (bool(self.window.get_visible()),))
            )
        else:
            invocation.return_dbus_error("org.portap.Error.UnknownMethod", method_name)

    def _on_changed_signal(self) -> None:
        if self.window.get_visible():
            self.window.schedule_refresh()
        self.tray.sync()

    def _on_config_changed(self, key: str) -> None:
        if key == "show-tray-icon":
            self._apply_tray_setting()
        elif key == "language" and self._tray_enabled:
            self.tray.rebuild()

    def _apply_tray_setting(self) -> None:
        wanted = bool(self.config.get("show-tray-icon"))
        if wanted and not self._tray_enabled:
            self._tray_enabled = self.tray.start()
            if not self._tray_enabled:
                self._log("bandeja del sistema no disponible; se continúa sin icono")
        elif not wanted and self._tray_enabled:
            self.tray.stop()
            self._tray_enabled = False

    def run(self) -> int:
        self._name_id = Gio.bus_own_name(
            Gio.BusType.SESSION,
            PANEL_BUS_NAME,
            Gio.BusNameOwnerFlags.NONE,
            self._on_bus_acquired,
            None,
            self._on_name_lost,
        )
        for sig in (signal.SIGINT, signal.SIGTERM):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, self._on_signal)
        try:
            DaemonClient().subscribe_changed(self._on_changed_signal)
        except Exception:
            pass
        self.config.on_change(self._on_config_changed)
        self._apply_tray_setting()
        if self.show_on_start:
            GLib.timeout_add(120, self._show_once)
        self.loop.run()
        self.tray.stop()
        if self._name_id:
            Gio.bus_unown_name(self._name_id)
        return 0

    def _show_once(self) -> bool:
        self.window.show_panel()
        return GLib.SOURCE_REMOVE

    def _on_signal(self) -> bool:
        self.loop.quit()
        return GLib.SOURCE_REMOVE


def _install_error_hook() -> None:
    """Cualquier excepción no capturada en un callback de GTK queda registrada."""
    import sys

    from .panel import log_error

    def _hook(exc_type, exc, _tb):
        log_error("callback", exc)

    sys.excepthook = _hook


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="portap --panel", description=__doc__)
    parser.add_argument("--show", action="store_true", help="mostrar al arrancar")
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args(argv)

    if not Gtk.init_check(sys.argv[:1])[0]:
        print("portap: no hay servidor X11 disponible ($DISPLAY).", file=sys.stderr)
        return 2
    _install_error_hook()
    return PanelApp(show_on_start=args.show, verbose=args.verbose).run()
