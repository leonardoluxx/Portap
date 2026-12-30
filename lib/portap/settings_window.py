"""Ventana de Ajustes de Portap (GTK3), generada desde settings_spec.CATEGORIES.

Cada cambio se escribe al instante en GSettings y el demonio, el panel y esta
ventana lo aplican en caliente (todos escuchan la señal 'changed'). Las
acciones (exportar, importar, vaciar) van por D-Bus al demonio.
"""

from __future__ import annotations

import json
import shutil
import sys
import threading
import time
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Pango", "1.0")

from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

from . import (
    __version__,
    appearance,
    autostart,
    crypto,
    dialogs,
    i18n,
    keybindings,
    paths,
    profiles,
    updater,
    x11,
)
from .format import human_size
from .client import DaemonClient, DaemonError, DaemonUnavailable
from .config import Config
from .settings_spec import CATEGORIES

MODIFIER_KEYSYM_NAMES = {
    "Shift_L",
    "Shift_R",
    "Control_L",
    "Control_R",
    "Alt_L",
    "Alt_R",
    "Super_L",
    "Super_R",
    "Meta_L",
    "Meta_R",
    "ISO_Level3_Shift",
    "Num_Lock",
    "Caps_Lock",
}



class SettingsWindow(Gtk.Window):
    def __init__(self, focus_category: str | None = None) -> None:
        super().__init__(title="Portap — Ajustes")
        self.config = Config()
        i18n.set_language(self.config.language())
        self.client = DaemonClient()
        self._status: dict = {}
        # Mientras se construyen los widgets no deben escribir nada: un
        # Gtk.SpinButton puede emitir value-changed al crearse y guardaría el
        # valor mínimo del rango en GSettings. Se levanta la bandera hasta que
        # la ventana esté construida y sincronizada.
        self._updating = True
        self._sync_cbs: list = []
        self._status_cbs: list = []
        self._search_index: dict[str, list[tuple[Gtk.Widget, str]]] = {}
        self._search_matches: dict[str, int] = {}
        self._group_cards: list[tuple[Gtk.Widget, list[Gtk.Widget]]] = []
        self._history_checks: list[tuple[str, Gtk.CheckButton]] = []
        self._history_buttons: dict[str, Gtk.Button] = {}
        self._history_refresh_source = 0
        self._destroyed = False
        self._config_handler: int | None = None
        self._dbus_subscription: int | None = None
        self._css_provider = Gtk.CssProvider()
        self.set_default_size(960, 660)
        self.set_size_request(760, 480)
        self.set_icon_name("portap")
        self.get_style_context().add_class("portap-settings")

        header = Gtk.HeaderBar()
        header.set_show_close_button(True)
        header.set_title("Portap")
        header.set_subtitle(i18n.tr("Ajustes"))
        self.set_titlebar(header)

        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(),
            self._css_provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )
        self._load_css()

        outer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self.add(outer)

        sidebar_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        sidebar_box.set_size_request(210, -1)
        self.settings_search = Gtk.SearchEntry()
        self.settings_search.set_placeholder_text(i18n.tr("Buscar ajustes…"))
        self.settings_search.set_margin_top(8)
        self.settings_search.set_margin_bottom(6)
        self.settings_search.set_margin_start(8)
        self.settings_search.set_margin_end(8)
        self.settings_search.connect("changed", self._on_settings_search_changed)
        sidebar_box.pack_start(self.settings_search, False, False, 0)

        sidebar_scroll = Gtk.ScrolledWindow()
        sidebar_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sidebar_scroll.set_vexpand(True)
        self.sidebar = Gtk.ListBox()
        # SINGLE (no BROWSE): la página solo cambia al hacer clic o con el
        # teclado, no al pasar el ratón por encima.
        self.sidebar.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.sidebar.get_style_context().add_class("portap-sidebar")
        sidebar_scroll.add(self.sidebar)
        sidebar_box.pack_start(sidebar_scroll, True, True, 0)
        outer.pack_start(sidebar_box, False, False, 0)

        self.stack = Gtk.Stack()
        self.stack.set_hexpand(True)
        outer.pack_start(self.stack, True, True, 0)

        self._pages: dict[str, Gtk.Widget] = {}
        for index, category in enumerate(CATEGORIES):
            page = self._build_page(category)
            self._pages[category["id"]] = page
            self.stack.add_named(page, category["id"])
            row = Gtk.ListBoxRow()
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            box.set_border_width(10)
            icon = Gtk.Image.new_from_icon_name(category["icon"], Gtk.IconSize.BUTTON)
            box.pack_start(icon, False, False, 0)
            label = Gtk.Label(label=i18n.tr(category["title"]))
            label.set_xalign(0.0)
            box.pack_start(label, True, True, 0)
            row.add(box)
            row.category_id = category["id"]
            self.sidebar.add(row)
            if index == 0:
                self.sidebar.select_row(row)
        self.sidebar.connect("row-activated", self._on_sidebar_activated)
        self.sidebar.connect("row-selected", self._on_sidebar_activated)

        if focus_category and focus_category in self._pages:
            for row in self.sidebar.get_children():
                if getattr(row, "category_id", "") == focus_category:
                    self.sidebar.select_row(row)
                    break
            # En __init__ los hijos del stack aún no están visibles: GtkStack
            # ignora set_visible_child_name. Se aplica en cuanto se muestre.
            GLib.idle_add(self._apply_focus_category, focus_category)

        self._config_handler = self.config.on_change(self._on_config_changed)
        try:
            self._dbus_subscription = self.client.subscribe_changed(
                self._refresh_status
            )
        except Exception:
            self._dbus_subscription = None
        self.connect("destroy", self._on_destroy)
        self._sync_all()
        self._refresh_status()
        self._updating = False

    def _on_destroy(self, _widget) -> None:
        """Evita que avisos posteriores toquen widgets ya destruidos."""
        self._destroyed = True
        if self._config_handler is not None:
            try:
                self.config.disconnect(self._config_handler)
            except Exception:
                pass
            self._config_handler = None
        if self._dbus_subscription is not None:
            try:
                self.client.bus.signal_unsubscribe(self._dbus_subscription)
            except Exception:
                pass
            self._dbus_subscription = None
        if self._history_refresh_source:
            try:
                GLib.source_remove(self._history_refresh_source)
            except Exception:
                pass
            self._history_refresh_source = 0

    # -- CSS --------------------------------------------------------------
    def _load_css(self) -> None:
        if self._destroyed:
            return
        try:
            self._css_provider.load_from_data(
                appearance.build_settings_css(self.config.snapshot()).encode("utf-8")
            )
        except GLib.Error as exc:
            print(f"portap-settings: CSS inválido: {exc.message}", file=sys.stderr)

    # -- construcción de páginas --------------------------------------------
    @staticmethod
    def _row_search_text(row_spec: dict) -> str:
        parts = [
            row_spec.get("label", ""),
            row_spec.get("help", ""),
            row_spec.get("title", ""),
            row_spec.get("placeholder", ""),
            row_spec.get("value", ""),
        ]
        parts += [label for _value, label in row_spec.get("choices", [])]
        parts.append(row_spec.get("key", ""))
        parts.append(row_spec.get("type", ""))
        text = " ".join(i18n.tr(str(part)) for part in parts if part)
        return " ".join(text.lower().split())

    def _apply_focus_category(self, category_id: str) -> bool:
        if category_id in self._pages:
            self.stack.set_visible_child_name(category_id)
        return GLib.SOURCE_REMOVE

    def _build_page(self, category: dict) -> Gtk.Widget:
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_border_width(14)
        entries: list[tuple[Gtk.Widget, str]] = []
        rows = category["rows"]
        idx = 0
        while idx < len(rows):
            row_spec = rows[idx]
            if row_spec["type"] == "about":
                about = self._build_about()
                box.pack_start(about, False, False, 0)
                entries.append(
                    (
                        about,
                        " ".join(
                            i18n.tr(text).lower()
                            for text in (
                                "Acerca de",
                                "Portap",
                                "Historial de portapapeles para Linux Mint Cinnamon",
                                "Versión",
                                "Desarrollado por leonardoluxx",
                                "Licencia MIT",
                                "Repositorio en GitHub",
                                "Compatibilidad",
                                "Wayland",
                                "X11",
                            )
                        ),
                    )
                )
                idx += 1
                continue
            group_name = row_spec.get("group")
            if group_name:
                group_specs = []
                while idx < len(rows) and rows[idx].get("group") == group_name:
                    group_specs.append(rows[idx])
                    idx += 1
                cols = 1
                for spec in group_specs:
                    if spec.get("cols"):
                        cols = max(1, int(spec["cols"]))
                        break
                card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
                card.get_style_context().add_class("portap-card")
                title = Gtk.Label(label=i18n.tr(group_name).upper())
                title.set_xalign(0.0)
                title.get_style_context().add_class("portap-card-title")
                card.pack_start(title, False, False, 0)
                grid = Gtk.Grid()
                grid.set_column_spacing(14)
                grid.set_row_spacing(6)
                grid.set_column_homogeneous(cols > 1)
                card.pack_start(grid, False, False, 0)
                card_widgets: list[Gtk.Widget] = []
                col = 0
                grid_row = 0
                for spec in group_specs:
                    widget = self._build_row(spec)
                    if widget is None:
                        continue
                    span = max(1, min(cols, int(spec.get("span", 1))))
                    if col + span > cols:
                        col = 0
                        grid_row += 1
                    grid.attach(widget, col, grid_row, span, 1)
                    col += span
                    if col >= cols:
                        col = 0
                        grid_row += 1
                    entries.append((widget, self._row_search_text(spec)))
                    card_widgets.append(widget)
                self._group_cards.append((card, card_widgets))
                box.pack_start(card, False, False, 0)
                continue
            widget = self._build_row(row_spec)
            if widget is not None:
                box.pack_start(widget, False, False, 0)
                entries.append((widget, self._row_search_text(row_spec)))
            idx += 1
        self._search_index[category["id"]] = entries
        scroller.add(box)
        return scroller

    def _on_settings_search_changed(self, entry) -> None:
        self._apply_settings_search(entry.get_text())

    def _apply_settings_search(self, query: str) -> None:
        """Filtra las filas visibles por texto y oculta tarjetas vacías."""
        words = [word for word in (query or "").lower().split() if word]
        for category_id, entries in self._search_index.items():
            matches = 0
            for widget, text in entries:
                visible = not words or all(word in text for word in words)
                widget.set_visible(visible)
                if visible:
                    matches += 1
            self._search_matches[category_id] = matches
        for card, widgets in self._group_cards:
            card.set_visible(not words or any(w.get_visible() for w in widgets))
        if words:
            for row in self.sidebar.get_children():
                category_id = getattr(row, "category_id", "")
                if self._search_matches.get(category_id, 0) > 0:
                    self.sidebar.select_row(row)
                    break

    def _row_frame(self, label_text: str, help_text: str, control: Gtk.Widget | None):
        frame = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        frame.get_style_context().add_class("portap-setting-row")
        frame.set_margin_top(2)
        frame.set_margin_bottom(2)
        frame.set_hexpand(True)

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        text_box.set_hexpand(True)
        text_box.set_valign(Gtk.Align.CENTER)
        label = Gtk.Label()
        label.set_markup(f"<b>{GLib.markup_escape_text(i18n.tr(label_text))}</b>")
        label.set_xalign(0.0)
        label.set_line_wrap(True)
        text_box.pack_start(label, False, False, 0)
        if help_text:
            helper = Gtk.Label(label=i18n.tr(help_text))
            helper.set_xalign(0.0)
            helper.set_line_wrap(True)
            helper.set_max_width_chars(56)
            helper.get_style_context().add_class("dim-label")
            text_box.pack_start(helper, False, False, 0)
        frame.pack_start(text_box, True, True, 0)
        if control is not None:
            control.set_valign(Gtk.Align.CENTER)
            frame.pack_start(control, False, False, 0)
        return frame

    def _build_row(self, spec: dict) -> Gtk.Widget | None:
        kind = spec["type"].replace("-", "_")
        builder = getattr(self, f"_row_{kind}", None)
        if builder is None:
            return None
        return builder(spec)

    def _row_switch(self, spec: dict) -> Gtk.Widget:
        key = spec["key"]
        switch = Gtk.Switch()
        switch.set_active(bool(self.config.get(key)))
        switch.set_halign(Gtk.Align.END)

        def on_active(widget, _param):
            if self._updating:
                return
            value = bool(widget.get_active())
            self.config.set(key, value)
            if key == "autostart":
                autostart.set_enabled(value)
            if key == "language":
                i18n.set_language(self.config.language())

        switch.connect("notify::active", on_active)
        self._sync_cbs.append(lambda: switch.set_active(bool(self.config.get(key))))
        return self._row_frame(spec["label"], spec.get("help", ""), switch)

    def _row_spin(self, spec: dict) -> Gtk.Widget:
        key = spec["key"]
        scale = int(spec.get("scale", 1)) or 1
        suffix = spec.get("suffix", "")
        adjustment = Gtk.Adjustment(
            value=int(self.config.get(key)) / scale,
            lower=spec["min"],
            upper=spec["max"],
            step_increment=spec["step"],
            page_increment=spec["step"] * 10,
            page_size=0,
        )
        spin = Gtk.SpinButton(adjustment=adjustment, climb_rate=1, digits=0)
        spin.set_numeric(True)
        spin.set_width_chars(7)

        control = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        control.pack_start(spin, False, False, 0)
        if suffix:
            unit = Gtk.Label(label=suffix)
            unit.get_style_context().add_class("dim-label")
            control.pack_start(unit, False, False, 0)

        def on_value(widget):
            if self._updating:
                return
            raw = int(round(widget.get_value())) * scale
            if raw != int(self.config.get(key)):
                self.config.set(key, max(0, raw))

        spin.connect("value-changed", on_value)
        self._sync_cbs.append(
            lambda: spin.set_value(int(self.config.get(key)) / scale)
        )
        return self._row_frame(spec["label"], spec.get("help", ""), control)

    @staticmethod
    def _monitor_choices() -> list[tuple[str, str]]:
        """Monitores reales del escritorio para el desplegable de monitor."""
        choices = [
            ("auto", i18n.tr("Monitor del cursor")),
            ("primary", i18n.tr("Monitor principal")),
        ]
        try:
            display = Gdk.Display.get_default()
            if display is not None:
                for index in range(display.get_n_monitors()):
                    monitor = display.get_monitor(index)
                    name = ""
                    try:
                        name = monitor.get_model() or ""
                    except Exception:
                        name = ""
                    label = i18n.tr("Monitor {n} — {name}").format(
                        n=index + 1, name=name or f"#{index + 1}"
                    )
                    choices.append((str(index), label))
        except Exception:
            pass
        return choices

    def _row_combo(self, spec: dict) -> Gtk.Widget:
        key = spec["key"]
        combo = Gtk.ComboBoxText()
        choices = (
            self._monitor_choices()
            if key == "panel-monitor"
            else list(spec["choices"])
        )
        for value, label in choices:
            combo.append(
                value,
                label if key == "panel-monitor" else i18n.tr(label),
            )
        combo.set_active_id(str(self.config.get(key)))

        def on_changed(widget):
            if self._updating:
                return
            value = widget.get_active_id()
            if value is not None and value != str(self.config.get(key)):
                self.config.set(key, value)

        combo.connect("changed", on_changed)
        self._sync_cbs.append(lambda: combo.set_active_id(str(self.config.get(key))))
        return self._row_frame(spec["label"], spec.get("help", ""), combo)

    def _row_color(self, spec: dict) -> Gtk.Widget:
        key = spec["key"]
        control = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        combo = Gtk.ComboBoxText()
        combo.append("", i18n.tr("Predeterminado del tema"))
        palette = {color: name for name, color in appearance.ACCENT_PALETTE}
        for name, color in appearance.ACCENT_PALETTE:
            combo.append(color, i18n.tr(name))
        combo.append("__custom__", i18n.tr("Personalizado…"))

        color_button = Gtk.ColorButton()
        color_button.set_use_alpha(False)
        color_button.set_tooltip_text(i18n.tr("Elegir un color personalizado"))

        def current() -> str:
            return appearance.normalize_hex(str(self.config.get(key) or ""))

        def sync() -> None:
            value = current()
            if not value:
                combo.set_active_id("")
            elif value in palette:
                combo.set_active_id(value)
            else:
                combo.set_active_id("__custom__")
            rgba = Gdk.RGBA()
            if value and rgba.parse(value):
                color_button.set_rgba(rgba)
            else:
                # Color neutro cuando se usa el valor del tema
                fallback = {
                    "accent-color": "#8dd35f",
                    "bg-color": "#2f2f2f",
                    "fg-color": "#e6e6e6",
                    "border-color": "#555555",
                }.get(key, "#888888")
                theme_rgba = Gdk.RGBA()
                theme_rgba.parse(fallback)
                color_button.set_rgba(theme_rgba)

        def on_combo(widget):
            if self._updating:
                return
            value = widget.get_active_id()
            if value == "__custom__":
                color_button.emit("color-set")
                return
            self.config.set(key, value or "")

        def on_color(widget):
            if self._updating:
                return
            rgba = widget.get_rgba()
            hex_value = "#{:02x}{:02x}{:02x}".format(
                int(round(rgba.red * 255)),
                int(round(rgba.green * 255)),
                int(round(rgba.blue * 255)),
            )
            self.config.set(key, hex_value)

        combo.connect("changed", on_combo)
        color_button.connect("color-set", on_color)
        control.pack_start(combo, False, False, 0)
        control.pack_start(color_button, False, False, 0)
        sync()
        self._sync_cbs.append(sync)
        return self._row_frame(spec["label"], spec.get("help", ""), control)

    def _row_folder(self, spec: dict) -> Gtk.Widget:
        key = spec["key"]
        control = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        value_label = Gtk.Label()
        value_label.set_xalign(1.0)
        value_label.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        value_label.set_max_width_chars(28)
        value_label.get_style_context().add_class("dim-label")
        choose = Gtk.Button(label=i18n.tr("Elegir carpeta…"))
        clear = Gtk.Button(label=i18n.tr("Quitar"))

        def sync() -> None:
            value = str(self.config.get(key) or "")
            value_label.set_text(value or i18n.tr("Desactivado"))
            value_label.set_tooltip_text(value or "")
            clear.set_sensitive(bool(value))

        def on_choose(_button) -> None:
            chooser = Gtk.FileChooserDialog(
                title=i18n.tr("Elegir carpeta"),
                transient_for=self,
                action=Gtk.FileChooserAction.SELECT_FOLDER,
            )
            chooser.add_buttons(
                i18n.tr("Cancelar"),
                Gtk.ResponseType.CANCEL,
                i18n.tr("Elegir"),
                Gtk.ResponseType.ACCEPT,
            )
            current = str(self.config.get(key) or "")
            if current:
                try:
                    chooser.set_current_folder(current)
                except Exception:
                    pass
            if chooser.run() == Gtk.ResponseType.ACCEPT:
                path = chooser.get_filename()
                chooser.destroy()
                if path:
                    self.config.set(key, path)
            else:
                chooser.destroy()
            sync()

        def on_clear(_button) -> None:
            self.config.set(key, "")
            sync()

        choose.connect("clicked", on_choose)
        clear.connect("clicked", on_clear)
        control.pack_start(value_label, False, False, 0)
        control.pack_start(choose, False, False, 0)
        control.pack_start(clear, False, False, 0)
        sync()
        self._sync_cbs.append(sync)
        return self._row_frame(spec["label"], spec.get("help", ""), control)

    def _row_list(self, spec: dict) -> Gtk.Widget:
        """Lista compacta en chips/píldoras horizontales (evita scroll vertical)."""
        key = spec["key"]
        container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        container.set_hexpand(True)
        flow = Gtk.FlowBox()
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_row_spacing(5)
        flow.set_column_spacing(5)
        flow.set_homogeneous(False)

        entry = Gtk.Entry()
        entry.set_placeholder_text(i18n.tr(spec.get("placeholder", "Añadir…")))
        entry.set_hexpand(True)
        add_button = Gtk.Button.new_from_icon_name(
            "list-add-symbolic", Gtk.IconSize.BUTTON
        )
        add_button.set_tooltip_text(i18n.tr("Añadir"))

        def current() -> list[str]:
            return list(self.config.get(key) or [])

        def rebuild() -> None:
            for child in flow.get_children():
                flow.remove(child)
            values = current()
            if not values:
                empty = Gtk.Label(label=i18n.tr("(vacío)"))
                empty.set_xalign(0.0)
                empty.get_style_context().add_class("dim-label")
                child = Gtk.FlowBoxChild()
                child.set_can_focus(False)
                child.add(empty)
                flow.add(child)
                flow.show_all()
                return
            for value in values:
                chip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
                chip.set_halign(Gtk.Align.START)
                chip.set_hexpand(False)
                chip.get_style_context().add_class("portap-list-chip")
                label = Gtk.Label(label=value)
                label.set_ellipsize(Pango.EllipsizeMode.END)
                label.set_max_width_chars(32)
                label.set_hexpand(False)
                label.set_tooltip_text(value)
                remove = Gtk.Button.new_from_icon_name(
                    "window-close-symbolic", Gtk.IconSize.MENU
                )
                remove.set_relief(Gtk.ReliefStyle.NONE)
                remove.set_hexpand(False)
                remove.set_tooltip_text(i18n.tr("Quitar"))

                def on_remove(_button, target=value):
                    self.config.set(key, [v for v in current() if v != target])
                    rebuild()

                remove.connect("clicked", on_remove)
                chip.pack_start(label, False, False, 0)
                chip.pack_start(remove, False, False, 0)
                child = Gtk.FlowBoxChild()
                child.set_halign(Gtk.Align.START)
                child.set_can_focus(False)
                child.add(chip)
                flow.add(child)
            flow.show_all()

        def on_add(_widget=None):
            text = entry.get_text().strip()
            if not text:
                return
            values = current()
            if text not in values:
                values.append(text)
                self.config.set(key, values)
            entry.set_text("")
            rebuild()

        add_button.connect("clicked", on_add)
        entry.connect("activate", on_add)
        editor = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        editor.pack_start(entry, True, True, 0)
        editor.pack_start(add_button, False, False, 0)
        container.pack_start(editor, False, False, 0)
        container.pack_start(flow, False, False, 0)
        rebuild()
        self._sync_cbs.append(rebuild)

        frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        frame.set_margin_top(4)
        frame.set_margin_bottom(2)
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        label = Gtk.Label()
        label.set_markup(f"<b>{GLib.markup_escape_text(i18n.tr(spec['label']))}</b>")
        label.set_xalign(0.0)
        header.pack_start(label, False, False, 0)
        if spec.get("help"):
            helper = Gtk.Label(label=i18n.tr(spec["help"]))
            helper.set_xalign(0.0)
            helper.set_ellipsize(Pango.EllipsizeMode.END)
            helper.get_style_context().add_class("dim-label")
            header.pack_start(helper, True, True, 0)
        frame.pack_start(header, False, False, 0)
        frame.pack_start(container, False, False, 0)
        return frame

    def _row_shortcut(self, spec: dict) -> Gtk.Widget:
        key = spec["key"]
        control = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        value_label = Gtk.Label()
        value_label.set_width_chars(14)
        change = Gtk.Button(label=i18n.tr("Cambiar"))
        remove = Gtk.Button(label=i18n.tr("Quitar"))

        def show_value() -> None:
            human = keybindings.accel_to_human(str(self.config.get(key) or ""))
            value_label.set_text(human or i18n.tr("Sin atajo"))

        def on_change(_button):
            accel = self._capture_shortcut()
            if accel is not None:
                self.config.set(key, accel)
            show_value()

        def on_remove(_button):
            self.config.set(key, "")
            show_value()

        change.connect("clicked", on_change)
        remove.connect("clicked", on_remove)
        control.pack_start(value_label, False, False, 0)
        control.pack_start(change, False, False, 0)
        control.pack_start(remove, False, False, 0)
        show_value()
        self._sync_cbs.append(show_value)
        return self._row_frame(spec["label"], spec.get("help", ""), control)

    def _capture_shortcut(self) -> str | None:
        dialog = Gtk.Window(transient_for=self, modal=True)
        dialog.set_default_size(420, 120)
        dialog.set_title(i18n.tr("Atajo"))
        label = Gtk.Label(label=i18n.tr("Pulsa la nueva combinación… (Esc cancela)"))
        label.set_line_wrap(True)
        label.set_margin_top(24)
        label.set_margin_bottom(24)
        dialog.add(label)
        result: list[str | None] = [None]

        def on_key(_widget, event) -> bool:
            keyval = event.keyval
            name = Gdk.keyval_name(keyval) or ""
            if name in MODIFIER_KEYSYM_NAMES:
                return True
            if keyval == Gdk.KEY_Escape:
                dialog.destroy()
                return True
            mods = event.state & Gtk.accelerator_get_default_mod_mask()
            if not mods and not name.startswith("F"):
                return True
            accel = Gtk.accelerator_name(keyval, mods)
            result[0] = keybindings.binding_to_accel(accel)
            dialog.destroy()
            return True

        dialog.connect("key-press-event", on_key)
        loop = GLib.MainLoop()
        dialog.connect("destroy", lambda *_: loop.quit())
        dialog.show_all()
        dialog.present()
        loop.run()
        return result[0]

    def _row_status(self, spec: dict) -> Gtk.Widget:
        switch = Gtk.Switch()
        switch.set_halign(Gtk.Align.END)

        def on_active(widget, _param):
            if self._updating:
                return
            try:
                self.client.set_private(bool(widget.get_active()))
            except DaemonUnavailable:
                was = self._updating
                self._updating = True
                try:
                    widget.set_active(bool(self._status.get("private_mode")))
                finally:
                    self._updating = was
                self._info(i18n.tr("El servicio de Portap no está en ejecución."))
            self._refresh_status()

        switch.connect("notify::active", on_active)
        self._status_cbs.append(
            lambda: switch.set_active(bool(self._status.get("private_mode")))
        )
        return self._row_frame(spec["label"], spec.get("help", ""), switch)

    def _row_conflicts(self, spec: dict) -> Gtk.Widget:
        value = Gtk.Label()
        value.set_xalign(1.0)
        value.set_line_wrap(True)
        value.set_max_width_chars(46)
        value.get_style_context().add_class("dim-label")

        def refresh() -> None:
            info = self._status.get("conflicts") or {}
            names = sorted(
                {
                    item.get("name", item.get("id", ""))
                    for item in info.get("processes", [])
                }
            )
            idle = sorted(
                {
                    item.get("name", item.get("id", ""))
                    for item in info.get("autostart", [])
                    if item.get("name") not in names
                }
            )
            if not names and not idle:
                value.set_text(i18n.tr("Ninguno detectado"))
            else:
                parts = []
                if names:
                    parts.append(", ".join(names))
                if idle:
                    parts.append(
                        i18n.tr("en el inicio automático: {names}").format(
                            names=", ".join(idle)
                        )
                    )
                value.set_text("; ".join(parts))

        self._status_cbs.append(refresh)
        return self._row_frame(spec["label"], spec.get("help", ""), value)

    def _row_history(self, spec: dict) -> Gtk.Widget:
        """Visor del contenido actual del historial, con borrado por elemento."""
        container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._history_info = Gtk.Label(label="")
        self._history_info.set_xalign(0.0)
        self._history_info.set_hexpand(True)
        self._history_info.get_style_context().add_class("dim-label")
        reload_button = Gtk.Button.new_from_icon_name(
            "view-refresh-symbolic", Gtk.IconSize.BUTTON
        )
        reload_button.set_tooltip_text(i18n.tr("Recargar"))
        reload_button.set_relief(Gtk.ReliefStyle.NONE)
        reload_button.connect("clicked", lambda *_: self._refresh_history())
        header.pack_start(self._history_info, True, True, 0)
        header.pack_start(reload_button, False, False, 0)

        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        for action_id, label in (
            ("select-all", i18n.tr("Seleccionar todo")),
            ("pin", i18n.tr("Fijar")),
            ("tag", i18n.tr("Etiquetar…")),
            ("export", i18n.tr("Exportar selección…")),
            ("delete", i18n.tr("Eliminar")),
        ):
            button = Gtk.Button(label=label)
            button.set_relief(Gtk.ReliefStyle.NONE)
            button.get_style_context().add_class("portap-chip")
            button.connect("clicked", self._on_history_bulk_action, action_id)
            toolbar.pack_start(button, False, False, 0)
            if action_id != "select-all":
                self._history_buttons[action_id] = button

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_size_request(-1, 180)
        self._history_list = Gtk.ListBox()
        self._history_list.set_selection_mode(Gtk.SelectionMode.NONE)
        self._history_list.get_style_context().add_class("portap-history-list")
        scroller.add(self._history_list)
        container.pack_start(header, False, False, 0)
        container.pack_start(toolbar, False, False, 0)
        container.pack_start(scroller, False, False, 0)
        self._status_cbs.append(self._schedule_history_refresh)

        return self._stacked_row(spec, container)

    def _stacked_row(self, spec: dict, content: Gtk.Widget) -> Gtk.Widget:
        """Fila a ancho completo en tarjeta limpia."""
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        card.get_style_context().add_class("portap-card")
        title = Gtk.Label(label=i18n.tr(spec["label"]).upper())
        title.set_xalign(0.0)
        title.get_style_context().add_class("portap-card-title")
        card.pack_start(title, False, False, 0)
        if spec.get("help"):
            helper = Gtk.Label(label=i18n.tr(spec["help"]))
            helper.set_xalign(0.0)
            helper.set_line_wrap(True)
            helper.get_style_context().add_class("dim-label")
            card.pack_start(helper, False, False, 0)
        card.pack_start(content, False, False, 0)
        return card

    # -- vista previa, preajustes y tabla de atajos -------------------------
    def _row_preview(self, spec: dict) -> Gtk.Widget:
        """Mini vista previa en vivo del panel de Portap."""
        stage = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        stage.get_style_context().add_class("portap-preview-stage")
        stage.set_halign(Gtk.Align.FILL)

        surface = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        surface.get_style_context().add_class("portap-mini-surface")
        surface.set_size_request(420, -1)
        surface.set_halign(Gtk.Align.CENTER)

        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        hdr.get_style_context().add_class("portap-mini-hdr")
        search = Gtk.Label(label=i18n.tr("Buscar en el historial…"))
        search.set_xalign(0.0)
        search.set_hexpand(True)
        search.get_style_context().add_class("dim-label")
        lock_icon = Gtk.Image.new_from_icon_name("changes-prevent-symbolic", Gtk.IconSize.MENU)
        hdr.pack_start(Gtk.Image.new_from_icon_name("list-drag-handle-symbolic", Gtk.IconSize.MENU), False, False, 0)
        hdr.pack_start(search, True, True, 0)
        hdr.pack_start(lock_icon, False, False, 0)
        surface.pack_start(hdr, False, False, 0)

        rows_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        surface.pack_start(rows_box, False, False, 0)

        sample_rows = [
            (1, "https://github.com/leonardoluxx/Portap", True, "firefox"),
            (2, "Recordatorio: revisar las notas de la reunión", False, "xed"),
        ]
        row_widgets: list[tuple[Gtk.Widget, Gtk.Widget, Gtk.Widget, Gtk.Widget]] = []
        for idx, text, selected, app in sample_rows:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            row.get_style_context().add_class(
                "portap-mini-row-sel" if selected else "portap-mini-row"
            )
            badge = Gtk.Label(label=str(idx))
            badge.get_style_context().add_class("portap-index-badge")
            icon = Gtk.Image.new_from_icon_name("text-x-generic-symbolic", Gtk.IconSize.MENU)
            tbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            tbox.set_hexpand(True)
            lbl = Gtk.Label(label=text)
            lbl.set_xalign(0.0)
            lbl.set_ellipsize(Pango.EllipsizeMode.END)
            meta = Gtk.Label(label=f"texto · 42 B · {app}")
            meta.set_xalign(0.0)
            meta.get_style_context().add_class("portap-meta")
            tbox.pack_start(lbl, False, False, 0)
            tbox.pack_start(meta, False, False, 0)
            btns = Gtk.Image.new_from_icon_name("non-starred-symbolic", Gtk.IconSize.MENU)
            row.pack_start(badge, False, False, 0)
            row.pack_start(icon, False, False, 0)
            row.pack_start(tbox, True, True, 0)
            row.pack_start(btns, False, False, 0)
            rows_box.pack_start(row, False, False, 0)
            row_widgets.append((badge, meta, btns, row))

        ftr = Gtk.Label(label="↑↓ mover · Enter pegar · Alt+1..9 rápido · Esc cerrar")
        ftr.set_xalign(0.0)
        ftr.get_style_context().add_class("portap-mini-ftr")
        surface.pack_start(ftr, False, False, 0)
        stage.pack_start(surface, False, False, 0)

        preview_provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(),
            preview_provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1,
        )

        def sync_preview() -> None:
            if self._destroyed:
                return
            snap = self.config.snapshot()
            radius = max(0, min(28, int(snap.get("corner-radius", 12))))
            bw = max(0, min(4, int(snap.get("border-width", 1))))
            shadow = max(0, min(100, int(snap.get("shadow-intensity", 60))))
            op = max(0, min(100, int(snap.get("bg-opacity", 100)))) / 100.0
            bg = appearance.normalize_hex(str(snap.get("bg-color", "")))
            fg = appearance.normalize_hex(str(snap.get("fg-color", "")))
            accent = appearance.normalize_hex(str(snap.get("accent-color", "")))
            border = appearance.normalize_hex(str(snap.get("border-color", "")))
            row_r = max(0, min(16, int(snap.get("row-radius", 0))))
            row_s = max(0, min(12, int(snap.get("row-spacing", 0))))
            density = str(snap.get("row-density", "normal"))
            pad = appearance.ROW_PADDING.get(density, "7px 10px")
            surf_bg = appearance.rgba(bg, op) if bg else (
                f"alpha(@theme_bg_color, {op:.2f})" if op < 1.0 else "@theme_bg_color"
            )
            bcol = border or "@borders"
            sh_css = (
                f"0 {max(1, round(shadow * 0.08))}px {round(shadow * 0.24)}px "
                f"rgba(0,0,0,{round(shadow / 100.0 * 0.42, 2)})"
                if shadow > 0
                else "none"
            )
            sel_bg = accent or "@theme_selected_bg_color"
            sel_fg = appearance.contrast_color(accent) if accent else "@theme_selected_fg_color"
            fg_css = f"color: {fg};" if fg else ""
            row_margin = f"margin: {max(1, row_s // 2)}px {max(4, row_s + 4)}px;" if row_s > 0 else "margin: 0;"
            css = (
                f".portap-mini-surface {{ background-color: {surf_bg}; {fg_css} "
                f"border: {bw}px {'solid' if bw > 0 else 'none'} {bcol}; "
                f"border-radius: {radius}px; box-shadow: {sh_css}; padding: 4px 0; }}\n"
                f".portap-mini-hdr {{ padding: 6px 10px; border-bottom: 1px solid alpha({bcol}, 0.6); }}\n"
                f".portap-mini-ftr {{ padding: 5px 10px; font-size: 0.72em; opacity: 0.72; "
                f"border-top: 1px solid alpha({bcol}, 0.5); }}\n"
                f".portap-mini-row {{ padding: {pad}; border-radius: {row_r}px; {row_margin} }}\n"
                f".portap-mini-row-sel {{ padding: {pad}; border-radius: {row_r}px; {row_margin} "
                f"background-color: {sel_bg}; color: {sel_fg}; }}\n"
            )
            try:
                preview_provider.load_from_data(css.encode("utf-8"))
            except GLib.Error:
                pass
            hdr.set_visible(bool(snap.get("show-header", True)))
            ftr.set_visible(bool(snap.get("show-footer", True)))
            show_num = bool(snap.get("show-item-numbers", False))
            show_meta = bool(snap.get("show-metadata", True))
            show_btns = bool(snap.get("show-row-buttons", True))
            for badge, meta, btns, _row in row_widgets:
                badge.set_visible(show_num)
                meta.set_visible(show_meta)
                btns.set_visible(show_btns)

        sync_preview()
        self._sync_cbs.append(sync_preview)
        return self._stacked_row(spec, stage)

    def _row_presets(self, spec: dict) -> Gtk.Widget:
        flow = Gtk.FlowBox()
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_column_spacing(8)
        flow.set_row_spacing(8)
        flow.set_homogeneous(False)
        flow.set_max_children_per_line(6)

        for _preset_id, label, values in appearance.STYLE_PRESETS:
            button = Gtk.Button(label=i18n.tr(label))
            button.set_can_default(False)
            button.get_style_context().add_class("portap-preset-btn")

            def apply_preset(_btn, preset_values=values):
                self._updating = True
                try:
                    for key, val in preset_values.items():
                        self.config.set(key, val)
                finally:
                    self._updating = False
                self._sync_all()
                self._load_css()

            button.connect("clicked", apply_preset)
            flow.add(button)
        return self._stacked_row(spec, flow)

    def _row_shortcuts_grid(self, spec: dict) -> Gtk.Widget:
        groups = [
            (
                "Navegación",
                [
                    ("↑ / ↓", "Mover la selección"),
                    ("Inicio / Fin", "Ir al primero o al último"),
                    ("Re Pág / Av Pág", "Saltar 5 elementos"),
                    ("Esc", "Limpiar búsqueda o cerrar"),
                ],
            ),
            (
                "Acciones",
                [
                    ("Enter", "Copiar y pegar"),
                    ("Ctrl+C", "Copiar sin pegar"),
                    ("Alt+1 .. 9", "Pegar al instante 1–9"),
                    ("Ctrl+P", "Fijar o desfijar"),
                    ("F2", "Editar texto"),
                    ("Del / Supr", "Eliminar elemento"),
                    ("Ctrl+Z", "Deshacer borrado"),
                ],
            ),
            (
                "Filtros rápidos",
                [
                    ("Ctrl+1", "Solo texto"),
                    ("Ctrl+2", "Solo imágenes"),
                    ("Ctrl+3", "Solo fijados"),
                    ("Ctrl+4", "Solo enlaces"),
                    ("Ctrl+5", "Copiados hoy"),
                    ("Ctrl+6", "Últimos 7 días"),
                ],
            ),
            (
                "Ratón",
                [
                    ("Clic derecho", "Menú contextual"),
                    ("Arrastrar fila", "Soltar en otra app"),
                    ("Clic en app", "Filtrar por aplicación"),
                    ("Arrastrar cabecera", "Mover el panel"),
                ],
            ),
        ]
        outer = Gtk.Grid()
        outer.set_column_spacing(18)
        outer.set_row_spacing(12)
        outer.set_column_homogeneous(True)
        for idx, (group_title, items) in enumerate(groups):
            sub = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            hdr = Gtk.Label()
            hdr.set_markup(f"<b>{GLib.markup_escape_text(i18n.tr(group_title))}</b>")
            hdr.set_xalign(0.0)
            hdr.set_margin_bottom(2)
            sub.pack_start(hdr, False, False, 0)
            tbl = Gtk.Grid()
            tbl.set_column_spacing(10)
            tbl.set_row_spacing(4)
            for row_i, (keys_text, desc) in enumerate(items):
                kbd = Gtk.Label(label=keys_text)
                kbd.get_style_context().add_class("portap-kbd")
                kbd.set_halign(Gtk.Align.START)
                lbl = Gtk.Label(label=i18n.tr(desc))
                lbl.set_xalign(0.0)
                lbl.get_style_context().add_class("dim-label")
                tbl.attach(kbd, 0, row_i, 1, 1)
                tbl.attach(lbl, 1, row_i, 1, 1)
            sub.pack_start(tbl, False, False, 0)
            outer.attach(sub, idx % 2, idx // 2, 1, 1)
        return self._stacked_row(spec, outer)

    # -- perfiles de privacidad ----------------------------------------------
    def _row_profiles(self, spec: dict) -> Gtk.Widget:
        container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        row1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        active_label = Gtk.Label(label=i18n.tr("Perfil activo"))
        active_label.get_style_context().add_class("dim-label")
        self._profiles_combo = Gtk.ComboBoxText()
        self._profiles_combo.connect("changed", self._on_active_profile_changed)
        new_button = Gtk.Button(label=i18n.tr("Nuevo perfil…"))
        new_button.connect("clicked", lambda *_: self._profile_dialog(None))
        row1.pack_start(active_label, False, False, 0)
        row1.pack_start(self._profiles_combo, False, False, 0)
        row1.pack_start(new_button, False, False, 0)
        container.pack_start(row1, False, False, 0)

        self._profiles_list = Gtk.ListBox()
        self._profiles_list.set_selection_mode(Gtk.SelectionMode.NONE)
        self._profiles_list.get_style_context().add_class("portap-history-list")
        container.pack_start(self._profiles_list, False, False, 0)
        self._refresh_profiles_ui()
        self._sync_cbs.append(self._refresh_profiles_ui)
        return self._stacked_row(spec, container)

    def _refresh_profiles_ui(self) -> None:
        if not hasattr(self, "_profiles_combo"):
            return
        was_updating = self._updating
        self._updating = True
        try:
            loaded = profiles.load_profiles(self.config)
            active = profiles.active_profile(self.config, loaded)
            self._profiles_combo.remove_all()
            self._profiles_combo.append("", i18n.tr("Ninguno"))
            for profile in loaded:
                self._profiles_combo.append(profile["id"], profile["name"])
            self._profiles_combo.set_active_id(active["id"] if active else "")
            for child in self._profiles_list.get_children():
                self._profiles_list.remove(child)
            if not loaded:
                row = Gtk.ListBoxRow(activatable=False, selectable=False)
                label = Gtk.Label(label=i18n.tr("(sin perfiles)"))
                label.set_xalign(0.0)
                label.get_style_context().add_class("dim-label")
                row.add(label)
                self._profiles_list.add(row)
            else:
                for profile in loaded:
                    self._profiles_list.add(self._make_profile_row(profile, active))
            self._profiles_list.show_all()
        finally:
            self._updating = was_updating

    def _make_profile_row(self, profile: dict, active: dict | None) -> Gtk.Widget:
        row = Gtk.ListBoxRow(activatable=False, selectable=False)
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        box.set_border_width(4)
        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        text_box.set_hexpand(True)
        name = Gtk.Label()
        title = GLib.markup_escape_text(profile["name"])
        if active and active["id"] == profile["id"]:
            title += " " + GLib.markup_escape_text(i18n.tr("(activo)"))
        name.set_markup(f"<b>{title}</b>")
        name.set_xalign(0.0)
        w = len(profile["exclude-windows"])
        p = len(profile["exclude-patterns"])
        summary_text = " · ".join([
            i18n.tr("{n} ventana" if w == 1 else "{n} ventanas").format(n=w),
            i18n.tr("{n} patrón" if p == 1 else "{n} patrones").format(n=p),
            i18n.tr("modo privado: {state}").format(
                state=i18n.tr("sí") if profile["private-mode"] else i18n.tr("no")
            ),
        ])
        summary = Gtk.Label(label=summary_text)
        summary.set_xalign(0.0)
        summary.get_style_context().add_class("portap-history-meta")
        text_box.pack_start(name, False, False, 0)
        text_box.pack_start(summary, False, False, 0)
        edit_button = Gtk.Button(label=i18n.tr("Editar"))
        edit_button.set_relief(Gtk.ReliefStyle.NONE)
        edit_button.connect("clicked", lambda _b, pr=profile: self._profile_dialog(pr))
        delete_button = Gtk.Button.new_from_icon_name(
            "user-trash-symbolic", Gtk.IconSize.BUTTON
        )
        delete_button.set_tooltip_text(i18n.tr("Eliminar perfil"))
        delete_button.set_relief(Gtk.ReliefStyle.NONE)
        delete_button.connect("clicked", lambda _b, pr=profile: self._delete_profile(pr))
        box.pack_start(text_box, True, True, 0)
        box.pack_start(edit_button, False, False, 0)
        box.pack_start(delete_button, False, False, 0)
        row.add(box)
        return row

    def _on_active_profile_changed(self, combo) -> None:
        if self._updating:
            return
        target = combo.get_active_id() or ""
        profiles.activate(self.config, target)

    def _delete_profile(self, profile: dict) -> None:
        confirmed, _dont_ask = dialogs.confirm(
            self,
            i18n.tr("Eliminar perfil"),
            i18n.tr("¿Eliminar el perfil «{name}»?").format(name=profile["name"]),
            i18n.tr("Eliminar"),
            None,
        )
        if not confirmed:
            return
        loaded = [p for p in profiles.load_profiles(self.config) if p["id"] != profile["id"]]
        profiles.save_profiles(self.config, loaded)
        self._refresh_profiles_ui()

    @staticmethod
    def _multiline(text: str) -> Gtk.Widget:
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroller.set_size_request(-1, 70)
        view = Gtk.TextView()
        view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        view.get_buffer().set_text(text or "")
        scroller.add(view)
        return scroller

    @staticmethod
    def _multiline_text(widget) -> list[str]:
        view = widget.get_child()
        buf = view.get_buffer()
        text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False)
        return [line.strip() for line in text.splitlines() if line.strip()]

    def _profile_dialog(self, profile: dict | None) -> None:
        dialog = Gtk.Dialog(
            title=i18n.tr("Editar perfil") if profile else i18n.tr("Nuevo perfil"),
            transient_for=self,
            modal=True,
        )
        dialog.add_buttons(
            i18n.tr("Cancelar"),
            Gtk.ResponseType.CANCEL,
            i18n.tr("Guardar"),
            Gtk.ResponseType.OK,
        )
        dialog.set_default_response(Gtk.ResponseType.OK)
        area = dialog.get_content_area()
        area.set_spacing(8)
        area.set_border_width(12)

        def label(text: str) -> Gtk.Label:
            widget = Gtk.Label(label=text)
            widget.set_xalign(0.0)
            return widget

        name_entry = Gtk.Entry()
        name_entry.set_width_chars(32)
        if profile:
            name_entry.set_text(profile["name"])
        private_check = Gtk.CheckButton(
            label=i18n.tr("Activar el modo privado con este perfil")
        )
        if profile:
            private_check.set_active(bool(profile["private-mode"]))
        windows_view = self._multiline(
            "\n".join(profile["exclude-windows"]) if profile else ""
        )
        patterns_view = self._multiline(
            "\n".join(profile["exclude-patterns"]) if profile else ""
        )
        area.pack_start(label(i18n.tr("Nombre")), False, False, 0)
        area.pack_start(name_entry, False, False, 0)
        area.pack_start(private_check, False, False, 0)
        area.pack_start(
            label(i18n.tr("Ventanas excluidas (una por línea)")), False, False, 0
        )
        area.pack_start(windows_view, False, False, 0)
        area.pack_start(
            label(i18n.tr("Patrones de texto excluidos (uno por línea)")),
            False,
            False,
            0,
        )
        area.pack_start(patterns_view, False, False, 0)
        dialog.show_all()
        response = dialog.run()
        name = name_entry.get_text().strip()
        is_private = bool(private_check.get_active())
        windows = self._multiline_text(windows_view)
        patterns = self._multiline_text(patterns_view)
        dialog.destroy()
        if response != Gtk.ResponseType.OK:
            return
        loaded = profiles.load_profiles(self.config)
        if profile is None:
            loaded.append(
                profiles.new_profile(
                    name or i18n.tr("Perfil"),
                    exclude_windows=windows,
                    exclude_patterns=patterns,
                    private_mode=is_private,
                )
            )
        else:
            for entry in loaded:
                if entry["id"] == profile["id"]:
                    entry["name"] = name or entry["name"]
                    entry["private-mode"] = is_private
                    entry["exclude-windows"] = windows
                    entry["exclude-patterns"] = patterns
        profiles.save_profiles(self.config, loaded)
        self._refresh_profiles_ui()

    def _schedule_history_refresh(self) -> None:
        """Agrupa los avisos de cambio seguidos (ráfagas) en un solo repintado."""
        if self._destroyed or self._history_refresh_source:
            return

        def _tick() -> bool:
            self._history_refresh_source = 0
            self._refresh_history()
            return GLib.SOURCE_REMOVE

        self._history_refresh_source = GLib.timeout_add(250, _tick)

    def _export_selection_to(self, path, uuids: list[str], password: str = "") -> int:
        """Guarda en `path` un JSON (opcionalmente cifrado) con la selección."""
        payload = self.client.export("all")
        selected = set(uuids)
        subset = {
            "format": payload.get("format", "portap"),
            "version": payload.get("version", 1),
            "exported_at": payload.get("exported_at"),
            "scope": "selection",
            "items": [
                item for item in payload.get("items", []) if item.get("uuid") in selected
            ],
        }
        count = len(subset["items"])
        data = crypto.encrypt_backup(subset, password) if password else subset
        crypto.atomic_write_text(
            Path(path),
            json.dumps(data, indent=2, ensure_ascii=False),
            mode=0o600,
        )
        return count

    def _clear_history_rows(self) -> None:
        self._history_checks = []
        for child in self._history_list.get_children():
            self._history_list.remove(child)
        self._update_history_toolbar()

    def _selected_history_uuids(self) -> list[str]:
        return [uid for uid, check in self._history_checks if check.get_active()]

    def _update_history_toolbar(self) -> None:
        has_selection = bool(self._selected_history_uuids())
        for button in self._history_buttons.values():
            button.set_sensitive(has_selection)

    def _on_history_bulk_action(self, _button, action_id: str) -> None:
        if action_id == "select-all":
            for _uid, check in self._history_checks:
                check.set_active(True)
            self._update_history_toolbar()
            return
        uuids = self._selected_history_uuids()
        if not uuids:
            return
        try:
            if action_id == "pin":
                skipped_pin = 0
                for uid in uuids:
                    if not self.client.set_pinned(uid, True):
                        skipped_pin += 1
                if skipped_pin:
                    self._info(
                        i18n.tr(
                            "No se pudieron fijar {n} elementos por el límite máximo."
                        ).format(n=skipped_pin)
                    )
            elif action_id == "tag":
                tags = self._ask_tags(i18n.tr("Etiquetar {n} elementos").format(n=len(uuids)))
                if tags is None:
                    return
                for uid in uuids:
                    self.client.set_tags(uid, tags)
            elif action_id == "export":
                chooser = Gtk.FileChooserDialog(
                    title=i18n.tr("Exportar selección…"),
                    transient_for=self,
                    action=Gtk.FileChooserAction.SAVE,
                )
                chooser.add_buttons(
                    i18n.tr("Cancelar"),
                    Gtk.ResponseType.CANCEL,
                    i18n.tr("Guardar"),
                    Gtk.ResponseType.ACCEPT,
                )
                chooser.set_do_overwrite_confirmation(True)
                chooser.set_current_name("portap-seleccion.json")
                if chooser.run() != Gtk.ResponseType.ACCEPT:
                    chooser.destroy()
                    return
                path = chooser.get_filename()
                chooser.destroy()
                password = self._ask_export_password()
                if password is None:
                    return
                try:
                    count = self._export_selection_to(path, uuids, password=password)
                except OSError as exc:
                    self._info(
                        i18n.tr("No se pudo escribir el archivo: {error}").format(
                            error=exc
                        )
                    )
                    return
                self._info(
                    i18n.tr("{n} seleccionados exportados a {path}").format(
                        n=count, path=path
                    )
                )
            elif action_id == "delete":
                if dialogs.requires_confirmation(self.config.snapshot()):
                    confirmed, dont_ask = dialogs.confirm(
                        self,
                        i18n.tr("Eliminar elementos"),
                        i18n.tr("¿Eliminar {n} elementos del historial?").format(n=len(uuids)),
                        i18n.tr("Eliminar"),
                        i18n.tr("No volver a preguntar"),
                    )
                    if dont_ask:
                        self.config.set("confirm-delete", False)
                    if not confirmed:
                        return
                for uid in uuids:
                    self.client.delete(uid)
        except DaemonUnavailable:
            self._info(i18n.tr("El servicio de Portap no está en ejecución."))
        self._refresh_history()

    def _ask_tags(self, title: str) -> str | None:
        dialog = Gtk.Dialog(title=title, transient_for=self, modal=True)
        dialog.add_buttons(
            i18n.tr("Cancelar"),
            Gtk.ResponseType.CANCEL,
            i18n.tr("Guardar"),
            Gtk.ResponseType.OK,
        )
        area = dialog.get_content_area()
        area.set_spacing(8)
        area.set_border_width(12)
        label = Gtk.Label(label=i18n.tr("Etiquetas separadas por comas:"))
        label.set_xalign(0.0)
        entry = Gtk.Entry()
        entry.set_width_chars(36)
        entry.set_activates_default(True)
        area.pack_start(label, False, False, 0)
        area.pack_start(entry, False, False, 0)
        dialog.show_all()
        response = dialog.run()
        text = entry.get_text()
        dialog.destroy()
        return text if response == Gtk.ResponseType.OK else None

    def _refresh_history(self) -> None:
        try:
            items = self.client.list_items("", 200)
        except DaemonUnavailable:
            self._history_info.set_text(
                i18n.tr("El servicio de Portap no está en ejecución.")
            )
            self._clear_history_rows()
            return
        total = len(items)
        try:
            total = int(self.client.status().get("count", len(items)))
        except DaemonUnavailable:
            pass
        parts = [i18n.tr("{n} elementos en el historial").format(n=total)]
        try:
            stats = self.client.stats()
        except DaemonUnavailable:
            stats = {}
        pinned = int(stats.get("pinned", 0))
        tag_count = len(stats.get("tags", []))
        if pinned:
            parts.append(
                i18n.tr("1 fijado") if pinned == 1 else i18n.tr("{n} fijados").format(n=pinned)
            )
        if tag_count:
            parts.append(
                i18n.tr("1 etiqueta")
                if tag_count == 1
                else i18n.tr("{n} etiquetas").format(n=tag_count)
            )
        text = " · ".join(parts)
        if total > len(items):
            text += " · " + i18n.tr("Mostrando los primeros {n}.").format(n=len(items))
        self._history_info.set_text(text)
        self._clear_history_rows()
        self._history_checks = []
        for item in items:
            row = self._make_history_row(item)
            if row is not None:
                # Gtk.ListBox usa add(), no pack_start()
                self._history_list.add(row)
        self._history_list.show_all()
        self._update_history_toolbar()

    def _make_history_row(self, item: dict) -> Gtk.Widget | None:
        try:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            check = Gtk.CheckButton()
            check.set_valign(Gtk.Align.CENTER)
            check.set_tooltip_text(i18n.tr("Seleccionar"))
            check.connect("toggled", lambda *_: self._update_history_toolbar())
            self._history_checks.append((item["uuid"], check))
            row.pack_start(check, False, False, 0)
            text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            text_box.set_hexpand(True)
            if item["kind"] == "image":
                preview = f"{i18n.tr('Imagen')} {item['width']}×{item['height']}"
            else:
                preview = " ".join((item.get("preview") or "").split())
                if not preview:
                    preview = i18n.tr("(texto vacío)")
            title = Gtk.Label(label=preview)
            title.set_xalign(0.0)
            title.set_ellipsize(Pango.EllipsizeMode.END)
            title.set_max_width_chars(70)
            title.get_style_context().add_class("portap-history-preview")
            meta_parts = [
                i18n.tr("imagen") if item["kind"] == "image" else i18n.tr("texto"),
                human_size(item["bytes"]),
                time.strftime("%d/%m/%Y %H:%M", time.localtime(item["updated_at"])),
            ]
            if item.get("pinned"):
                meta_parts.append(i18n.tr("fijado"))
            if item.get("tags"):
                meta_parts.append(" ".join(f"#{t}" for t in item["tags"]))
            meta = Gtk.Label(label=" · ".join(meta_parts))
            meta.set_xalign(0.0)
            meta.get_style_context().add_class("portap-history-meta")
            text_box.pack_start(title, False, False, 0)
            text_box.pack_start(meta, False, False, 0)
            button = Gtk.Button.new_from_icon_name(
                "edit-delete-symbolic", Gtk.IconSize.BUTTON
            )
            button.set_tooltip_text(i18n.tr("Borrar entrada"))
            button.set_relief(Gtk.ReliefStyle.NONE)
            button.set_valign(Gtk.Align.CENTER)
            button.connect(
                "clicked", lambda _b, uid=item["uuid"]: self._delete_history_item(uid)
            )
            row.pack_start(text_box, True, True, 0)
            row.pack_start(button, False, False, 0)
            return row
        except Exception as exc:  # una fila mala no tumba el visor
            print(f"portap-settings: fila del historial: {exc!r}", file=sys.stderr)
            return None

    def _delete_history_item(self, uid: str) -> None:
        if dialogs.requires_confirmation(self.config.snapshot()):
            confirmed, dont_ask = dialogs.confirm(
                self,
                i18n.tr("Eliminar elemento"),
                i18n.tr("¿Eliminar este elemento del historial?"),
                i18n.tr("Eliminar"),
                i18n.tr("No volver a preguntar"),
            )
            if dont_ask:
                self.config.set("confirm-delete", False)
            if not confirmed:
                return
        try:
            self.client.delete(uid)
        except DaemonUnavailable:
            self._info(i18n.tr("El servicio de Portap no está en ejecución."))
            return
        self._refresh_history()

    def _row_action(self, spec: dict) -> Gtk.Widget:
        action_id = spec["id"]
        button = Gtk.Button(label=i18n.tr(spec.get("title", spec["label"])))
        button.connect("clicked", self._on_action, action_id)
        button.set_halign(Gtk.Align.END)
        return self._row_frame(spec["label"], spec.get("help", ""), button)

    def _row_info(self, spec: dict) -> Gtk.Widget:
        label = Gtk.Label(label=i18n.tr(spec.get("value", "")))
        label.set_xalign(1.0)
        label.set_line_wrap(True)
        label.set_max_width_chars(68)
        label.set_selectable(True)
        label.get_style_context().add_class("dim-label")
        if spec.get("source") == "status":
            field = spec.get("field")

            def refresh():
                value = self._status.get(field)
                if value is None:
                    label.set_text("—")
                elif spec.get("format") == "size":
                    label.set_text(human_size(int(value)))
                elif spec.get("field") == "db_path":
                    enc = self._status.get("encryption_summary")
                    text = str(value)
                    if enc:
                        text += f" ({i18n.tr(str(enc))})"
                    label.set_text(text)
                else:
                    label.set_text(i18n.tr(str(value)))

            self._status_cbs.append(refresh)
        return self._row_frame(spec["label"], spec.get("help", ""), label)

    def _build_about(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_border_width(12)
        box.set_halign(Gtk.Align.FILL)
        box.set_valign(Gtk.Align.START)

        hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        hero.set_halign(Gtk.Align.CENTER)
        icon = Gtk.Image.new_from_icon_name("portap", Gtk.IconSize.DIALOG)
        icon.set_pixel_size(84)
        hero.pack_start(icon, False, False, 4)

        title = Gtk.Label(label="Portap")
        title.get_style_context().add_class("portap-about-title")
        hero.pack_start(title, False, False, 0)

        subtitle = Gtk.Label(
            label=i18n.tr("Historial de portapapeles para Linux Mint Cinnamon")
        )
        subtitle.get_style_context().add_class("portap-about-subtitle")
        subtitle.set_justify(Gtk.Justification.CENTER)
        hero.pack_start(subtitle, False, False, 0)

        meta_lbl = Gtk.Label(
            label=f"{i18n.tr('Versión')} {__version__} · {i18n.tr('Licencia MIT')} · {i18n.tr('Desarrollado por leonardoluxx')}"
        )
        meta_lbl.get_style_context().add_class("dim-label")
        hero.pack_start(meta_lbl, False, False, 4)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        btn_row.set_halign(Gtk.Align.CENTER)
        repo = Gtk.LinkButton(
            uri="https://github.com/leonardoluxx/Portap",
            label=i18n.tr("Repositorio en GitHub"),
        )
        repo.set_valign(Gtk.Align.CENTER)
        repo.get_style_context().add_class("portap-preset-btn")
        repo.set_tooltip_text("https://github.com/leonardoluxx/Portap")
        check_btn = Gtk.Button(label=i18n.tr("Buscar actualizaciones"))
        check_btn.set_valign(Gtk.Align.CENTER)
        check_btn.get_style_context().add_class("portap-preset-btn")
        update_status = Gtk.Label(label="")
        update_status.get_style_context().add_class("dim-label")
        update_status.set_line_wrap(True)
        update_status.set_justify(Gtk.Justification.CENTER)
        update_status.set_no_show_all(True)
        update_status.hide()
        check_btn.connect(
            "clicked",
            lambda _b: self._check_updates_async(check_btn, update_status),
        )
        btn_row.pack_start(repo, False, False, 0)
        btn_row.pack_start(check_btn, False, False, 0)
        hero.pack_start(btn_row, False, False, 4)
        hero.pack_start(update_status, False, False, 0)
        box.pack_start(hero, False, False, 0)

        # Tarjeta de compatibilidad clara (qué sí, qué parcial, qué no)
        compat = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        compat.get_style_context().add_class("portap-card")
        ctitle = Gtk.Label(label=i18n.tr("COMPATIBILIDAD"))
        ctitle.set_xalign(0.0)
        ctitle.get_style_context().add_class("portap-card-title")
        compat.pack_start(ctitle, False, False, 0)

        compat_rows = [
            ("ok", "✓", "Linux Mint Cinnamon (X11) y escritorios X11 (XFCE, MATE, i3…)"),
            ("ok", "✓", "Texto, imágenes PNG, enlaces y arrastrar y soltar"),
            ("ok", "✓", "Cifrado local AES-256-GCM con llavero del sistema (libsecret)"),
            ("warn", "!", "Wayland: copia y panel funcionan, pero pegado automático y ventana activa requieren X11/XTEST"),
            ("warn", "!", "Otros escritorios: atajos globales configurados manualmente con portap"),
            ("no", "×", "Sin nube propia ni sincronización móvil"),
        ]
        for level, symbol, text in compat_rows:
            rbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            sym = Gtk.Label(label=symbol)
            sym.set_width_chars(2)
            sym.get_style_context().add_class(f"portap-compat-{level}")
            desc = Gtk.Label(label=i18n.tr(text))
            desc.set_xalign(0.0)
            desc.set_line_wrap(True)
            rbox.pack_start(sym, False, False, 0)
            rbox.pack_start(desc, True, True, 0)
            compat.pack_start(rbox, False, False, 0)

        # Estado en vivo del entorno actual
        import os

        sess = (os.environ.get("XDG_SESSION_TYPE") or "").upper() or (
            "X11" if os.environ.get("DISPLAY") else "?"
        )
        xt = i18n.tr("disponible") if x11.xtest_available() else i18n.tr("no disponible")
        live = Gtk.Label(
            label=i18n.tr("Sesión actual: {session} · XTEST: {xtest}").format(
                session=sess, xtest=xt
            )
        )
        live.set_xalign(0.0)
        live.get_style_context().add_class("dim-label")
        live.set_margin_top(4)
        compat.pack_start(live, False, False, 0)
        box.pack_start(compat, False, False, 0)
        return box

    # -- acciones ------------------------------------------------------------
    def _check_updates_async(self, button: Gtk.Button, status_label: Gtk.Label) -> None:
        button.set_sensitive(False)
        status_label.set_text(i18n.tr("Buscando actualizaciones…"))
        status_label.show()

        def worker() -> None:
            result = updater.check_for_updates()
            GLib.idle_add(self._on_update_checked, button, status_label, result)

        threading.Thread(target=worker, daemon=True).start()

    def _on_update_checked(
        self, button: Gtk.Button, status_label: Gtk.Label, result
    ) -> bool:
        if self._destroyed:
            return GLib.SOURCE_REMOVE
        button.set_sensitive(True)
        status_label.set_text(result.message)
        status_label.show()
        if result.status == "update-available":
            self._show_update_dialog(result)
        return GLib.SOURCE_REMOVE

    def _show_update_dialog(self, result) -> None:
        dialog = Gtk.Dialog(
            title=i18n.tr("Nueva versión disponible"),
            transient_for=self,
            modal=True,
        )
        dialog.add_button(i18n.tr("Cerrar"), Gtk.ResponseType.CANCEL)
        dialog.add_button(i18n.tr("Ver en GitHub"), Gtk.ResponseType.HELP)
        if result.deb_url:
            install_btn = dialog.add_button(
                i18n.tr("Descargar e instalar"), Gtk.ResponseType.OK
            )
            install_btn.get_style_context().add_class("suggested-action")
        area = dialog.get_content_area()
        area.set_spacing(8)
        area.set_border_width(14)
        heading = Gtk.Label()
        heading.set_markup(
            f"<b>{GLib.markup_escape_text(result.message)}</b>"
        )
        heading.set_xalign(0.0)
        area.pack_start(heading, False, False, 0)
        if result.notes:
            scroller = Gtk.ScrolledWindow()
            scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            scroller.set_size_request(420, 140)
            notes = Gtk.Label(label=result.notes)
            notes.set_xalign(0.0)
            notes.set_yalign(0.0)
            notes.set_line_wrap(True)
            scroller.add(notes)
            area.pack_start(scroller, True, True, 0)
        dialog.show_all()
        response = dialog.run()
        dialog.destroy()
        if response == Gtk.ResponseType.HELP:
            try:
                Gtk.show_uri(
                    Gdk.Screen.get_default(), result.release_url, Gdk.CURRENT_TIME
                )
            except Exception as exc:
                self._info(str(exc))
        elif response == Gtk.ResponseType.OK and result.deb_url:
            self._download_and_install_update(result)

    def _download_and_install_update(self, result) -> None:
        self._info(i18n.tr("Descargando e instalando la actualización… Esto puede tardar unos segundos."))

        def worker() -> None:
            tmp_dir = None
            try:
                tmp_dir, deb_path = updater.download_and_verify_deb(
                    result.deb_url, result.deb_name, result.deb_sha256
                )
                ok, msg = updater.install_deb(deb_path)
            except Exception as exc:
                ok, msg = False, str(exc)
            finally:
                if tmp_dir is not None:
                    shutil.rmtree(tmp_dir, ignore_errors=True)
            GLib.idle_add(lambda: (not self._destroyed and self._info(msg)) and False)

        threading.Thread(target=worker, daemon=True).start()

    def _on_action(self, _button, action_id: str) -> None:
        handlers = {
            "export-pinned": lambda: self._export("pinned"),
            "export-all": lambda: self._export("all"),
            "import-pinned": self._import,
            "import-all": self._import,
            "clear-now": self._clear_now,
            "reset-settings": self._reset_settings,
            "reset-position": self._reset_position,
            "open-data-folder": self._open_data_folder,
            "export-settings": self._export_settings,
            "import-settings": self._import_settings,
            "rotate-key": self._rotate_key,
        }
        handler = handlers.get(action_id)
        if handler is None:
            return
        try:
            handler()
        except DaemonError as exc:
            self._info(str(exc))
        except DaemonUnavailable:
            self._info(i18n.tr("El servicio de Portap no está en ejecución."))

    def _ask_export_password(self) -> str | None:
        """Pide una contraseña opcional para cifrar una exportación.

        Devuelve ``""`` si el usuario prefiere texto plano, la contraseña si
        quiere cifrar con Scrypt + AES-256-GCM, o ``None`` si cancela.
        """
        dialog = Gtk.Dialog(
            title=i18n.tr("Proteger exportación"),
            transient_for=self,
            modal=True,
        )
        dialog.add_buttons(
            i18n.tr("Cancelar"),
            Gtk.ResponseType.CANCEL,
            i18n.tr("Exportar sin cifrar"),
            Gtk.ResponseType.NO,
            i18n.tr("Cifrar y exportar"),
            Gtk.ResponseType.OK,
        )
        dialog.set_default_response(Gtk.ResponseType.OK)
        area = dialog.get_content_area()
        area.set_spacing(8)
        area.set_border_width(12)
        info = Gtk.Label(
            label=i18n.tr(
                "Opcional: cifra el archivo con Scrypt + AES-256-GCM. Si olvidas la contraseña no se podrá recuperar."
            )
        )
        info.set_xalign(0.0)
        info.set_line_wrap(True)
        info.set_max_width_chars(46)
        pw1 = Gtk.Entry()
        pw1.set_visibility(False)
        pw1.set_placeholder_text(i18n.tr("Contraseña"))
        pw2 = Gtk.Entry()
        pw2.set_visibility(False)
        pw2.set_placeholder_text(i18n.tr("Repetir contraseña"))
        pw2.set_activates_default(True)
        area.pack_start(info, False, False, 0)
        area.pack_start(pw1, False, False, 0)
        area.pack_start(pw2, False, False, 0)
        dialog.show_all()
        while True:
            response = dialog.run()
            if response == Gtk.ResponseType.CANCEL or response == Gtk.ResponseType.DELETE_EVENT:
                dialog.destroy()
                return None
            if response == Gtk.ResponseType.NO:
                dialog.destroy()
                return ""
            p1 = pw1.get_text()
            p2 = pw2.get_text()
            if not p1 or p1 != p2:
                self._info(i18n.tr("Las contraseñas no coinciden o están vacías."))
                continue
            dialog.destroy()
            return p1

    def _ask_import_password(self) -> str | None:
        dialog = Gtk.Dialog(
            title=i18n.tr("Copia cifrada"),
            transient_for=self,
            modal=True,
        )
        dialog.add_buttons(
            i18n.tr("Cancelar"),
            Gtk.ResponseType.CANCEL,
            i18n.tr("Descifrar"),
            Gtk.ResponseType.OK,
        )
        dialog.set_default_response(Gtk.ResponseType.OK)
        area = dialog.get_content_area()
        area.set_spacing(8)
        area.set_border_width(12)
        label = Gtk.Label(
            label=i18n.tr("Introduce la contraseña de esta copia cifrada:")
        )
        label.set_xalign(0.0)
        entry = Gtk.Entry()
        entry.set_visibility(False)
        entry.set_activates_default(True)
        area.pack_start(label, False, False, 0)
        area.pack_start(entry, False, False, 0)
        dialog.show_all()
        response = dialog.run()
        password = entry.get_text()
        dialog.destroy()
        return password if response == Gtk.ResponseType.OK else None

    def _rotate_key(self) -> None:
        confirmed, _dont_ask = dialogs.confirm(
            self,
            i18n.tr("Rotar clave de cifrado"),
            i18n.tr(
                "Se generará una nueva clave maestra de 256 bits y se re-cifrarán la base de datos y las imágenes. ¿Continuar?"
            ),
            i18n.tr("Rotar clave"),
            None,
        )
        if not confirmed:
            return
        result = self.client.rotate_key()
        self._refresh_status()
        self._info(
            i18n.tr(
                "Clave rotada: {items} elementos y {images} imágenes re-cifradas."
            ).format(
                items=result.get("items", 0),
                images=result.get("images", 0),
            )
        )

    def _export(self, scope: str) -> None:
        default_name = time.strftime(f"portap-{scope}-%Y%m%d-%H%M.json")
        chooser = Gtk.FileChooserDialog(
            title=i18n.tr("Exportar"),
            transient_for=self,
            action=Gtk.FileChooserAction.SAVE,
        )
        chooser.add_buttons(
            i18n.tr("Cancelar"),
            Gtk.ResponseType.CANCEL,
            i18n.tr("Guardar"),
            Gtk.ResponseType.ACCEPT,
        )
        chooser.set_do_overwrite_confirmation(True)
        chooser.set_current_name(default_name)
        if chooser.run() == Gtk.ResponseType.ACCEPT:
            path = Path(chooser.get_filename())
            chooser.destroy()
            password = self._ask_export_password()
            if password is None:
                return
            payload = self.client.export(scope)
            count = len(payload.get("items", []))
            if password:
                payload = crypto.encrypt_backup(payload, password)
            try:
                crypto.atomic_write_text(
                    path,
                    json.dumps(payload, indent=2, ensure_ascii=False),
                    mode=0o600,
                )
            except OSError as exc:
                self._info(i18n.tr("No se pudo escribir el archivo: {error}").format(error=exc))
                return
            msg_key = (
                "{n} elementos exportados (cifrados) a {path}"
                if password
                else "{n} elementos exportados a {path}"
            )
            self._info(i18n.tr(msg_key).format(n=count, path=path))
        else:
            chooser.destroy()

    def _import(self) -> None:
        chooser = Gtk.FileChooserDialog(
            title=i18n.tr("Importar"),
            transient_for=self,
            action=Gtk.FileChooserAction.OPEN,
        )
        chooser.add_buttons(
            i18n.tr("Cancelar"),
            Gtk.ResponseType.CANCEL,
            i18n.tr("Abrir"),
            Gtk.ResponseType.ACCEPT,
        )
        filters = Gtk.FileFilter()
        filters.set_name("JSON")
        filters.add_pattern("*.json")
        chooser.add_filter(filters)
        if chooser.run() == Gtk.ResponseType.ACCEPT:
            path = Path(chooser.get_filename())
            chooser.destroy()
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                self._info(i18n.tr("No se pudo leer el archivo: {error}").format(error=exc))
                return
            if crypto.is_encrypted_backup(payload):
                password = self._ask_import_password()
                if password is None:
                    return
                try:
                    payload = crypto.decrypt_backup(payload, password)
                except crypto.DecryptionError as exc:
                    self._info(str(exc))
                    return
            result = self.client.import_data(payload, replace=False)
            self._info(
                i18n.tr(
                    "Importación terminada: {added} nuevos, {updated} actualizados, {skipped} omitidos."
                ).format(**result)
            )
            self._refresh_status()
        else:
            chooser.destroy()

    def _clear_now(self) -> None:
        dialog = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.OK_CANCEL,
            text=i18n.tr("¿Vaciar el historial del portapapeles?"),
        )
        dialog.set_title(i18n.tr("Vaciar el historial"))
        check = Gtk.CheckButton(label=i18n.tr("Borrar también los elementos fijados"))
        check.set_margin_start(12)
        dialog.get_message_area().pack_start(check, False, False, 6)
        dialog.show_all()
        response = dialog.run()
        include_pinned = bool(check.get_active())
        dialog.destroy()
        if response == Gtk.ResponseType.OK:
            self.client.clear_all(include_pinned)
            self._refresh_status()

    def _reset_settings(self) -> None:
        dialog = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.OK_CANCEL,
            text=i18n.tr("¿Restablecer todos los ajustes a sus valores predeterminados?"),
        )
        dialog.set_title(i18n.tr("Restablecer los ajustes"))
        response = dialog.run()
        dialog.destroy()
        if response == Gtk.ResponseType.OK:
            self.config.reset_all()
            self._sync_all()
            self._refresh_status()

    def _export_settings(self) -> None:
        default_name = time.strftime("portap-settings-%Y%m%d-%H%M.json")
        chooser = Gtk.FileChooserDialog(
            title=i18n.tr("Exportar ajustes"),
            transient_for=self,
            action=Gtk.FileChooserAction.SAVE,
        )
        chooser.add_buttons(
            i18n.tr("Cancelar"),
            Gtk.ResponseType.CANCEL,
            i18n.tr("Guardar"),
            Gtk.ResponseType.ACCEPT,
        )
        chooser.set_do_overwrite_confirmation(True)
        chooser.set_current_name(default_name)
        if chooser.run() == Gtk.ResponseType.ACCEPT:
            path = Path(chooser.get_filename())
            chooser.destroy()
            payload = self.config.export_settings()
            try:
                crypto.atomic_write_text(
                    path,
                    json.dumps(payload, indent=2, ensure_ascii=False),
                    mode=0o600,
                )
            except OSError as exc:
                self._info(i18n.tr("No se pudo escribir el archivo: {error}").format(error=exc))
                return
            self._info(
                i18n.tr("{n} ajustes exportados a {path}").format(
                    n=len(payload["settings"]), path=path
                )
            )
        else:
            chooser.destroy()

    def _import_settings(self) -> None:
        chooser = Gtk.FileChooserDialog(
            title=i18n.tr("Importar ajustes"),
            transient_for=self,
            action=Gtk.FileChooserAction.OPEN,
        )
        chooser.add_buttons(
            i18n.tr("Cancelar"),
            Gtk.ResponseType.CANCEL,
            i18n.tr("Abrir"),
            Gtk.ResponseType.ACCEPT,
        )
        filters = Gtk.FileFilter()
        filters.set_name("JSON")
        filters.add_pattern("*.json")
        chooser.add_filter(filters)
        if chooser.run() != Gtk.ResponseType.ACCEPT:
            chooser.destroy()
            return
        path = Path(chooser.get_filename())
        chooser.destroy()
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            self._info(i18n.tr("No se pudo leer el archivo: {error}").format(error=exc))
            return
        confirm = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            message_type=Gtk.MessageType.QUESTION,
            buttons=Gtk.ButtonsType.OK_CANCEL,
            text=i18n.tr("¿Importar ajustes? Se sustituirán los actuales."),
        )
        response = confirm.run()
        confirm.destroy()
        if response != Gtk.ResponseType.OK:
            return
        result = self.config.import_settings(payload)
        self._sync_all()
        self._load_css()
        self._refresh_status()
        self._info(
            i18n.tr("Ajustes importados: {applied}. Omitidos: {skipped}.").format(
                applied=result["applied"], skipped=len(result["skipped"])
            )
        )

    def _open_data_folder(self) -> None:
        folder = paths.data_dir()
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        try:
            Gtk.show_uri(
                Gdk.Screen.get_default(),
                folder.resolve().as_uri(),
                Gdk.CURRENT_TIME,
            )
        except Exception as exc:
            self._info(i18n.tr("No se pudo abrir la carpeta: {error}").format(error=exc))

    def _reset_position(self) -> None:
        self.config.set("remember-position", False)
        self.config.set("panel-x", 0)
        self.config.set("panel-y", 0)
        self._sync_all()

    def _info(self, message: str) -> None:
        dialog = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            message_type=Gtk.MessageType.INFO,
            buttons=Gtk.ButtonsType.OK,
            text=message,
        )
        dialog.set_title("Portap")
        dialog.run()
        dialog.destroy()

    # -- sincronización ------------------------------------------------------
    def _on_sidebar_activated(self, _listbox, row) -> None:
        if row is None:
            return
        category_id = getattr(row, "category_id", None)
        if category_id:
            self.stack.set_visible_child_name(category_id)

    def _on_config_changed(self, _key: str) -> None:
        if self._destroyed:
            return
        GLib.idle_add(self._sync_all)
        GLib.idle_add(self._load_css)

    def _sync_all(self) -> bool:
        if self._destroyed:
            return GLib.SOURCE_REMOVE
        self._updating = True
        try:
            for callback in list(self._sync_cbs):
                try:
                    callback()
                except Exception as exc:  # se registra, no se silencia
                    print(f"portap-settings: sincronizar: {exc!r}", file=sys.stderr)
        finally:
            self._updating = False
        return GLib.SOURCE_REMOVE

    def _refresh_status(self) -> None:
        if self._destroyed:
            return GLib.SOURCE_REMOVE
        try:
            self._status = self.client.status()
        except DaemonUnavailable:
            self._status = {}
        self._updating = True
        try:
            for callback in list(self._status_cbs):
                try:
                    callback()
                except Exception as exc:  # se registra, no se silencia
                    print(f"portap-settings: estado: {exc!r}", file=sys.stderr)
        finally:
            self._updating = False
        return GLib.SOURCE_REMOVE
