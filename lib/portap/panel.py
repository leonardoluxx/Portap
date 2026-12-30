"""Ventana flotante del historial de Portap (GTK3).

Cliente puro de D-Bus + GSettings. Se arrastra desde la cabecera y recuerda la
posición si el usuario la cambia.

Pegado automático: al mostrarse recuerda la ventana activa; al elegir un
elemento copia por D-Bus, **verifica que el portapapeles contiene exactamente
ese elemento** (con reintentos acotados) y solo entonces oculta el panel,
reactiva la ventana e inyecta Ctrl+V / Ctrl+Shift+V con XTEST. Si la
verificación falla no se pega nada y se avisa de que se pulse Ctrl+V.
"""

from __future__ import annotations

import re
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkX11", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Pango", "1.0")
gi.require_version("Gio", "2.0")

from gi.repository import (  # noqa: E402
    Gdk,
    GdkPixbuf,
    GdkX11,
    Gio,
    GLib,
    Gtk,
    Pango,
)

from . import appearance, crypto, dialogs, i18n, paths, x11
from .format import human_size
from .client import DaemonClient, DaemonUnavailable
from .config import Config
from .paste_rules import plan_paste

def log_error(context: str, exc: BaseException) -> None:
    """Registra un error del panel en stderr y en ~/.cache/portap/panel-errors.log.

    Los errores dentro de callbacks de GTK no deben dejar la interfaz a medias
    en silencio (p. ej. una lista vacía): se registran para poder diagnosticarlos.
    """
    import traceback

    text = (
        f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {context}: {exc!r}\n"
        + "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    )
    print(text, file=sys.stderr, end="")
    crypto.append_private_log(paths.cache_dir() / "panel-errors.log", text + "\n")


def _safe_http_url(value: str) -> str | None:
    """Devuelve la URL limpia si usa http/https y no contiene caracteres de control."""
    clean = (value or "").strip()
    if not clean or any(ch in clean for ch in ("\r", "\n", "\x00")):
        return None
    try:
        parsed = urlsplit(clean)
    except ValueError:
        return None
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return None
    return clean


def _pixbuf_from_bytes(
    raw: bytes | None, max_px: int | None = None
) -> GdkPixbuf.Pixbuf | None:
    """Decodifica una imagen PNG desde memoria con GdkPixbufLoader."""
    if not raw:
        return None
    try:
        loader = GdkPixbuf.PixbufLoader.new_with_type("png")
        loader.write(raw)
        loader.close()
        pixbuf = loader.get_pixbuf()
    except GLib.Error:
        return None
    if pixbuf is None:
        return None
    if max_px and max(pixbuf.get_width(), pixbuf.get_height()) > max_px:
        scale = max_px / max(1, max(pixbuf.get_width(), pixbuf.get_height()))
        scaled = pixbuf.scale_simple(
            max(1, int(pixbuf.get_width() * scale)),
            max(1, int(pixbuf.get_height() * scale)),
            GdkPixbuf.InterpType.BILINEAR,
        )
        return scaled or pixbuf
    return pixbuf


ROW_LIMIT = 300
SEARCH_DEBOUNCE_MS = 70
FOCUS_OUT_DELAY_MS = 180
PASTE_DELAY_MS = 110
VERIFY_DELAY_MS = 45
VERIFY_ATTEMPTS = 3
POSITION_SAVE_DELAY_MS = 350
UNDO_VISIBLE_MS = 9000
THUMB_PX = 46



_OPERATOR_PREFIXES = (
    "is:",
    "in:",
    "tag:",
    "etiqueta:",
    "after:",
    "before:",
    "desde:",
    "hasta:",
    "antes:",
)

_CHIP_LABELS = {
    "is:image": "Imágenes",
    "is:imagen": "Imágenes",
    "is:text": "Texto",
    "is:texto": "Texto",
    "is:pinned": "Fijados",
    "is:link": "Enlaces",
    "is:today": "Hoy",
    "is:week": "Últimos 7 días",
}


def highlight_markup(text: str, query: str) -> str:
    """Escapa para Pango y resalta las palabras libres de la búsqueda en negrita.

    El resaltado se busca en el texto original y cada trozo se escapa por
    separado: buscar sobre el texto ya escapado rompería las entidades de
    Pango (p. ej. buscar «amp» o «a» dentro de «&amp;»).
    """
    text = text or ""
    words = [
        word
        for word in (query or "").split()
        if word and not word.lower().startswith(_OPERATOR_PREFIXES)
    ]
    if not words:
        return GLib.markup_escape_text(text)
    pattern = re.compile(
        "("
        + "|".join(
            re.escape(word)
            for word in sorted(set(words), key=len, reverse=True)
            if word
        )
        + ")",
        re.IGNORECASE,
    )
    pieces: list[str] = []
    last = 0
    for match in pattern.finditer(text):
        pieces.append(GLib.markup_escape_text(text[last:match.start()]))
        pieces.append("<b>" + GLib.markup_escape_text(match.group(0)) + "</b>")
        last = match.end()
    pieces.append(GLib.markup_escape_text(text[last:]))
    return "".join(pieces)


def query_chips(query: str) -> list[tuple[str, str]]:
    """Describe los operadores reconocidos de la búsqueda como (token, etiqueta)."""
    chips: list[tuple[str, str]] = []
    for token in (query or "").split():
        low = token.lower()
        if low in _CHIP_LABELS:
            chips.append((token, i18n.tr(_CHIP_LABELS[low])))
        elif low.startswith("in:") and len(token) > 3:
            chips.append((token, i18n.tr("De: {app}").format(app=token[3:])))
        elif low.startswith(("tag:", "etiqueta:")) and len(token) > 4:
            chips.append((token, "#" + token.split(":", 1)[1]))
        elif low.startswith(("after:", "desde:")) and ":" in token:
            value = token.split(":", 1)[1]
            if value:
                chips.append((token, i18n.tr("Desde {value}").format(value=value)))
        elif low.startswith(("before:", "hasta:", "antes:")) and ":" in token:
            value = token.split(":", 1)[1]
            if value:
                chips.append((token, i18n.tr("Hasta {value}").format(value=value)))
    return chips


def clamp_position(
    x: int, y: int, ax: int, ay: int, aw: int, ah: int, width: int, height: int
) -> tuple[int, int]:
    """Mantiene una posición recordada dentro del área útil del monitor."""
    min_x, max_x = ax, ax + max(0, aw - width)
    min_y, max_y = ay, ay + max(0, ah - height)
    return max(min_x, min(int(x), max_x)), max(min_y, min(int(y), max_y))


def format_timestamp(ts: float, mode: str = "relative") -> str:
    if mode == "clock":
        return time.strftime("%H:%M", time.localtime(ts))
    if mode == "date":
        return time.strftime("%d/%m %H:%M", time.localtime(ts))
    return relative_time(ts)


def relative_time(ts: float) -> str:
    delta = max(0, int(time.time() - ts))
    if delta < 45:
        return i18n.tr("ahora")
    if delta < 3600:
        return i18n.tr("hace {n} min").format(n=max(1, delta // 60))
    if delta < 86400:
        return i18n.tr("hace {n} h").format(n=delta // 3600)
    if delta < 7 * 86400:
        return i18n.tr("hace {n} d").format(n=delta // 86400)
    return time.strftime("%d/%m/%y", time.localtime(ts))


class PanelWindow(Gtk.Window):
    def __init__(self) -> None:
        super().__init__(title="Portap")
        self.client = DaemonClient()
        self.config = Config()
        i18n.set_language(self.config.language())
        self._items: list[dict] = []
        self._rows: list[Gtk.ListBoxRow] = []
        self._search_source = 0
        self._focus_out_source = 0
        self._anim_source = 0
        self._position_source = 0
        self._target_window = None
        self._last_query = ""
        self._fade = 1.0
        self._pending_paste: tuple | None = None
        self._modal_open = False
        self._row_dragging = False
        self._undo_source = 0
        self._undo_active = False
        self._thumb_cache: dict[str, GdkPixbuf.Pixbuf] = {}
        self._refresh_source = 0
        self._dragging = False
        self._drag_origin: tuple[int, int] | None = None
        self._drag_last: tuple[int, int] | None = None
        self._drag_stable = 0
        self._css_provider = Gtk.CssProvider()
        self._is_private = False
        self._last_status: tuple | None = None
        self._row_menu: Gtk.Menu | None = None
        self._menu_open = False
        self._config_handler: int | None = None

        self.set_decorated(False)
        self.set_resizable(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_above(True)
        self.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        self.set_accept_focus(True)
        self.set_focus_on_map(True)
        self.stick()
        self.get_style_context().add_class("portap-panel")
        self._apply_rgba_visual()

        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(),
            self._css_provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )
        self._build_ui()
        self.apply_theme()

        self.connect("key-press-event", self._on_key_press)
        self.connect("focus-out-event", self._on_focus_out)
        self.connect("button-release-event", self._on_button_release)
        self._config_handler = self.config.on_change(self._on_config_changed)
        self.connect("destroy", self._on_destroy)

    # -- construcción --------------------------------------------------------
    def _apply_rgba_visual(self) -> None:
        screen = self.get_screen()
        visual = screen.get_rgba_visual() if screen else None
        if visual is not None and screen.is_composited():
            self.set_visual(visual)
            self.set_app_paintable(True)

    def _build_ui(self) -> None:
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        outer.get_style_context().add_class("portap-surface")
        self.surface = outer
        self.add(outer)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        header.get_style_context().add_class("portap-header")
        header.connect("button-press-event", self._on_header_press)
        self.header = header
        outer.pack_start(header, False, False, 0)

        # Zona de agarre explícita: el resto de la cabecera lo ocupan el campo
        # de búsqueda y los botones, así que hace falta un punto donde arrastrar.
        handle = Gtk.EventBox()
        handle.get_style_context().add_class("portap-drag-handle")
        handle.set_tooltip_text(i18n.tr("Arrastra para mover el panel"))
        handle.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        handle.add(
            Gtk.Image.new_from_icon_name(
                "list-drag-handle-symbolic", Gtk.IconSize.BUTTON
            )
        )
        handle.connect("button-press-event", self._on_header_press)
        handle.connect("realize", self._on_handle_realize)
        self.drag_handle = handle
        header.pack_start(handle, False, False, 0)

        chips_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        chips_bar.get_style_context().add_class("portap-chips")
        chips_bar.set_visible(False)
        self.chips_bar = chips_bar
        outer.pack_start(chips_bar, False, False, 0)

        self.search = Gtk.SearchEntry()
        self.search.set_placeholder_text(i18n.tr("Buscar en el historial…"))
        self.search.set_tooltip_text(
            i18n.tr(
                "Operadores: is:image · is:text · is:pinned · is:link · is:today · is:week · in:aplicación · tag:etiqueta · after:7d · before:2026-01-01"
            )
        )
        self.search.get_style_context().add_class("portap-search")
        self.search.set_hexpand(True)
        self.search.connect("changed", self._on_search_changed)
        self.search.connect("activate", lambda *_: self._copy_selected())
        header.pack_start(self.search, True, True, 0)

        self.private_button = self._icon_button(
            "changes-prevent-symbolic", i18n.tr("Modo privado (pausa el registro)")
        )
        self.private_button.connect("clicked", self._on_private_clicked)
        header.pack_start(self.private_button, False, False, 0)

        self.settings_button = self._icon_button(
            "emblem-system-symbolic", i18n.tr("Ajustes")
        )
        self.settings_button.connect("clicked", self._on_settings_clicked)
        header.pack_start(self.settings_button, False, False, 0)

        self.clear_button = self._icon_button(
            "user-trash-symbolic", i18n.tr("Vaciar el historial")
        )
        self.clear_button.connect("clicked", self._on_clear_clicked)
        header.pack_start(self.clear_button, False, False, 0)

        self.close_button = self._icon_button(
            "window-close-symbolic", i18n.tr("Cerrar (Esc)")
        )
        self.close_button.connect("clicked", lambda *_: self.hide_panel())
        header.pack_start(self.close_button, False, False, 0)

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_vexpand(True)
        scroller.get_style_context().add_class("portap-list")
        outer.pack_start(scroller, True, True, 0)
        self.scroller = scroller

        self.listbox = Gtk.ListBox()
        self.listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.listbox.set_activate_on_single_click(
            bool(self.config.get("single-click-paste"))
        )
        self.listbox.connect("row-activated", self._on_row_activated)
        self.listbox.connect("button-press-event", self._on_listbox_button_press)
        scroller.add(self.listbox)

        empty_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        empty_box.set_halign(Gtk.Align.CENTER)
        empty_box.get_style_context().add_class("portap-empty-box")
        empty_icon = Gtk.Image.new_from_icon_name(
            "edit-paste-symbolic", Gtk.IconSize.DIALOG
        )
        empty_icon.get_style_context().add_class("portap-empty-icon")
        self.empty_label = Gtk.Label()
        self.empty_label.get_style_context().add_class("portap-empty")
        self.empty_label.set_justify(Gtk.Justification.CENTER)
        empty_box.pack_start(empty_icon, False, False, 0)
        empty_box.pack_start(self.empty_label, False, False, 0)
        self.empty_box = empty_box
        outer.pack_start(empty_box, False, False, 0)

        # Barra de «deshacer» tras un borrado (se oculta sola a los segundos)
        undo_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        undo_bar.get_style_context().add_class("portap-undo")
        self.undo_label = Gtk.Label(label="")
        self.undo_label.set_xalign(0.0)
        self.undo_label.set_hexpand(True)
        self.undo_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.undo_button = Gtk.Button(label=i18n.tr("Deshacer"))
        self.undo_button.set_relief(Gtk.ReliefStyle.NONE)
        self.undo_button.connect("clicked", lambda *_: self.undo_last())
        undo_bar.pack_start(self.undo_label, True, True, 0)
        undo_bar.pack_start(self.undo_button, False, False, 0)
        undo_bar.hide()
        self.undo_bar = undo_bar
        outer.pack_start(undo_bar, False, True, 0)

        footer_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        footer_box.get_style_context().add_class("portap-footer")
        self.footer = footer_box
        self.footer_hints = Gtk.Label(label="")
        self.footer_hints.set_xalign(0.0)
        self.footer_hints.set_hexpand(True)
        self.footer_hints.set_ellipsize(Pango.EllipsizeMode.END)
        self.footer_count = Gtk.Label(label="")
        self.footer_count.set_xalign(1.0)
        self.footer_count.get_style_context().add_class("portap-footer-count")
        footer_box.pack_start(self.footer_hints, True, True, 0)
        footer_box.pack_start(self.footer_count, False, False, 0)
        outer.pack_start(footer_box, False, True, 0)

    def _icon_button(self, icon_name: str, tooltip: str) -> Gtk.Button:
        button = Gtk.Button()
        image = Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.BUTTON)
        button.set_image(image)
        button.set_relief(Gtk.ReliefStyle.NONE)
        button.set_tooltip_text(tooltip)
        button.set_valign(Gtk.Align.CENTER)
        button.get_style_context().add_class("portap-icon-button")
        return button

    # -- tema y ajustes en vivo ----------------------------------------------
    def apply_theme(self) -> None:
        snapshot = self.config.snapshot()
        settings = Gtk.Settings.get_default()
        theme = str(snapshot.get("theme") or "system")
        if settings is not None:
            if theme == "dark":
                settings.set_property("gtk-application-prefer-dark-theme", True)
            elif theme == "light":
                settings.set_property("gtk-application-prefer-dark-theme", False)
        try:
            self._css_provider.load_from_data(
                appearance.build_panel_css(snapshot).encode("utf-8")
            )
        except GLib.Error as exc:
            # Un error de sintaxis CSS invalida todo el proveedor: se avisa en
            # lugar de dejar el panel sin estilos (p. ej. sin el fondo).
            print(f"portap panel: CSS inválido: {exc.message}", file=sys.stderr)
        width = max(360, int(snapshot.get("panel-width", 660)))
        height = max(220, int(snapshot.get("panel-height", 540)))
        self.set_size_request(width, height)
        self.resize(width, height)
        self._apply_visibility_prefs(snapshot)
        self.set_opacity(self._target_opacity(snapshot))

    def _apply_visibility_prefs(self, snapshot: dict) -> None:
        show_header = bool(snapshot.get("show-header", True))
        show_footer = bool(snapshot.get("show-footer", True))
        self.header.set_visible(show_header)
        self.footer.set_visible(show_footer)

    @staticmethod
    def _target_opacity(snapshot: dict) -> float:
        # La opacidad de ventana se reserva para las animaciones: el fondo
        # translúcido se hace con bg-opacity en el CSS de la superficie.
        return 1.0

    def _on_config_changed(self, key: str) -> None:
        if key == "language":
            i18n.set_language(self.config.language())
            self._apply_language()
        if key in (
            "theme",
            "corner-radius",
            "border-width",
            "border-color",
            "shadow-intensity",
            "accent-color",
            "bg-color",
            "fg-color",
            "bg-opacity",
            "font-scale",
            "row-density",
            "row-spacing",
            "row-radius",
            "panel-width",
            "panel-height",
            "show-header",
            "show-footer",
        ):
            self.apply_theme()
        if key == "single-click-paste":
            self.listbox.set_activate_on_single_click(
                bool(self.config.get("single-click-paste"))
            )
        if key in (
            "show-thumbnails",
            "show-row-buttons",
            "show-item-numbers",
            "timestamp-format",
            "preview-lines",
            "show-metadata",
            "show-source",
            "sort-order",
            "max-items",
            "pinned-survive-clear",
        ) and self.get_visible():
            self.refresh(keep_uuid=self._selected_uuid())

    def _apply_language(self) -> None:
        self.search.set_placeholder_text(i18n.tr("Buscar en el historial…"))
        self.search.set_tooltip_text(
            i18n.tr(
                "Operadores: is:image · is:text · is:pinned · is:link · is:today · is:week · in:aplicación · tag:etiqueta · after:7d · before:2026-01-01"
            )
        )
        self.drag_handle.set_tooltip_text(i18n.tr("Arrastra para mover el panel"))
        self.settings_button.set_tooltip_text(i18n.tr("Ajustes"))
        self.clear_button.set_tooltip_text(i18n.tr("Vaciar el historial"))
        self.close_button.set_tooltip_text(i18n.tr("Cerrar (Esc)"))
        self.undo_button.set_label(i18n.tr("Deshacer"))
        self._update_private_button(bool(self._is_private))
        self._update_chips()
        if self.get_visible():
            self.refresh(keep_uuid=self._selected_uuid())
        elif self._last_status is not None:
            self._set_footer(*self._last_status)

    # -- datos ---------------------------------------------------------------
    def _selected_uuid(self) -> str | None:
        row = self.listbox.get_selected_row()
        return getattr(row, "portap_uuid", None) if row is not None else None

    # -- deshacer ------------------------------------------------------------
    def _show_undo(self, message: str) -> None:
        self._undo_active = True
        self.undo_label.set_text(message)
        self.undo_bar.show_all()
        if self._undo_source:
            GLib.source_remove(self._undo_source)
        self._undo_source = GLib.timeout_add(UNDO_VISIBLE_MS, self._hide_undo)

    def _hide_undo(self) -> bool:
        self._undo_source = 0
        self._undo_active = False
        if self.undo_bar is not None:
            self.undo_bar.hide()
        return GLib.SOURCE_REMOVE

    def undo_last(self) -> None:
        try:
            ok = self.client.undo_delete()
        except DaemonUnavailable:
            self._notify(
                i18n.tr("Portap"),
                i18n.tr("El demonio de Portap no está en ejecución."),
            )
            return
        self._hide_undo()
        if ok:
            self.refresh()
        else:
            self._notify(i18n.tr("Portap"), i18n.tr("Nada que deshacer"))

    def _set_footer(
        self, total: int | None, private: bool = False, profile: str = ""
    ) -> None:
        self._last_status = (total, private, profile)
        paste_auto = bool(self.config.get("paste-auto"))
        hint_key = (
            "↑↓ mover · Enter pegar · Del borrar · Ctrl+P fijar · Esc cerrar"
            if paste_auto
            else "↑↓ mover · Enter copiar · Del borrar · Ctrl+P fijar · Esc cerrar"
        )
        self.footer_hints.set_text(i18n.tr(hint_key))
        if total is None:
            self.footer_count.set_text(i18n.tr("Demonio no disponible"))
            return
        count_text = f"{total} {i18n.tr('en el historial')}"
        if private:
            count_text += " · " + i18n.tr("MODO PRIVADO")
        if profile:
            count_text += " · " + i18n.tr("perfil: {name}").format(name=profile)
        self.footer_count.set_text(count_text)

    def schedule_refresh(self, delay_ms: int = 60) -> None:
        """Agrupa varios avisos de cambio seguidos en un solo repintado."""
        if self._refresh_source:
            return
        def _tick() -> bool:
            self._refresh_source = 0
            if self.get_visible():
                self.refresh()
            return GLib.SOURCE_REMOVE

        self._refresh_source = GLib.timeout_add(delay_ms, _tick)

    def refresh(self, keep_uuid: str | None = None) -> None:
        try:
            self._refresh(keep_uuid)
        except Exception as exc:  # nunca dejar la lista a medias en silencio
            log_error("refresh", exc)
            self._set_footer(None)

    def _refresh(self, keep_uuid: str | None = None) -> None:
        query = self.search.get_text().strip()
        max_items = int(self.config.get("max-items") or 0)
        limit = ROW_LIMIT if max_items <= 0 else min(ROW_LIMIT, max_items + 200)
        try:
            items = self.client.list_items(query, limit)
            status = self.client.status()
        except DaemonUnavailable:
            self._show_empty(
                i18n.tr("El demonio de Portap no está en ejecución.")
                + "\n"
                + i18n.tr("Inicia sesión de nuevo o ejecuta «portapd».")
            )
            self._set_footer(None)
            return
        if max_items > 0:
            shown = 0
            filtered: list[dict] = []
            for item in items:
                if item["pinned"]:
                    filtered.append(item)
                elif shown < max_items:
                    filtered.append(item)
                    shown += 1
            items = filtered
        self._items = items
        self._render(items, keep_uuid)
        self._update_private_button(bool(status.get("private_mode")))
        self._set_footer(
            int(status.get("count", 0)),
            bool(status.get("private_mode")),
            str(status.get("active_profile") or ""),
        )
        # Si hay algo que deshacer en el servicio, se ofrece también al reabrir
        if status.get("undo_available"):
            if not self.undo_bar.get_visible():
                self._show_undo(i18n.tr("Elemento eliminado"))
        elif self.undo_bar.get_visible():
            self._hide_undo()

    def _render(self, items: list[dict], keep_uuid: str | None) -> None:
        for child in self.listbox.get_children():
            self.listbox.remove(child)
        self._rows = []
        if not items:
            query = self.search.get_text().strip()
            if query:
                self._show_empty(
                    i18n.tr("No hay resultados para «{query}».").format(query=query)
                )
            else:
                self._show_empty(
                    i18n.tr(
                        "No hay nada que mostrar.\nCopia algo con Ctrl+C y vuelve a pulsar Super+V."
                    )
                )
            return
        self.empty_box.hide()
        pinned = [i for i in items if i["pinned"]]
        rest = [i for i in items if not i["pinned"]]
        if pinned:
            self._add_section(i18n.tr("Fijados"))
            for item in pinned:
                self._add_row(item)
        if rest:
            if pinned:
                self._add_section(i18n.tr("Reciente"))
            for item in rest:
                self._add_row(item)
        self._select_row_by_uuid(keep_uuid)

    def _add_section(self, title: str) -> None:
        row = Gtk.ListBoxRow()
        row.set_selectable(False)
        row.set_activatable(False)
        row.get_style_context().add_class("portap-section-row")
        label = Gtk.Label(label=title.upper())
        label.set_xalign(0.0)
        label.get_style_context().add_class("portap-section")
        row.add(label)
        self.listbox.add(row)
        # show_all() de la ventana ya se llamó una vez: los widgets nuevos hay
        # que mostrarlos explícitamente o quedarían invisibles (lista en blanco).
        row.show_all()

    def _add_row(self, item: dict) -> None:
        try:
            row = self._make_row(item, index=len(self._rows) + 1)
        except Exception as exc:  # una fila problemática no tumba la lista
            log_error(f"fila {item.get('uuid', '?')[:8]}", exc)
            return
        self.listbox.add(row)
        row.show_all()
        self._rows.append(row)

    def _select_row_by_uuid(self, keep_uuid: str | None) -> None:
        if keep_uuid:
            for row in self._rows:
                if getattr(row, "portap_uuid", None) == keep_uuid:
                    self.listbox.select_row(row)
                    return
        if self._rows and self.listbox.get_selected_row() is None:
            # Por defecto se selecciona el elemento más reciente (el primero de
            # «Reciente»), no el primer fijado: así Super+V + Enter pega lo
            # último copiado aunque haya fijados.
            for row in self._rows:
                item = getattr(row, "portap_item", None)
                if item and not item["pinned"]:
                    self.listbox.select_row(row)
                    return
            self.listbox.select_row(self._rows[0])

    def _show_empty(self, message: str) -> None:
        for child in self.listbox.get_children():
            self.listbox.remove(child)
        self._items = []
        self._rows = []
        self.empty_label.set_text(message)
        self.empty_box.show_all()

    def _make_row(self, item: dict, index: int = 0) -> Gtk.ListBoxRow:
        row = Gtk.ListBoxRow()
        row.portap_uuid = item["uuid"]
        row.portap_item = item

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)

        if bool(self.config.get("show-item-numbers")) and 1 <= index <= 9:
            badge = Gtk.Label(label=str(index))
            badge.set_valign(Gtk.Align.CENTER)
            badge.set_halign(Gtk.Align.CENTER)
            badge.set_tooltip_text(i18n.tr("Pulsa Alt+{n} para pegar").format(n=index))
            badge.get_style_context().add_class("portap-index-badge")
            box.pack_start(badge, False, False, 0)

        if item["kind"] == "image":
            preview_icon = self._thumb_widget(item)
        else:
            preview_icon = Gtk.Image.new_from_icon_name(
                "text-x-generic-symbolic", Gtk.IconSize.DND
            )
            preview_icon.get_style_context().add_class("portap-kind-icon")
        preview_icon.set_valign(Gtk.Align.CENTER)
        box.pack_start(preview_icon, False, False, 0)

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        text_box.set_hexpand(True)

        lines_pref = max(1, min(5, int(self.config.get("preview-lines") or 2)))
        ts_mode = str(self.config.get("timestamp-format") or "relative")
        if item["kind"] == "image":
            headline = f"{i18n.tr('Imagen')} {item['width']}×{item['height']}"
            meta = (
                f"{i18n.tr('imagen')} · {human_size(item['bytes'])} · "
                f"{format_timestamp(item['updated_at'], ts_mode)}"
            )
        else:
            raw = item["preview"] or ""
            headline = " ".join(raw.split())
            if item.get("truncated"):
                headline = headline + " …"
            lines = item.get("lines", 1)
            meta = (
                f"{i18n.tr('texto')} · {human_size(item['bytes'])} · {lines} "
                f"{i18n.tr('línea') if lines == 1 else i18n.tr('líneas')} · "
                f"{format_timestamp(item['updated_at'], ts_mode)}"
            )
            if not headline:
                headline = i18n.tr("(texto vacío)")
        source = ""
        if item.get("source") and bool(self.config.get("show-source", True)):
            source = str(item["source"])
        tags = list(item.get("tags") or [])
        if tags:
            shown = " ".join(f"#{tag}" for tag in tags[:4])
            meta += f" · {shown}" + (" …" if len(tags) > 4 else "")
        if int(item.get("uses") or 0) > 0:
            meta += f" · {item['uses']}×"

        title = Gtk.Label()
        query = self.search.get_text().strip()
        if query and item["kind"] != "image":
            title.set_markup(highlight_markup(headline, query))
        else:
            title.set_text(headline)
        title.set_xalign(0.0)
        title.set_line_wrap(True)
        title.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        title.set_lines(lines_pref)
        title.set_ellipsize(Pango.EllipsizeMode.END)
        title.get_style_context().add_class("portap-preview")
        text_box.pack_start(title, False, False, 0)

        if bool(self.config.get("show-metadata")):
            meta_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            meta_label = Gtk.Label(label=meta)
            meta_label.set_xalign(0.0)
            meta_label.set_ellipsize(Pango.EllipsizeMode.END)
            meta_label.get_style_context().add_class("portap-meta")
            meta_row.pack_start(meta_label, False, False, 0)
            if source:
                source_button = Gtk.Button(label=source)
                source_button.set_relief(Gtk.ReliefStyle.NONE)
                source_button.set_tooltip_text(
                    i18n.tr("Filtrar por esta aplicación")
                )
                source_button.get_style_context().add_class("portap-chip")
                source_button.get_style_context().add_class("portap-meta")
                source_button.set_valign(Gtk.Align.CENTER)
                source_button.connect(
                    "clicked", lambda _b, app=source: self._toggle_in_token(app)
                )
                meta_row.pack_start(source_button, False, False, 0)
            text_box.pack_start(meta_row, False, False, 0)
        box.pack_start(text_box, True, True, 0)

        if bool(self.config.get("show-row-buttons")):
            pin_icon = "starred-symbolic" if item["pinned"] else "non-starred-symbolic"
            pin_button = self._icon_button(
                pin_icon, i18n.tr("Desfijar") if item["pinned"] else i18n.tr("Fijar")
            )
            pin_button.connect(
                "clicked",
                lambda _b, uid=item["uuid"], p=item["pinned"]: self._toggle_pin(uid, p),
            )
            box.pack_start(pin_button, False, False, 0)

            delete_button = self._icon_button(
                "edit-delete-symbolic", i18n.tr("Borrar entrada")
            )
            delete_button.connect(
                "clicked",
                lambda _b, uid=item["uuid"], row=row: self._delete_row(uid, row),
            )
            box.pack_start(delete_button, False, False, 0)

        # EventBox sin ventana propia (solo entrada): permite arrastrar y
        # soltar sin tapar el color de fondo ni la selección de la fila.
        event_box = Gtk.EventBox()
        event_box.set_visible_window(False)
        event_box.add(box)
        row.add(event_box)
        try:
            event_box.drag_source_set(
                Gdk.ModifierType.BUTTON1_MASK, [], Gdk.DragAction.COPY
            )
            if item["kind"] == "image":
                event_box.drag_source_add_image_targets()
                icon_name = "image-x-generic-symbolic"
            else:
                event_box.drag_source_add_text_targets()
                if item.get("link"):
                    target_list = event_box.drag_source_get_target_list()
                    if target_list is None:
                        target_list = Gtk.TargetList.new([])
                    target_list.add(
                        Gdk.Atom.intern("text/uri-list", False), 0, 2
                    )
                    event_box.drag_source_set_target_list(target_list)
                    icon_name = "insert-link-symbolic"
                else:
                    icon_name = "text-x-generic-symbolic"
            event_box.connect(
                "drag-begin", self._on_row_drag_begin, icon_name, item
            )
            event_box.connect("drag-data-get", self._on_row_drag_data, item)
            event_box.connect("drag-end", self._on_row_drag_end)
        except Exception as exc:  # el arrastre es opcional: nunca romper la fila
            log_error("drag_source", exc)
        return row

    def _on_row_drag_begin(
        self, _widget, context, icon_name, item=None
    ) -> None:
        """Protege el panel durante el arrastre y muestra vista previa."""
        self._row_dragging = True
        if self._focus_out_source:
            GLib.source_remove(self._focus_out_source)
            self._focus_out_source = 0
        try:
            if item and item.get("kind") == "image":
                pixbuf = self._thumb_pixbuf(item)
                if pixbuf is not None:
                    Gtk.drag_set_icon_pixbuf(
                        context,
                        pixbuf,
                        pixbuf.get_width() // 2,
                        pixbuf.get_height() // 2,
                    )
                    return
            Gtk.drag_set_icon_name(context, icon_name, 0, 0)
        except Exception:
            try:
                Gtk.drag_set_icon_default(context)
            except Exception as exc:
                log_error("drag_icon", exc)

    def _on_row_drag_data(
        self, _widget, _context, selection_data, _info, _time, item
    ) -> None:
        """Entrega el contenido de la fila al destino del arrastre.

        Firma de GtkWidget «drag-data-get»: (widget, context, selection_data,
        info, time, user_data). Sin el argumento `time` GTK lanzaba TypeError
        al pedir los datos y el arrastre no funcionaba.
        """
        target_name = ""
        try:
            target = selection_data.get_target()
            target_name = target.name() if target is not None else ""
        except Exception:
            pass
        uid = item["uuid"]
        if item["kind"] == "image":
            try:
                raw = self.client.get_image(uid)
                pixbuf = _pixbuf_from_bytes(raw)
                if pixbuf is not None:
                    selection_data.set_pixbuf(pixbuf)
            except Exception as exc:
                log_error("drag_image", exc)
            return
        text = item.get("preview") or ""
        if item.get("truncated"):
            try:
                full = self.client.get_item(uid) or {}
                text = full.get("content") or text
            except Exception as exc:
                log_error("drag_text", exc)
        if target_name == "text/uri-list":
            safe_url = _safe_http_url(text)
            if safe_url:
                payload = (safe_url + "\r\n").encode("utf-8")
                selection_data.set(selection_data.get_target(), 8, payload)
        else:
            if not selection_data.set_text(text, -1):
                selection_data.set(
                    selection_data.get_target(), 8, text.encode("utf-8")
                )

    def _on_row_drag_end(self, _widget, context) -> None:
        self._row_dragging = False
        try:
            if (
                int(context.get_selected_action()) != 0
                and bool(self.config.get("close-on-select", True))
            ):
                # Ocultar en diferido para no esconder la ventana origen
                # mientras GTK termina la transacción Xdnd.
                GLib.idle_add(self._hide_after_drag)
        except Exception:
            pass

    def _hide_after_drag(self) -> bool:
        if not self._row_dragging and self.get_visible():
            self.hide_panel(animate=False)
        return GLib.SOURCE_REMOVE

    def _thumb_pixbuf(self, item: dict) -> GdkPixbuf.Pixbuf | None:
        uid = item.get("uuid") or ""
        if not uid:
            return None
        cached = self._thumb_cache.get(uid)
        if cached is not None:
            return cached
        raw = None
        if item.get("has_thumb") or item.get("kind") == "image":
            try:
                raw = self.client.get_thumb(uid)
            except DaemonUnavailable:
                raw = None
            except Exception as exc:
                log_error("thumb_fetch", exc)
                raw = None
        if raw is None:
            # Respaldo para pruebas/clientes antiguos que entregan ruta local
            thumb = item.get("thumb") or ""
            if thumb and Path(thumb).exists():
                try:
                    cached = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                        thumb, THUMB_PX, THUMB_PX, True
                    )
                except GLib.Error:
                    cached = None
        else:
            cached = _pixbuf_from_bytes(raw, max_px=THUMB_PX)
        if cached is not None:
            if len(self._thumb_cache) > 300:
                self._thumb_cache.clear()
            self._thumb_cache[uid] = cached
        return cached

    def _thumb_widget(self, item: dict) -> Gtk.Widget:
        if bool(self.config.get("show-thumbnails")):
            pixbuf = self._thumb_pixbuf(item)
            if pixbuf is not None:
                image = Gtk.Image.new_from_pixbuf(pixbuf)
                image.get_style_context().add_class("portap-thumb")
                image.set_size_request(THUMB_PX, THUMB_PX)
                return image
        icon = Gtk.Image.new_from_icon_name(
            "image-x-generic-symbolic", Gtk.IconSize.DND
        )
        icon.get_style_context().add_class("portap-kind-icon")
        return icon

    # -- acciones ------------------------------------------------------------
    def _selected_item(self) -> dict | None:
        row = self.listbox.get_selected_row()
        if row is None:
            return None
        return getattr(row, "portap_item", None)

    def _move_selection(self, delta: int) -> None:
        if not self._rows:
            return
        row = self.listbox.get_selected_row()
        index = -1
        if row is not None:
            try:
                index = self._rows.index(row)
            except ValueError:
                index = -1
        target = max(0, min(len(self._rows) - 1, index + delta))
        row = self._rows[target]
        self.listbox.select_row(row)
        self._ensure_row_visible(row)

    def _select_index(self, index: int) -> None:
        if not self._rows:
            return
        row = self._rows[max(0, min(len(self._rows) - 1, index))]
        self.listbox.select_row(row)
        self._ensure_row_visible(row)

    def _ensure_row_visible(self, row: Gtk.ListBoxRow) -> None:
        """Desplaza la lista para que la fila seleccionada quede a la vista."""
        try:
            allocation = row.get_allocation()
            adjustment = self.scroller.get_vadjustment()
            top = adjustment.get_value()
            bottom = top + adjustment.get_page_size()
            if allocation.y < top:
                adjustment.set_value(allocation.y)
            elif allocation.y + allocation.height > bottom:
                adjustment.set_value(
                    allocation.y + allocation.height - adjustment.get_page_size()
                )
        except Exception:
            pass

    def _toggle_in_token(self, app: str) -> None:
        """Añade o quita `in:<app>` en la búsqueda (clic en la app de origen)."""
        token = f"in:{app}"
        tokens = self.search.get_text().split()
        lowered = [t.lower() for t in tokens]
        if token.lower() in lowered:
            tokens = [t for t, low in zip(tokens, lowered) if low != token.lower()]
        else:
            tokens = [t for t, low in zip(tokens, lowered) if not low.startswith("in:")]
            tokens.append(token)
        self.search.set_text(" ".join(tokens))

    def _toggle_filter_token(self, token: str) -> None:
        """Añade o quita un operador is:… de la búsqueda (filtros rápidos)."""
        tokens = self.search.get_text().split()
        lowered = [t.lower() for t in tokens]
        if token in lowered:
            tokens = [t for t, low in zip(tokens, lowered) if low != token]
        else:
            opposites = {"is:text": "is:image", "is:image": "is:text"}
            opposite = opposites.get(token)
            if opposite:
                tokens = [t for t, low in zip(tokens, lowered) if low != opposite]
            tokens.append(token)
        self.search.set_text(" ".join(tokens))

    def _copy_selected(self, auto_paste: bool = True) -> None:
        item = self._selected_item()
        if item is None:
            return
        self.copy_item(item["uuid"], auto_paste=auto_paste)

    def copy_item(self, uid: str, auto_paste: bool = True) -> None:
        """Copia el elemento, verifica el portapapeles y pega si procede."""
        try:
            ok = self.client.copy_item(uid)
        except DaemonUnavailable:
            self._notify(
                i18n.tr("No se pudo copiar al portapapeles"),
                i18n.tr("El demonio de Portap no está en ejecución."),
            )
            return
        if not ok:
            self._notify(
                i18n.tr("No se pudo copiar al portapapeles"),
                i18n.tr("Pulsa Ctrl+V para intentarlo de nuevo."),
            )
            return
        settings = dict(self.config.snapshot())
        settings["exclude-windows"] = self.config.exclude_windows()
        target = self._target_window
        close_on_select = bool(settings.get("close-on-select", True))
        if not auto_paste:
            # Copiar sin pegar (Ctrl+C): solo deja el contenido en el portapapeles
            if close_on_select:
                self.hide_panel(animate=False)
            self._notify(
                i18n.tr("Copiado al portapapeles"), i18n.tr("Pulsa Ctrl+V para pegarlo")
            )
            return
        plan = plan_paste(
            settings,
            target,
            x11.xtest_available(),
            own_window_id=self._own_window_id(),
        )
        if close_on_select:
            self.hide_panel(animate=False)
        if plan.enabled and target is not None:
            self._pending_paste = (uid, target, plan.modifier, VERIFY_ATTEMPTS)
            GLib.timeout_add(VERIFY_DELAY_MS, self._verify_then_paste)
        elif close_on_select:
            self._notify(
                i18n.tr("Copiado al portapapeles"), i18n.tr("Pulsa Ctrl+V para pegarlo")
            )

    def _verify_then_paste(self) -> bool:
        pending = self._pending_paste
        if pending is None:
            return GLib.SOURCE_REMOVE
        uid, target, modifier, attempts = pending
        try:
            matches = self.client.verify_item(uid)
        except DaemonUnavailable:
            matches = False
        if not matches:
            if attempts > 1:
                try:
                    self.client.copy_item(uid)
                except DaemonUnavailable:
                    pass
                self._pending_paste = (uid, target, modifier, attempts - 1)
                return GLib.SOURCE_CONTINUE
            self._pending_paste = None
            self._notify(
                i18n.tr("Copiado al portapapeles"),
                i18n.tr("No se pudo verificar el portapapeles: pulsa Ctrl+V."),
            )
            return GLib.SOURCE_REMOVE
        self._pending_paste = None
        x11.activate_window(target.window_id)
        delay = max(0, min(600, int(self.config.get("paste-delay-ms", PASTE_DELAY_MS))))
        GLib.timeout_add(delay, self._send_paste, uid, modifier)
        return GLib.SOURCE_REMOVE

    def _send_paste(self, uid: str, modifier) -> bool:
        # Última comprobación justo antes de inyectar: si el portapapeles ya no
        # contiene el elemento elegido, no se pega nada (nunca contenido viejo).
        try:
            if not self.client.verify_item(uid):
                self._notify(
                    i18n.tr("Copiado al portapapeles"),
                    i18n.tr("El portapapeles cambió antes de pegar: pulsa Ctrl+V."),
                )
                return GLib.SOURCE_REMOVE
        except DaemonUnavailable:
            return GLib.SOURCE_REMOVE
        if not x11.send_paste(modifier):
            self._notify(
                i18n.tr("Copiado al portapapeles"),
                i18n.tr("No se pudo pegar automáticamente: pulsa Ctrl+V."),
            )
        return GLib.SOURCE_REMOVE

    def _own_window_id(self) -> int:
        try:
            window = self.get_window()
            if window is not None:
                return int(window.get_xid())
        except Exception:
            pass
        return 0

    def _toggle_pin(self, uid: str, was_pinned: bool) -> None:
        try:
            ok = self.client.set_pinned(uid, not was_pinned)
        except DaemonUnavailable:
            self._notify(
                i18n.tr("No se pudo fijar"),
                i18n.tr("El demonio de Portap no está en ejecución."),
            )
            return
        if not ok and not was_pinned:
            self._notify(
                i18n.tr("No se pudo fijar"),
                i18n.tr("Se alcanzó el número máximo de elementos fijados."),
            )
            return
        self.refresh(keep_uuid=uid)

    def _restore_after_modal(self) -> None:
        """Devuelve el foco al panel tras cerrar un diálogo modal."""
        if not self.get_visible():
            return
        try:
            self.present_with_time(GdkX11.x11_get_server_time(self.get_window()))
        except Exception:
            pass

    def _confirm_destructive(self, title: str, message: str, action_label: str) -> bool:
        """Pide confirmación si el ajuste `confirm-delete` está activo.

        La casilla «No volver a preguntar» del diálogo desactiva el ajuste
        (se puede reactivar en Ajustes → Historial).
        """
        if not dialogs.requires_confirmation(self.config.snapshot()):
            return True
        # Mientras el diálogo modal está abierto el panel no debe ocultarse
        # por perder el foco (el diálogo se lleva el foco).
        self._modal_open = True
        try:
            confirmed, dont_ask = dialogs.confirm(
                self,
                title,
                message,
                action_label,
                i18n.tr("No volver a preguntar"),
            )
        finally:
            self._modal_open = False
            self._restore_after_modal()
        if dont_ask:
            self.config.set("confirm-delete", False)
        return confirmed

    def _delete_row(self, uid: str, row: Gtk.ListBoxRow | None = None) -> None:
        item = None
        if row is not None:
            item = getattr(row, "portap_item", None)
        if item is None:
            item = next((i for i in self._items if i["uuid"] == uid), None)
        message = (
            i18n.tr("¿Eliminar este elemento fijado del historial?")
            if item and item.get("pinned")
            else i18n.tr("¿Eliminar este elemento del historial?")
        )
        if not self._confirm_destructive(
            i18n.tr("Eliminar elemento"), message, i18n.tr("Eliminar")
        ):
            return
        try:
            removed = self.client.delete(uid)
        except DaemonUnavailable:
            self._notify(
                i18n.tr("Error al eliminar"),
                i18n.tr("El demonio de Portap no está en ejecución."),
            )
            return
        if not removed:
            return
        self._thumb_cache.pop(uid, None)
        self._remove_row(uid, row)
        self._show_undo(i18n.tr("Elemento eliminado"))

    def _remove_row(self, uid: str, row: Gtk.ListBoxRow | None = None) -> None:
        """Quita solo la fila borrada y recoloca el resto (sin reconstruir todo)."""
        try:
            if row is None or row not in self._rows:
                row = next((r for r in self._rows if getattr(r, "portap_uuid", None) == uid), None)
            if row is None:
                self.refresh()
                return
            index = self._rows.index(row)
            was_pinned = bool(getattr(row, "portap_item", {}).get("pinned"))
            self._rows.remove(row)
            self._items = [i for i in self._items if i["uuid"] != uid]
            self.listbox.remove(row)
            if not self._rows:
                self.refresh()
                return
            still_has_same_group = any(
                bool(i.get("pinned")) == was_pinned for i in self._items
            )
            if not still_has_same_group:
                # Se ha vaciado una sección (Fijados/Reciente): sobran los
                # rótulos, así que se repinta la lista completa.
                self.refresh()
                return
            next_row = self._rows[min(index, len(self._rows) - 1)]
            self.listbox.select_row(next_row)
            try:
                status = self.client.status()
                self._update_private_button(bool(status.get("private_mode")))
                self._set_footer(
                    int(status.get("count", len(self._items))),
                    bool(status.get("private_mode")),
                    str(status.get("active_profile") or ""),
                )
            except DaemonUnavailable:
                self._set_footer(len(self._items))
        except Exception as exc:
            log_error("remove_row", exc)
            self.refresh()

    def _clear_confirmation_message(self, status: dict) -> str:
        """Texto del diálogo de vaciado según cuántos elementos y fijados haya."""
        total = int(status.get("count", 0))
        pinned = int(status.get("pinned_count", 0))
        protect = bool(self.config.get("pinned-survive-clear", True))
        pending = total - pinned if protect else total
        message = i18n.tr("¿Vaciar el historial? Se eliminarán {n} elementos.").format(
            n=pending
        )
        if pinned and protect:
            message += " " + i18n.tr("Los elementos fijados se conservan.")
        elif pinned and not protect:
            message += " " + i18n.tr("Se borrarán también los elementos fijados.")
        return message

    def _on_clear_clicked(self, _button) -> None:
        try:
            status = self.client.status()
        except DaemonUnavailable:
            self._notify(
                i18n.tr("Error al vaciar"),
                i18n.tr("El demonio de Portap no está en ejecución."),
            )
            return
        message = self._clear_confirmation_message(status)
        if not self._confirm_destructive(
            i18n.tr("Vaciar el historial"), message, i18n.tr("Vaciar")
        ):
            return
        try:
            self.client.clear_all(False)
        except DaemonUnavailable:
            self._notify(
                i18n.tr("Error al vaciar"),
                i18n.tr("El demonio de Portap no está en ejecución."),
            )
            return
        self._thumb_cache.clear()
        self.refresh()
        self._show_undo(i18n.tr("Historial vaciado"))

    def _on_private_clicked(self, _button) -> None:
        try:
            status = self.client.status()
            self.client.set_private(not bool(status.get("private_mode")))
        except DaemonUnavailable:
            self._notify(
                i18n.tr("Portap"),
                i18n.tr("El demonio de Portap no está en ejecución."),
            )
            return
        self.refresh()

    def _on_settings_clicked(self, _button) -> None:
        self.hide_panel(animate=False)
        self.open_settings()

    def open_settings(self) -> None:
        launcher = paths.launcher_path("portap-settings")
        argv = [launcher] if launcher else paths.spawn_command("--settings")
        try:
            subprocess.Popen(
                argv,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError:
            pass

    def _update_private_button(self, is_private: bool) -> None:
        self._is_private = bool(is_private)
        ctx = self.private_button.get_style_context()
        if is_private:
            ctx.add_class("portap-active")
            self.private_button.set_tooltip_text(
                i18n.tr("Modo privado activo (clic para reanudar)")
            )
        else:
            ctx.remove_class("portap-active")
            self.private_button.set_tooltip_text(
                i18n.tr("Modo privado (pausa el registro)")
            )

    # -- arrastrar y recordar posición --------------------------------------
    def _on_handle_realize(self, widget) -> None:
        try:
            window = widget.get_window()
            if window is not None:
                cursor = Gdk.Cursor.new_from_name(
                    Gdk.Display.get_default(), "grab"
                )
                if cursor is not None:
                    window.set_cursor(cursor)
        except Exception:
            pass

    def _on_header_press(self, _widget, event) -> bool:
        if event.button != 1 or event.type != Gdk.EventType.BUTTON_PRESS:
            return False
        # El gestor de ventanas se encarga del arrastre; al soltar se guarda la
        # posición. No se usa configure-event: durante el mapeo inicial llegan
        # configuraciones con (0, 0) que no son una posición elegida.
        self._dragging = True
        self._drag_origin = self._window_position()
        self._drag_last = self._drag_origin
        self._drag_stable = 0
        self.begin_move_drag(event.button, int(event.x_root), int(event.y_root), event.time)
        # Durante un arrastre del gestor de ventanas el evento de soltar va al
        # WM, no a la ventana: se vigila la posición hasta que se estabiliza.
        if self._position_source:
            GLib.source_remove(self._position_source)
        self._position_source = GLib.timeout_add(150, self._drag_poll)
        return True

    def _drag_poll(self) -> bool:
        if not self._dragging or not self.get_visible():
            self._position_source = 0
            return GLib.SOURCE_REMOVE
        position = self._window_position()
        if position is None:
            return GLib.SOURCE_CONTINUE
        if position != self._drag_last:
            self._drag_last = position
            self._drag_stable = 0
            return GLib.SOURCE_CONTINUE
        self._drag_stable += 1
        if self._drag_stable >= 3 and position != self._drag_origin:
            self._dragging = False
            self._position_source = 0
            self._store_position(position)
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def _on_button_release(self, _widget, _event) -> bool:
        if self._dragging and self._drag_last is not None:
            self._dragging = False
            if self._position_source:
                GLib.source_remove(self._position_source)
                self._position_source = 0
            self._position_source = GLib.timeout_add(
                POSITION_SAVE_DELAY_MS, self._save_current_position
            )
        return False

    def _window_position(self) -> tuple[int, int] | None:
        try:
            result = self.get_position()
            if isinstance(result, tuple) and len(result) == 2:
                return int(result[0]), int(result[1])
        except Exception:
            pass
        try:
            window = self.get_window()
            ok, x, y = window.get_origin()
            if ok:
                return int(x), int(y)
        except Exception:
            pass
        return None

    def _save_current_position(self) -> bool:
        self._position_source = 0
        if not self.get_visible():
            return GLib.SOURCE_REMOVE
        position = self._window_position()
        if position is not None:
            self._store_position(position)
        return GLib.SOURCE_REMOVE

    def _store_position(self, position: tuple[int, int]) -> None:
        x, y = position
        _display, (ax, ay, aw, ah) = self._select_monitor()
        width = max(360, int(self.config.get("panel-width", 660)))
        height = max(220, int(self.config.get("panel-height", 540)))
        x, y = clamp_position(x, y, ax, ay, aw, ah, width, height)
        self.config.set("panel-x", int(x))
        self.config.set("panel-y", int(y))
        if not bool(self.config.get("remember-position")):
            self.config.set("remember-position", True)

    # -- eventos -------------------------------------------------------------
    def _build_row_menu(self, item: dict, row: Gtk.ListBoxRow) -> Gtk.Menu:
        """Menú contextual (clic derecho) de una fila."""
        menu = Gtk.Menu()
        if item.get("kind") == "text":
            edit_item = Gtk.MenuItem(label=i18n.tr("Editar texto…"))
            edit_item.connect("activate", lambda *_: self._edit_text_dialog(item))
            menu.append(edit_item)
        pin_label = i18n.tr("Desfijar") if item.get("pinned") else i18n.tr("Fijar")
        pin_item = Gtk.MenuItem(label=pin_label)
        pin_item.connect(
            "activate",
            lambda *_: self._toggle_pin(item["uuid"], bool(item.get("pinned"))),
        )
        menu.append(pin_item)

        tags_item = Gtk.MenuItem(label=i18n.tr("Etiquetas…"))
        tags_item.connect("activate", lambda *_: self._edit_tags_dialog(item))
        menu.append(tags_item)

        if item.get("link"):
            open_item = Gtk.MenuItem(label=i18n.tr("Abrir enlace"))
            open_item.connect("activate", lambda *_: self._open_link(item["uuid"]))
            menu.append(open_item)

        copy_item = Gtk.MenuItem(label=i18n.tr("Copiar sin pegar"))
        copy_item.connect(
            "activate", lambda *_: self.copy_item(item["uuid"], auto_paste=False)
        )
        menu.append(copy_item)

        if bool(self.config.get("paste-auto")):
            paste_item = Gtk.MenuItem(label=i18n.tr("Copiar y pegar"))
            paste_item.connect("activate", lambda *_: self.copy_item(item["uuid"]))
            menu.append(paste_item)

        menu.append(Gtk.SeparatorMenuItem())
        delete_item = Gtk.MenuItem(label=i18n.tr("Eliminar"))
        delete_item.connect(
            "activate", lambda *_: self._delete_row(item["uuid"], row)
        )
        menu.append(delete_item)
        menu.show_all()
        return menu

    def _edit_text_dialog(self, item: dict) -> None:
        """Abre un diálogo para editar el texto íntegro de una entrada."""
        uid = item["uuid"]
        try:
            full = self.client.get_item(uid) or {}
        except DaemonUnavailable:
            return
        content = full.get("content")
        if content is None:
            content = item.get("preview") or ""
        dialog = Gtk.Dialog(
            title=i18n.tr("Editar texto"), transient_for=self, modal=True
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
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroller.set_size_request(460, 220)
        view = Gtk.TextView()
        view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        view.get_buffer().set_text(content or "")
        scroller.add(view)
        hint = Gtk.Label(label=i18n.tr("Ctrl+Intro guarda; Esc cancela."))
        hint.set_xalign(0.0)
        hint.get_style_context().add_class("dim-label")
        area.pack_start(scroller, True, True, 0)
        area.pack_start(hint, False, False, 0)

        def on_key(_widget, event):
            mods = event.state & Gtk.accelerator_get_default_mod_mask()
            if event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and (
                mods == Gdk.ModifierType.CONTROL_MASK
            ):
                dialog.response(Gtk.ResponseType.OK)
                return True
            if event.keyval == Gdk.KEY_Escape:
                dialog.response(Gtk.ResponseType.CANCEL)
                return True
            return False

        dialog.connect("key-press-event", on_key)
        self._modal_open = True
        try:
            dialog.show_all()
            view.grab_focus()
            response = dialog.run()
            buf = view.get_buffer()
            text = buf.get_text(
                buf.get_start_iter(), buf.get_end_iter(), False
            )
        finally:
            self._modal_open = False
            dialog.destroy()
            self._restore_after_modal()
        if response != Gtk.ResponseType.OK:
            return
        self._apply_text_edit(uid, text)

    _EDIT_ERRORS = {
        "duplicado": "Ya existe otro elemento con ese mismo texto.",
        "vacio": "El texto no puede estar vacío.",
        "demasiado-grande": "El texto supera el tamaño máximo permitido.",
        "no-texto": "Solo se pueden editar elementos de texto.",
        "no-existe": "El elemento ya no existe.",
    }

    def _apply_text_edit(self, uid: str, text: str) -> bool:
        """Guarda el texto editado en el servicio y refresca la lista."""
        try:
            result = self.client.update_text(uid, text)
        except DaemonUnavailable:
            return False
        if result.get("ok"):
            self.refresh(keep_uuid=uid)
            return True
        reason = str(result.get("reason") or "")
        message_key = self._EDIT_ERRORS.get(reason, "Inténtalo de nuevo.")
        self._notify(
            i18n.tr("No se pudo guardar el texto"),
            i18n.tr(message_key),
        )
        return False

    def _edit_tags_dialog(self, item: dict) -> None:
        dialog = Gtk.Dialog(title=i18n.tr("Etiquetas"), transient_for=self, modal=True)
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
        label = Gtk.Label(label=i18n.tr("Etiquetas separadas por comas:"))
        label.set_xalign(0.0)
        entry = Gtk.Entry()
        entry.set_text(", ".join(item.get("tags") or []))
        entry.set_activates_default(True)
        entry.set_width_chars(36)
        area.pack_start(label, False, False, 0)
        area.pack_start(entry, False, False, 0)

        # Etiquetas ya usadas: un clic las añade o quita del campo
        try:
            existing = self.client.stats().get("tags", [])
        except DaemonUnavailable:
            existing = []
        if existing:
            hint = Gtk.Label(label=i18n.tr("Etiquetas existentes:"))
            hint.set_xalign(0.0)
            area.pack_start(hint, False, False, 0)
            flow = Gtk.FlowBox()
            flow.set_max_children_per_line(5)
            flow.set_selection_mode(Gtk.SelectionMode.NONE)
            for entry_info in existing[:12]:
                tag = entry_info.get("tag", "")
                if not tag:
                    continue
                chip = Gtk.Button(label=f"#{tag}")
                chip.set_relief(Gtk.ReliefStyle.NONE)
                chip.get_style_context().add_class("portap-chip")
                chip.connect(
                    "clicked", lambda _b, name=tag: self._toggle_tag_in_entry(entry, name)
                )
                flow.add(chip)
            area.pack_start(flow, False, False, 0)

        self._modal_open = True
        try:
            dialog.show_all()
            response = dialog.run()
            text = entry.get_text()
        finally:
            self._modal_open = False
            dialog.destroy()
            self._restore_after_modal()
        if response != Gtk.ResponseType.OK:
            return
        try:
            self.client.set_tags(item["uuid"], text)
        except DaemonUnavailable:
            return
        self.refresh(keep_uuid=item["uuid"])

    @staticmethod
    def _toggle_tag_in_entry(entry, tag: str) -> None:
        current = [t.strip() for t in entry.get_text().split(",") if t.strip()]
        lowered = [t.lower() for t in current]
        if tag.lower() in lowered:
            current = [t for t, low in zip(current, lowered) if low != tag.lower()]
        else:
            current.append(tag)
        entry.set_text(", ".join(current))

    def _open_link(self, uid: str) -> None:
        try:
            full = self.client.get_item(uid)
        except DaemonUnavailable:
            return
        if not full:
            return
        url = _safe_http_url(full.get("content") or full.get("preview") or "")
        if not url:
            self._notify(
                i18n.tr("No se pudo abrir el enlace"),
                i18n.tr("Solo se permiten enlaces http y https."),
            )
            return
        self.hide_panel(animate=False)
        try:
            Gtk.show_uri(Gdk.Screen.get_default(), url, Gdk.CURRENT_TIME)
        except Exception:
            self._notify(i18n.tr("No se pudo abrir el enlace"), url)

    def _on_listbox_button_press(self, listbox, event) -> bool:
        """Clic derecho sobre una fila: menú contextual.

        Se escucha en el GtkListBox (no en la fila): la fila no tiene ventana
        propia y el evento no llegaría a su manejador.
        """
        if event.button != 3 or event.type != Gdk.EventType.BUTTON_PRESS:
            return False
        row = listbox.get_row_at_y(int(event.y))
        item = getattr(row, "portap_item", None) if row is not None else None
        if item is None:
            return False
        listbox.select_row(row)
        self._popup_row_menu(row, item, event)
        return True

    def _popup_row_menu(self, row, item: dict, event) -> None:
        """Abre el menú contextual sin que el panel se oculte al perder foco.

        Al abrirse el menú se lleva el foco y el panel recibiría focus-out: sin
        esta protección el panel se ocultaba y el menú quedaba suelto.
        """
        self._menu_open = True
        if self._focus_out_source:
            GLib.source_remove(self._focus_out_source)
            self._focus_out_source = 0
        if self._row_menu is not None:
            try:
                self._row_menu.destroy()
            except Exception:
                pass
        menu = self._build_row_menu(item, row)
        menu.connect("deactivate", self._on_row_menu_closed)
        self._row_menu = menu
        menu.attach_to_widget(row, None)
        menu.popup_at_pointer(event)

    def _on_row_menu_closed(self, menu) -> None:
        if self._row_menu is menu:
            self._row_menu = None
        self._menu_open = False
        # Destruir el menú en diferido: si se destruye dentro de «deactivate»,
        # se pierde la señal «activate» del elemento pulsado.
        GLib.idle_add(self._destroy_menu, menu)
        if not self._modal_open:
            GLib.idle_add(self._check_after_menu)

    @staticmethod
    def _destroy_menu(menu) -> bool:
        try:
            menu.destroy()
        except Exception:
            pass
        return GLib.SOURCE_REMOVE

    def _pointer_inside_panel(self) -> bool:
        try:
            display = self.get_display()
            seat = display.get_default_seat()
            pointer = seat.get_pointer() if seat else None
            if pointer is None:
                return True
            _screen, px, py = pointer.get_position()
            position = self._window_position()
            if position is None:
                return True
            x, y = position
            width = self.get_allocated_width()
            height = self.get_allocated_height()
            return x <= px <= x + width and y <= py <= y + height
        except Exception:
            return True

    def _check_after_menu(self) -> bool:
        """Cierra el panel si el menú se cerró sin abrir diálogo y el usuario
        se fue a otra parte: pérdida de foco o clic fuera del panel."""
        if self._modal_open or self._menu_open or not self.get_visible():
            return GLib.SOURCE_REMOVE
        if not self.is_active():
            self._on_focus_out(self, None)
            return GLib.SOURCE_REMOVE
        # Un clic fuera del menú lo descarta sin cambiar el foco (lo consume el
        # grab del menú): si el puntero quedó fuera del panel, se oculta igual
        # que si se hubiera hecho clic fuera del panel.
        if not self._pointer_inside_panel():
            self.hide_panel(animate=False)
        return GLib.SOURCE_REMOVE

    def _on_row_activated(self, _listbox, row) -> None:
        uid = getattr(row, "portap_uuid", None)
        if uid:
            self.copy_item(uid)

    def _update_chips(self) -> None:
        for child in self.chips_bar.get_children():
            self.chips_bar.remove(child)
        chips = query_chips(self.search.get_text())
        for token, label in chips:
            button = Gtk.Button(label=f"{label}  ✕")
            button.set_relief(Gtk.ReliefStyle.NONE)
            button.set_tooltip_text(i18n.tr("Quitar filtro"))
            button.get_style_context().add_class("portap-chip")
            button.connect(
                "clicked", lambda _b, name=token: self._remove_query_token(name)
            )
            self.chips_bar.pack_start(button, False, False, 0)
        self.chips_bar.set_visible(bool(chips))
        if chips:
            self.chips_bar.show_all()

    def _remove_query_token(self, token: str) -> None:
        tokens = [t for t in self.search.get_text().split() if t != token]
        self.search.set_text(" ".join(tokens))

    def _on_search_changed(self, _entry) -> None:
        self._last_query = self.search.get_text()
        self._update_chips()
        if self._search_source:
            GLib.source_remove(self._search_source)
        self._search_source = GLib.timeout_add(
            SEARCH_DEBOUNCE_MS, self._debounced_refresh
        )

    def _debounced_refresh(self) -> bool:
        self._search_source = 0
        self.refresh()
        return GLib.SOURCE_REMOVE

    def _on_key_press(self, _widget, event) -> bool:
        keyval = event.keyval
        state = event.state & Gtk.accelerator_get_default_mod_mask()
        if keyval == Gdk.KEY_Escape:
            # Primero limpia la búsqueda; si ya está vacía, cierra el panel
            if self.search.get_text().strip():
                self.search.set_text("")
            else:
                self.hide_panel()
            return True
        # Escribir directamente (sin foco en la búsqueda) lleva el texto a buscar
        if (
            state == 0
            and event.string
            and len(event.string) == 1
            and event.string.isprintable()
            and not event.string.isspace()
            and not self.search.has_focus()
        ):
            self.search.set_text(event.string)
            self.search.set_cursor_position(len(event.string))
            self.search.grab_focus()
            return True
        if keyval == Gdk.KEY_Home and state == 0:
            self._select_index(0)
            return True
        if keyval == Gdk.KEY_End and state == 0:
            self._select_index(len(self._rows) - 1)
            return True
        if keyval == Gdk.KEY_Page_Up:
            self._move_selection(-5)
            return True
        if keyval == Gdk.KEY_Page_Down:
            self._move_selection(5)
            return True
        if keyval in (Gdk.KEY_z, Gdk.KEY_Z) and state == Gdk.ModifierType.CONTROL_MASK:
            self.undo_last()
            return True
        if keyval in (Gdk.KEY_c, Gdk.KEY_C) and state == Gdk.ModifierType.CONTROL_MASK:
            self._copy_selected(auto_paste=False)
            return True
        if state == Gdk.ModifierType.MOD1_MASK:
            alt_digits = {
                Gdk.KEY_1: 0, Gdk.KEY_KP_1: 0,
                Gdk.KEY_2: 1, Gdk.KEY_KP_2: 1,
                Gdk.KEY_3: 2, Gdk.KEY_KP_3: 2,
                Gdk.KEY_4: 3, Gdk.KEY_KP_4: 3,
                Gdk.KEY_5: 4, Gdk.KEY_KP_5: 4,
                Gdk.KEY_6: 5, Gdk.KEY_KP_6: 5,
                Gdk.KEY_7: 6, Gdk.KEY_KP_7: 6,
                Gdk.KEY_8: 7, Gdk.KEY_KP_8: 7,
                Gdk.KEY_9: 8, Gdk.KEY_KP_9: 8,
            }
            slot = alt_digits.get(keyval)
            if slot is not None and slot < len(self._rows):
                uid = getattr(self._rows[slot], "portap_uuid", None)
                if uid:
                    self.copy_item(uid)
                return True
        if state == Gdk.ModifierType.CONTROL_MASK:
            quick = {
                Gdk.KEY_1: "is:text",
                Gdk.KEY_KP_1: "is:text",
                Gdk.KEY_2: "is:image",
                Gdk.KEY_KP_2: "is:image",
                Gdk.KEY_3: "is:pinned",
                Gdk.KEY_KP_3: "is:pinned",
                Gdk.KEY_4: "is:link",
                Gdk.KEY_KP_4: "is:link",
                Gdk.KEY_5: "is:today",
                Gdk.KEY_KP_5: "is:today",
                Gdk.KEY_6: "is:week",
                Gdk.KEY_KP_6: "is:week",
            }
            token = quick.get(keyval)
            if token:
                self._toggle_filter_token(token)
                return True
        if keyval in (Gdk.KEY_Down, Gdk.KEY_KP_Down):
            self._move_selection(1)
            return True
        if keyval in (Gdk.KEY_Up, Gdk.KEY_KP_Up):
            self._move_selection(-1)
            return True
        if keyval == Gdk.KEY_F2 and state == 0:
            item = self._selected_item()
            if item and item.get("kind") == "text":
                self._edit_text_dialog(item)
            return True
        if keyval == Gdk.KEY_Delete:
            row = self.listbox.get_selected_row()
            item = getattr(row, "portap_item", None) if row is not None else None
            if item:
                self._delete_row(item["uuid"], row)
            return True
        if keyval in (Gdk.KEY_p, Gdk.KEY_P) and state == Gdk.ModifierType.CONTROL_MASK:
            item = self._selected_item()
            if item:
                self._toggle_pin(item["uuid"], item["pinned"])
            return True
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and state == 0:
            self._copy_selected()
            return True
        return False

    def _on_focus_out(self, _widget, _event) -> bool:
        if self._modal_open or self._menu_open or self._row_dragging:
            if self._focus_out_source:
                GLib.source_remove(self._focus_out_source)
                self._focus_out_source = 0
            return False
        if not bool(self.config.get("close-on-focus-out")):
            return False
        if self._focus_out_source:
            GLib.source_remove(self._focus_out_source)
        self._focus_out_source = GLib.timeout_add(
            FOCUS_OUT_DELAY_MS, self._hide_if_inactive
        )
        return False

    def _hide_if_inactive(self) -> bool:
        self._focus_out_source = 0
        if (
            self._modal_open
            or self._menu_open
            or self._row_dragging
            or self.get_visible() is False
        ):
            return GLib.SOURCE_REMOVE
        if not self.is_active():
            self.hide_panel(animate=False)
        return GLib.SOURCE_REMOVE

    # -- geometría y animación ----------------------------------------------
    def _select_monitor(self):
        display = Gdk.Display.get_default()
        if display is None:
            return None, (0, 0, 1920, 1080)
        selection = str(self.config.get("panel-monitor") or "auto")
        monitor = None
        if selection.isdigit():
            index = int(selection)
            if 0 <= index < display.get_n_monitors():
                monitor = display.get_monitor(index)
        elif selection == "primary":
            monitor = display.get_primary_monitor()
        if monitor is None:
            seat = display.get_default_seat()
            pointer = seat.get_pointer() if seat else None
            if pointer is not None:
                try:
                    _screen, px, py = pointer.get_position()
                    monitor = display.get_monitor_at_point(px, py)
                except Exception:
                    monitor = None
        if monitor is None:
            monitor = display.get_primary_monitor() or display.get_monitor(0)
        if monitor is None:
            return display, (0, 0, 1920, 1080)
        area = monitor.get_workarea()
        return display, (area.x, area.y, area.width, area.height)

    def _compute_position(self, width: int, height: int) -> tuple[int, int]:
        display, (ax, ay, aw, ah) = self._select_monitor()
        if display is None:
            return 0, 0
        if bool(self.config.get("remember-position")):
            saved_x = int(self.config.get("panel-x") or 0)
            saved_y = int(self.config.get("panel-y") or 0)
            return clamp_position(saved_x, saved_y, ax, ay, aw, ah, width, height)
        seat = display.get_default_seat()
        pointer = seat.get_pointer() if seat else None
        px = py = 0
        if pointer is not None:
            try:
                _screen, px, py = pointer.get_position()
            except Exception:
                pass
        mode = str(self.config.get("panel-position") or "center")
        if mode == "cursor":
            x = min(max(px - width // 2, ax), ax + max(0, aw - width))
            y = min(max(py + 12, ay), ay + max(0, ah - height))
            return x, y
        if mode == "top-left":
            return ax + 16, ay + 16
        if mode == "top-right":
            return ax + aw - width - 16, ay + 16
        if mode == "bottom-center":
            return (
                ax + max(0, (aw - width) // 2),
                ay + max(12, ah - height - 48),
            )
        return (
            ax + max(0, (aw - width) // 2),
            ay + max(12, int(ah * 0.14)),
        )

    def _animation_params(self) -> tuple[str, int]:
        kind = str(self.config.get("animation-type") or "fade")
        duration = int(self.config.get("animation-duration") or 0)
        if duration <= 0:
            return "none", 0
        return kind, max(15, min(400, duration))

    def _animate(self, start: float, target: float, steps: int, on_done=None) -> None:
        if self._anim_source:
            GLib.source_remove(self._anim_source)
            self._anim_source = 0
        step_ms = 15
        step = [0]

        def _tick() -> bool:
            step[0] += 1
            ratio = min(1.0, step[0] / max(1, steps))
            value = start + (target - start) * ratio
            self._fade = value
            try:
                self.set_opacity(max(0.0, min(1.0, value)))
            except Exception:
                pass
            if step[0] >= steps:
                self._anim_source = 0
                if on_done:
                    on_done()
                return GLib.SOURCE_REMOVE
            return GLib.SOURCE_CONTINUE

        self._anim_source = GLib.timeout_add(step_ms, _tick)

    def show_panel(self) -> None:
        currently_hidden = not self.get_visible()
        if currently_hidden:
            self._target_window = x11.active_window()
        if bool(self.config.get("remember-search")):
            self.search.set_text(self._last_query)
        else:
            self._last_query = ""
            self.search.set_text("")
        self.apply_theme()
        self.refresh()
        width = max(360, int(self.config.get("panel-width", 660)))
        height = max(220, int(self.config.get("panel-height", 540)))
        self.set_size_request(width, height)
        self.resize(width, height)
        self.show_all()
        self._apply_visibility_prefs(self.config.snapshot())
        # show_all() muestra la barra de deshacer aunque estuviera oculta: se
        # restaura su estado real.
        self.undo_bar.set_visible(self._undo_active)
        self._update_chips()
        if self._items:
            self.empty_box.hide()
        x, y = self._compute_position(width, height)
        self.move(x, y)
        kind, duration = self._animation_params()
        if kind in ("fade", "scale"):
            steps = max(1, duration // 15)
            self._fade = 0.25
            self.set_opacity(0.25)
            self._animate(0.25, 1.0, steps)
        else:
            self._fade = 1.0
            self.set_opacity(1.0)
        self.present_with_time(GdkX11.x11_get_server_time(self.get_window()))
        self._focus_initial()

    def _focus_initial(self) -> None:
        mode = str(self.config.get("focus-on-open") or "search")
        if mode == "search":
            self.search.grab_focus()
        elif mode == "first-row":
            if self._rows:
                self.listbox.select_row(self._rows[0])
                self._rows[0].grab_focus()
        else:
            self.listbox.grab_focus()

    def hide_panel(self, animate: bool | None = None) -> None:
        if animate is None:
            kind, duration = self._animation_params()
            animate = kind in ("fade", "scale") and duration > 0
        if not self.get_visible():
            return
        if animate:
            kind, duration = self._animation_params()
            steps = max(1, duration // 15)
            if self._fade > 0.3:
                self._animate(self._fade, 0.0, steps, on_done=self._finish_hide)
                return
        self._finish_hide()

    def _finish_hide(self) -> None:
        self._hide_undo()
        self.hide()
        self._fade = 1.0
        try:
            self.set_opacity(1.0)
        except Exception:
            pass

    def toggle(self) -> None:
        if self.get_visible() and self.is_active():
            self.hide_panel()
        else:
            self.show_panel()

    def _on_destroy(self, _widget) -> None:
        """Desconecta avisos y temporizadores para no tocar widgets destruidos."""
        if self._config_handler is not None:
            try:
                self.config.disconnect(self._config_handler)
            except Exception:
                pass
            self._config_handler = None
        for attr in (
            "_search_source",
            "_focus_out_source",
            "_anim_source",
            "_position_source",
            "_refresh_source",
            "_undo_source",
        ):
            source = getattr(self, attr, 0)
            if source:
                try:
                    GLib.source_remove(source)
                except Exception:
                    pass
                setattr(self, attr, 0)
        if self._row_menu is not None:
            try:
                self._row_menu.destroy()
            except Exception:
                pass
            self._row_menu = None
        self._menu_open = False

    # -- notificación --------------------------------------------------------
    def _notify(self, summary: str, body: str) -> None:
        try:
            bus = self.client.bus
            bus.call(
                "org.freedesktop.Notifications",
                "/org/freedesktop/Notifications",
                "org.freedesktop.Notifications",
                "Notify",
                GLib.Variant(
                    "(susssasa{sv}i)",
                    (
                        "portap",
                        0,
                        "portap",
                        summary,
                        body,
                        [],
                        {},
                        1500,
                    ),
                ),
                None,
                Gio.DBusCallFlags.NONE,
                500,
                None,
                None,
            )
        except Exception:
            pass
