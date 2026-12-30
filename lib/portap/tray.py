"""Icono de bandeja para Portap.

Implementación principal con ``Gtk.StatusIcon`` (bandeja clásica de X11, la
que usa Cinnamon en Linux Mint): mostrar y ocultar con ``set_visible`` funciona
de verdad, mientras que el indicador de ``AyatanaAppIndicator3`` se registra en
el bus de sesión y el panel lo sigue mostrando aunque se ponga en PASSIVE.

Si ``Gtk.StatusIcon`` no existe (GTK sin esa clase) se usa el indicador de
Ayatana como respaldo. El menú evita acciones destructivas: vaciar el historial
se hace desde el panel o desde Ajustes, donde hay confirmación.
"""

from __future__ import annotations

import warnings

from . import i18n

# Gtk.StatusIcon está marcado como obsoleto en GTK 3 pero es la API que la
# bandeja de Cinnamon muestra y oculta de forma fiable.
warnings.filterwarnings(
    "ignore", category=DeprecationWarning, message=r".*Gtk\.StatusIcon.*"
)


class TrayIcon:
    def __init__(self, panel_window, client, log=print) -> None:
        self.window = panel_window
        self.client = client
        self.log = log
        self.icon = None  # Gtk.StatusIcon (principal)
        self.indicator = None  # AyatanaAppIndicator3 (respaldo)
        self._private_item = None
        self._menu = None
        self._appindicator = None
        self._syncing = False
        self._last_private: bool | None = None

    @staticmethod
    def available() -> bool:
        try:
            import gi

            gi.require_version("Gtk", "3.0")
            from gi.repository import Gtk

            if hasattr(Gtk, "StatusIcon"):
                return True
        except Exception:
            pass
        try:
            import gi

            gi.require_version("AyatanaAppIndicator3", "0.1")
            from gi.repository import AyatanaAppIndicator3  # noqa: F401

            return True
        except Exception:
            return False

    # ------------------------------------------------------------------ inicio
    def start(self) -> bool:
        if self.icon is not None:
            try:
                self.icon.set_visible(True)
            except Exception:
                pass
            return True
        if self.indicator is not None:
            return True
        try:
            import gi

            gi.require_version("Gtk", "3.0")
            from gi.repository import Gtk

            if hasattr(Gtk, "StatusIcon"):
                return self._start_status_icon(Gtk)
        except Exception as exc:
            self.log(f"bandeja Gtk.StatusIcon no disponible: {exc!r}")
        return self._start_appindicator()

    def _start_status_icon(self, Gtk) -> bool:
        try:
            icon = Gtk.StatusIcon()
            icon.set_from_icon_name("portap")
            icon.set_title("Portap")
            icon.set_tooltip_text("Portap")
            icon.connect("activate", self._on_activate)
            icon.connect("popup-menu", self._on_popup_menu)
            icon.set_visible(True)
            self.icon = icon
            self._last_private = None
            self.sync()
            return True
        except Exception as exc:
            self.log(f"no se pudo crear el icono de bandeja: {exc!r}")
            self.icon = None
            return False

    def _start_appindicator(self) -> bool:
        try:
            import gi

            gi.require_version("AyatanaAppIndicator3", "0.1")
            from gi.repository import AyatanaAppIndicator3 as AppIndicator

            indicator = AppIndicator.Indicator.new(
                "portap",
                "portap",
                AppIndicator.IndicatorCategory.APPLICATION_STATUS,
            )
            indicator.set_title("Portap")
            indicator.set_status(AppIndicator.IndicatorStatus.ACTIVE)
            indicator.set_icon("portap")
            indicator.set_menu(self._ensure_menu())
            self.indicator = indicator
            self._appindicator = AppIndicator
            self._last_private = None
            self.sync()
            return True
        except Exception as exc:
            self.log(f"no se pudo crear el icono de bandeja: {exc!r}")
            self.indicator = None
            return False

    def stop(self) -> None:
        if self.icon is not None:
            try:
                self.icon.set_visible(False)
            except Exception:
                pass
        if self.indicator is not None and self._appindicator is not None:
            try:
                self.indicator.set_status(self._appindicator.IndicatorStatus.PASSIVE)
            except Exception:
                pass
        self.icon = None
        self.indicator = None
        self._private_item = None
        self._menu = None
        self._appindicator = None
        self._last_private = None

    # ------------------------------------------------------------------- menú
    def _ensure_menu(self):
        """Crea el menú de la bandeja (o lo devuelve si ya existe)."""
        if self._menu is not None:
            return self._menu
        try:
            import gi

            gi.require_version("Gtk", "3.0")
            from gi.repository import Gtk
        except Exception:
            return None
        menu = Gtk.Menu()

        open_item = Gtk.MenuItem(label=i18n.tr("Abrir el historial"))
        open_item.connect("activate", lambda *_: self._open_history())
        menu.append(open_item)

        self._private_item = Gtk.CheckMenuItem(label=i18n.tr("Modo privado"))
        self._private_item.connect("toggled", self._on_private_toggled)
        menu.append(self._private_item)

        settings_item = Gtk.MenuItem(label=i18n.tr("Ajustes"))
        settings_item.connect("activate", lambda *_: self._open_settings())
        menu.append(settings_item)

        menu.show_all()
        self._menu = menu
        return menu

    def _on_activate(self, _icon) -> None:
        self._open_history()

    def _on_popup_menu(self, icon, button, activate_time) -> None:
        menu = self._ensure_menu()
        if menu is None:
            return
        self.sync()
        try:
            from gi.repository import Gtk

            menu.popup(
                None, None, Gtk.StatusIcon.position_menu, icon, button, activate_time
            )
        except Exception:
            try:
                menu.popup(None, None, None, None, button, activate_time)
            except Exception as exc:
                self.log(f"no se pudo abrir el menú de bandeja: {exc!r}")

    def _open_history(self) -> None:
        if self.window is not None:
            try:
                self.window.show_panel()
            except Exception as exc:
                self.log(f"no se pudo abrir el panel: {exc!r}")

    def _open_settings(self) -> None:
        if self.window is not None:
            try:
                self.window.open_settings()
            except Exception as exc:
                self.log(f"no se pudieron abrir los ajustes: {exc!r}")

    def _on_private_toggled(self, item) -> None:
        if self._syncing:
            return
        try:
            self.client.set_private(bool(item.get_active()))
        except Exception:
            pass

    # ------------------------------------------------------------------ estado
    def _apply_icon(self, icon_name: str, title: str) -> None:
        if self.icon is not None:
            try:
                self.icon.set_from_icon_name(icon_name)
            except Exception:
                pass
            try:
                self.icon.set_tooltip_text(title)
            except Exception:
                pass
        if self.indicator is not None:
            try:
                self.indicator.set_icon(icon_name)
            except Exception:
                pass
            try:
                self.indicator.set_title(title)
            except Exception:
                pass

    def sync(self) -> None:
        """Refleja el estado del modo privado en el menú y en el icono."""
        if self._private_item is None and self.indicator is None and self.icon is None:
            return
        try:
            status = self.client.status()
            is_private = bool(status.get("private_mode"))
        except Exception:
            return
        if self._private_item is not None:
            self._syncing = True
            try:
                self._private_item.set_active(is_private)
            finally:
                self._syncing = False
        if self._last_private != is_private:
            self._last_private = is_private
            icon = "portap-private" if is_private else "portap"
            title = "Portap — modo privado" if is_private else "Portap"
            self._apply_icon(icon, title)

    def rebuild(self) -> None:
        """Recrea el menú (p. ej. tras cambiar el idioma)."""
        if self._menu is not None:
            try:
                self._menu.destroy()
            except Exception:
                pass
        self._menu = None
        self._private_item = None
        self._last_private = None
        if self.indicator is not None:
            self.stop()
            self.start()
        else:
            self.sync()
