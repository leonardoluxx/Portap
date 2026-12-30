#!/usr/bin/env python3
"""Demonio de Portap.

Responsabilidades:
  * escuchar el portapapeles X11 (Gtk.Clipboard 'owner-change'),
  * guardar cada copia en SQLite (deduplicación, poda, límite de tamaño),
  * exponer el historial por D-Bus en ``org.portap.Daemon``,
  * aplicar en caliente los ajustes de GSettings (atajo, autostart, modo privado),
  * escribir en el portapapeles con verificación activa antes de que el panel
    inyecte Ctrl+V,
  * detectar (solo informar) otros gestores de portapapeles en ejecución.

Uso:
    portapd [--data-dir RUTA] [--verbose]
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import signal
import sys
import time
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")

from gi.repository import Gio, GLib, Gtk  # noqa: E402

from . import __version__, autostart, conflicts, crypto, keybindings, migration, paths, profiles, x11
from .client import BUS_NAME, INTERFACE, OBJECT_PATH
from .config import Config
from .monitor import ClipboardMonitor, image_hash, text_hash
from .storage import Storage, StorageDecryptionError

SCREENSAVER_NAMES = (
    ("org.cinnamon.ScreenSaver", "/org/cinnamon/ScreenSaver"),
    ("org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver"),
)

INTROSPECTION = """
<node>
  <interface name="org.portap.Daemon">
    <method name="List">
      <arg type="s" name="query" direction="in"/>
      <arg type="u" name="limit" direction="in"/>
      <arg type="b" name="only_pinned" direction="in"/>
      <arg type="s" name="json" direction="out"/>
    </method>
    <method name="CopyItem">
      <arg type="s" name="uuid" direction="in"/>
      <arg type="b" name="ok" direction="out"/>
    </method>
    <method name="VerifyItem">
      <arg type="s" name="uuid" direction="in"/>
      <arg type="b" name="matches" direction="out"/>
    </method>
    <method name="SetPinned">
      <arg type="s" name="uuid" direction="in"/>
      <arg type="b" name="pinned" direction="in"/>
      <arg type="b" name="ok" direction="out"/>
    </method>
    <method name="Delete">
      <arg type="s" name="uuid" direction="in"/>
      <arg type="b" name="ok" direction="out"/>
    </method>
    <method name="SetTags">
      <arg type="s" name="uuid" direction="in"/>
      <arg type="s" name="tags" direction="in"/>
      <arg type="b" name="ok" direction="out"/>
    </method>
    <method name="GetItem">
      <arg type="s" name="uuid" direction="in"/>
      <arg type="s" name="json" direction="out"/>
    </method>
    <method name="GetThumb">
      <arg type="s" name="uuid" direction="in"/>
      <arg type="s" name="png_b64" direction="out"/>
    </method>
    <method name="GetImage">
      <arg type="s" name="uuid" direction="in"/>
      <arg type="s" name="png_b64" direction="out"/>
    </method>
    <method name="RotateKey">
      <arg type="s" name="json" direction="out"/>
    </method>
    <method name="UpdateText">
      <arg type="s" name="uuid" direction="in"/>
      <arg type="s" name="text" direction="in"/>
      <arg type="s" name="result" direction="out"/>
    </method>
    <method name="ClearAll">
      <arg type="b" name="include_pinned" direction="in"/>
      <arg type="b" name="ok" direction="out"/>
    </method>
    <method name="SetPrivate">
      <arg type="b" name="enabled" direction="in"/>
      <arg type="b" name="ok" direction="out"/>
    </method>
    <method name="TogglePrivate">
      <arg type="b" name="enabled" direction="out"/>
    </method>
    <method name="Export">
      <arg type="s" name="scope" direction="in"/>
      <arg type="s" name="json" direction="out"/>
    </method>
    <method name="Import">
      <arg type="s" name="json" direction="in"/>
      <arg type="b" name="replace" direction="in"/>
      <arg type="s" name="result" direction="out"/>
    </method>
    <method name="UndoDelete">
      <arg type="b" name="ok" direction="out"/>
    </method>
    <method name="Stats">
      <arg type="s" name="json" direction="out"/>
    </method>
    <method name="Optimize">
      <arg type="s" name="json" direction="out"/>
    </method>
    <method name="GetStatus">
      <arg type="s" name="json" direction="out"/>
    </method>
    <method name="Ping">
      <arg type="s" name="pong" direction="out"/>
    </method>
    <signal name="Changed"/>
  </interface>
</node>
"""


class Daemon:
    def __init__(self, root: Path, verbose: bool = False) -> None:
        self.verbose = verbose
        self.root = Path(root)
        self.config = Config()
        self.storage = Storage(self.root)
        self.private_mode = False
        self._lock_private = False
        self._connection: Gio.DBusConnection | None = None
        self._loop = GLib.MainLoop()
        self._name_id = 0
        self._lock_subscriptions: list[int] = []
        self._screen_locked = False
        self._last_capture = time.time()
        # Pila de borrados para deshacer (cada entrada: lista de instantáneas)
        self._undo_stack: list[list[dict]] = []
        self._private_since: float | None = None
        self._profile_private_applied = False
        self._sync_monitor = None
        self._sync_last_hash: str | None = None
        self._sync_source = 0
        self._sync_path: Path | None = None
        orphans = self.storage.cleanup_orphans()
        if orphans:
            self.log(f"limpieza al arrancar: {orphans} imágenes huérfanas eliminadas")
        self.conflicts = conflicts.detect()
        self.monitor = ClipboardMonitor(
            self.config,
            self._on_capture,
            is_private=lambda: self.private_mode,
            active_window_getter=x11.active_window,
            log=self.log,
        )
        self._apply_config_side_effects()
        self.config.on_change(self._on_config_changed)
        GLib.timeout_add_seconds(30, self._auto_clear_tick)
        GLib.timeout_add_seconds(300, self._conflicts_tick)

    # -- registro -------------------------------------------------------------
    def log(self, message: str) -> None:
        if not (self.verbose or bool(self.config.get("diagnostics-log"))):
            return
        line = f"[portapd] {message}"
        print(line, flush=True)
        if bool(self.config.get("diagnostics-log")):
            path = paths.diagnostics_log()
            crypto.append_private_log(
                path, f"{time.strftime('%Y-%m-%d %H:%M:%S')} {line}\n"
            )

    # -- conflictos -----------------------------------------------------------
    def _log_conflicts(self) -> None:
        info = self.conflicts
        if info.get("processes"):
            names = ", ".join(
                f"{item['name']} (pid {', '.join(str(p) for p in item['pids'])})"
                for item in info["processes"]
            )
            self.log(f"aviso: otros gestores de portapapeles activos: {names}")
        if info.get("autostart"):
            names = ", ".join(item["name"] for item in info["autostart"])
            self.log(f"aviso: gestores de portapapeles en autostart: {names}")
        if not info.get("any"):
            self.log("sin conflictos: ningún otro gestor de portapapeles detectado")

    def _conflicts_tick(self) -> bool:
        previous = [item["id"] for item in self.conflicts.get("processes", [])]
        orphans = self.storage.cleanup_orphans()
        if orphans:
            self.log(f"limpieza al arrancar: {orphans} imágenes huérfanas eliminadas")
        self.conflicts = conflicts.detect()
        current = [item["id"] for item in self.conflicts.get("processes", [])]
        if current != previous:
            self._log_conflicts()
        return True

    # -- configuración --------------------------------------------------------
    def _on_config_changed(self, key: str) -> None:
        self.log(f"ajuste cambiado: {key}")
        if key in (
            "enabled",
            "exclude-patterns",
            "exclude-secret-hint",
            "exclude-windows",
            "privacy-profiles",
            "active-profile",
        ):
            self.monitor.reload_config()
        if key == "active-profile":
            self._apply_active_profile()
        if key == "privacy-profiles":
            self._reapply_active_profile()
            self._emit_changed()
        if key == "autostart":
            autostart.set_enabled(bool(self.config.get("autostart")))
        if key in ("shortcut", "shortcut-private"):
            keybindings.reconcile(self.config)
        if key == "pinned-sync-dir":
            self._sync_configure()
        if key in (
            "max-items",
            "max-age-days",
            "max-db-mb",
            "pinned-survive-clear",
            "duplicate-mode",
        ):
            self._prune_now()
        if key in (
            "max-items",
            "sort-order",
            "pinned-survive-clear",
            "max-db-mb",
            "duplicate-mode",
        ):
            self._emit_changed()

    def _apply_active_profile(self) -> None:
        """Aplica el modo privado del perfil activo (si hay uno).

        Un perfil que pide modo privado lo activa; uno que no lo pide nunca
        desactiva el modo privado que el usuario encendió a mano. Al quitar el
        perfil se apaga solo si lo había encendido el propio perfil.
        """
        profile = profiles.active_profile(self.config)
        if profile is None:
            if self._profile_private_applied:
                self._profile_private_applied = False
                self._set_private(False, "fin del perfil")
            self.log("perfil de privacidad: ninguno")
            return
        wants = bool(profile.get("private-mode"))
        if wants and not self.private_mode:
            self._profile_private_applied = True
            self._set_private(True, f"perfil «{profile['name']}»")
        elif not wants:
            self._profile_private_applied = False
        self.log(
            f"perfil de privacidad activo: «{profile['name']}» "
            f"({len(profile['exclude-windows'])} ventanas, "
            f"{len(profile['exclude-patterns'])} patrones)"
        )

    def _reapply_active_profile(self) -> None:
        """Tras editar los perfiles, aplica el modo privado del perfil activo
        solo si cambió: activa si el perfil lo pide y no está, y lo apaga si lo
        había activado el perfil y ya no lo pide. No pisa el modo privado
        manual cuando el perfil no lo activa."""
        profile = profiles.active_profile(self.config)
        if profile is None:
            return
        wants = bool(profile.get("private-mode"))
        if wants and not self.private_mode:
            self._profile_private_applied = True
            self._set_private(True, f"perfil «{profile['name']}»")
        elif not wants and self._profile_private_applied:
            self._profile_private_applied = False
            self._set_private(False, f"perfil «{profile['name']}»")

    def _apply_config_side_effects(self) -> None:
        autostart.set_enabled(bool(self.config.get("autostart")))
        keybindings.reconcile(self.config)
        self._prune_now()
        if str(self.config.get("active-profile") or ""):
            self._apply_active_profile()

    def _prune_now(self) -> int:
        protect = bool(self.config.get("pinned-survive-clear"))
        removed = self.storage.prune(
            int(self.config.get("max-items")),
            int(self.config.get("max-age-days")),
            protect_pinned=protect,
        )
        removed += self.storage.prune_by_size(
            int(self.config.get("max-db-mb")) * 1024 * 1024, protect_pinned=protect
        )
        if removed:
            self.log(f"poda: {removed} entradas eliminadas")
        return removed

    # -- captura --------------------------------------------------------------
    @staticmethod
    def _source_app() -> str:
        """Aplicación de origen (WM_CLASS) de la copia, en minúsculas y corta."""
        try:
            target = x11.active_window()
        except Exception:
            return ""
        parts = (target.wm_class or "").split()
        if not parts:
            return ""
        return parts[-1].lower()[:48]

    def _on_capture(self, capture) -> None:
        mode = str(self.config.get("duplicate-mode"))
        source = self._source_app()
        if capture.kind == "text":
            item, reason = self.storage.add_text(
                capture.data["text"],
                capture.data.get("mime", "text/plain"),
                mode,
                source=source,
            )
        else:
            item, reason = self.storage.add_image(
                capture.data["png"],
                capture.data["width"],
                capture.data["height"],
                capture.data.get("thumb"),
                duplicate_mode=mode,
                source=source,
            )
        self._last_capture = time.time()
        if item is None:
            return
        if reason == "duplicado-descartado":
            self.log("descartado: duplicado (duplicate-mode=discard)")
            return
        self._prune_now()
        self.log(f"guardado {item['kind']} {item['uuid'][:8]} ({item['bytes']} bytes)")
        self._emit_changed()

    def _emit_changed(self) -> None:
        if self._connection is None:
            return
        self._connection.emit_signal(None, OBJECT_PATH, INTERFACE, "Changed", None)

    # -- bloqueo de pantalla y auto-borrado ----------------------------------
    def _watch_screensaver(self) -> None:
        if self._connection is None:
            return
        for name, path in SCREENSAVER_NAMES:
            try:
                sub = self._connection.signal_subscribe(
                    name,
                    None,
                    "ActiveChanged",
                    path,
                    None,
                    Gio.DBusSignalFlags.NONE,
                    self._on_lock_signal,
                )
                self._lock_subscriptions.append(sub)
            except Exception:
                pass
        self._screen_locked = self._query_lock_state()

    def _query_lock_state(self) -> bool:
        if self._connection is None:
            return False
        for name, path in SCREENSAVER_NAMES:
            try:
                reply = self._connection.call_sync(
                    name,
                    path,
                    name,
                    "GetActive",
                    None,
                    GLib.VariantType("(b)"),
                    Gio.DBusCallFlags.NONE,
                    800,
                    None,
                )
                return bool(reply.unpack()[0])
            except GLib.Error:
                continue
        return False

    def _on_lock_signal(self, connection, sender, path, iface, signal_name, params) -> None:
        try:
            locked = bool(params.unpack()[0])
        except Exception:
            return
        self._screen_locked = locked
        if locked and bool(self.config.get("private-on-lock")):
            self._set_private(True, "pantalla bloqueada")
            self._lock_private = True
        elif not locked:
            if bool(self.config.get("private-off-on-unlock")) and self._lock_private:
                self._set_private(False, "pantalla desbloqueada")
            self._lock_private = False

    def _auto_clear_tick(self) -> bool:
        self._private_auto_off_check()
        minutes = int(self.config.get("auto-clear-minutes") or 0)
        if minutes > 0 and not self.private_mode:
            idle = time.time() - self._last_capture
            if idle > minutes * 60:
                removed = self.storage.clear(
                    include_pinned=False,
                    protect_pinned=bool(self.config.get("pinned-survive-clear")),
                )
                if removed:
                    self.log(f"auto-borrado por inactividad: {removed} entradas")
                    self._emit_changed()
        return True

    def _private_auto_off_check(self) -> None:
        minutes = int(self.config.get("private-auto-off-minutes") or 0)
        if (
            self.private_mode
            and minutes > 0
            and self._private_since is not None
            and time.time() - self._private_since >= minutes * 60
        ):
            self._set_private(False, "tiempo agotado")

    # -- sincronización de fijados por carpeta -------------------------------
    def _sync_configure(self) -> None:
        raw = str(self.config.get("pinned-sync-dir") or "").strip()
        if self._sync_monitor is not None:
            try:
                self._sync_monitor.cancel()
            except Exception:
                pass
            self._sync_monitor = None
        self._sync_path = None
        self._sync_last_hash = None
        if not raw:
            self.log("sincronización de fijados: desactivada")
            return
        directory = Path(os.path.expanduser(raw))
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self.log(f"sincronización: no se pudo crear {directory}: {exc!r}")
            return
        self._sync_path = directory / "portap-pinned.json"
        # Importar lo que haya de otras máquinas y escribir la unión
        self._sync_read(initial=True)
        self._sync_write()
        try:
            monitor = Gio.File.new_for_path(str(self._sync_path)).monitor_file(
                Gio.FileMonitorFlags.NONE, None
            )
            monitor.connect("changed", self._on_sync_file_changed)
            self._sync_monitor = monitor
        except Exception as exc:
            self.log(f"sincronización: sin monitor: {exc!r}")
            self._sync_monitor = None
        self.log(f"sincronización de fijados en {self._sync_path}")

    def _sync_write(self) -> None:
        if self._sync_path is None:
            return
        try:
            payload = self.storage.export_data("pinned")
            # El fichero sincronizado no necesita identificadores internos
            data = json.dumps(payload, indent=2, ensure_ascii=False)
            digest = hashlib.sha256(data.encode("utf-8")).hexdigest()
            crypto.atomic_write_text(self._sync_path, data, mode=0o600)
            self._sync_last_hash = digest
        except Exception as exc:
            self.log(f"sincronización: error escribiendo: {exc!r}")

    def _sync_read(self, initial: bool = False) -> None:
        if self._sync_path is None or not self._sync_path.exists():
            return
        if self._sync_path.is_symlink():
            self.log(f"sincronización: rechazando enlace simbólico {self._sync_path}")
            return
        try:
            data = self._sync_path.read_text(encoding="utf-8")
            digest = hashlib.sha256(data.encode("utf-8")).hexdigest()
            if not initial and digest == self._sync_last_hash:
                return  # es nuestro propio volcado
            payload = json.loads(data)
        except (OSError, ValueError) as exc:
            self.log(f"sincronización: fichero ilegible: {exc!r}")
            return
        try:
            result = self.storage.import_data(payload, replace=False)
        except Exception as exc:
            self.log(f"sincronización: importación fallida: {exc!r}")
            return
        changed = int(result.get("added", 0)) + int(result.get("updated", 0))
        self._sync_last_hash = digest
        if changed:
            self.log(f"sincronización: {changed} fijados importados")
            self._emit_changed()

    def _on_sync_file_changed(self, monitor, file_obj, other, event_type) -> None:
        if event_type in (
            Gio.FileMonitorEvent.CHANGES_DONE_HINT,
            Gio.FileMonitorEvent.CREATED,
            Gio.FileMonitorEvent.MOVED_IN,
            Gio.FileMonitorEvent.RENAMED,
        ):
            if self._sync_source:
                GLib.source_remove(self._sync_source)
            self._sync_source = GLib.timeout_add(350, self._sync_read_debounced)

    def _sync_read_debounced(self) -> bool:
        self._sync_source = 0
        self._sync_read()
        return GLib.SOURCE_REMOVE

    # -- D-Bus ----------------------------------------------------------------
    def _on_bus_acquired(self, connection, name) -> None:
        self._connection = connection
        node = Gio.DBusNodeInfo.new_for_xml(INTROSPECTION)
        connection.register_object(
            OBJECT_PATH, node.interfaces[0], self._on_method_call, None, None
        )
        self._watch_screensaver()
        self._sync_configure()
        self.log(f"bus listo: {BUS_NAME} en {OBJECT_PATH}")

    def _on_name_lost(self, connection, name) -> None:
        if connection is None:
            print("portapd: no se pudo conectar al bus de sesión", file=sys.stderr)
            self._loop.quit()
            return
        print("portapd: ya hay una instancia en ejecución; saliendo.", file=sys.stderr)
        self._loop.quit()

    def _on_method_call(
        self, connection, sender, object_path, interface_name, method_name, params, invocation
    ) -> None:
        args = params.unpack()
        try:
            handler = getattr(self, f"_m_{method_name}")
        except AttributeError:
            invocation.return_dbus_error(
                "org.portap.Error.UnknownMethod",
                f"método no soportado: {method_name}",
            )
            return
        try:
            out = handler(*args)
        except Exception as exc:
            self.log(f"error en {method_name}: {exc!r}")
            invocation.return_dbus_error("org.portap.Error.Failed", str(exc))
            return
        if not isinstance(out, tuple):
            out = (out,)
        variant = GLib.Variant(self._ret_signature(method_name), out)
        invocation.return_value(variant)

    @staticmethod
    def _ret_signature(method_name: str) -> str:
        return {
            "List": "(s)",
            "GetItem": "(s)",
            "GetThumb": "(s)",
            "GetImage": "(s)",
            "RotateKey": "(s)",
            "UpdateText": "(s)",
            "GetStatus": "(s)",
            "Ping": "(s)",
            "Export": "(s)",
            "Import": "(s)",
            "Stats": "(s)",
            "Optimize": "(s)",
        }.get(method_name, "(b)")

    # -- implementación de métodos -------------------------------------------
    def _m_List(self, query: str, limit: int, only_pinned: bool) -> str:
        if limit <= 0 or limit > 5000:
            limit = 200
        sort = str(self.config.get("sort-order"))
        items = self.storage.list_items(query, limit, only_pinned, sort=sort)
        return json.dumps([self.storage.to_public(i) for i in items])

    def _m_CopyItem(self, uid: str) -> bool:
        """Copia la entrada al portapapeles y confirma que quedó puesta.

        El monitor verifica activamente el contenido servido (con reintento
        acotado). Si no se puede garantizar, devuelve False y el panel no pega.
        """
        if not crypto.is_valid_uuid(uid):
            return False
        item = self.storage.get(uid)
        if item is None:
            return False
        if item["kind"] == "text":
            ok = self.monitor.set_text(item["content"] or "")
        else:
            try:
                png_bytes = self.storage.read_image_bytes(uid)
            except crypto.DecryptionError as exc:
                self.log(f"CopyItem: error descifrando imagen {uid[:8]}: {exc}")
                return False
            if not png_bytes:
                return False
            ok = self.monitor.set_image_bytes(png_bytes)
        if not ok:
            self.log(f"CopyItem: verificación fallida para {uid[:8]}")
            return False
        self.storage.touch(uid)
        self._emit_changed()
        return True

    def _m_VerifyItem(self, uid: str) -> bool:
        if not crypto.is_valid_uuid(uid):
            return False
        item = self.storage.get(uid)
        if item is None:
            return False
        # La BD guarda HMAC-SHA256 con clave; para comparar contra el
        # portapapeles en memoria calculamos el SHA-256 sobre el contenido.
        if item["kind"] == "text":
            expected = text_hash(item.get("content") or "")
        else:
            try:
                png_bytes = self.storage.read_image_bytes(uid)
            except crypto.DecryptionError:
                return False
            if not png_bytes:
                return False
            expected = image_hash(png_bytes)
        return self.monitor.clipboard_matches(item["kind"], expected)

    def _m_SetTags(self, uid: str, tags: str) -> bool:
        if not crypto.is_valid_uuid(uid):
            return False
        ok = self.storage.set_tags(uid, tags)
        if ok:
            self._sync_write()
            self._emit_changed()
        return ok

    def _m_GetItem(self, uid: str) -> str:
        if not crypto.is_valid_uuid(uid):
            return "null"
        item = self.storage.get(uid)
        if item is None:
            return "null"
        public = self.storage.to_public(item)
        if item["kind"] == "text":
            public["content"] = item.get("content") or ""
        else:
            public["has_image"] = self.storage.image_path(uid) is not None
        return json.dumps(public)

    def _m_GetThumb(self, uid: str) -> str:
        if not crypto.is_valid_uuid(uid):
            return ""
        try:
            raw = self.storage.read_thumb_bytes(uid)
        except crypto.DecryptionError as exc:
            self.log(f"GetThumb: error descifrando {uid[:8]}: {exc}")
            return ""
        return base64.b64encode(raw).decode("ascii") if raw else ""

    def _m_GetImage(self, uid: str) -> str:
        if not crypto.is_valid_uuid(uid):
            return ""
        try:
            raw = self.storage.read_image_bytes(uid)
        except crypto.DecryptionError as exc:
            self.log(f"GetImage: error descifrando {uid[:8]}: {exc}")
            return ""
        return base64.b64encode(raw).decode("ascii") if raw else ""

    def _m_RotateKey(self) -> str:
        result = self.storage.rotate_key()
        self.log(
            f"clave de cifrado rotada ({result['items']} elementos, "
            f"{result['images']} imágenes)"
        )
        self._emit_changed()
        return json.dumps(result)

    def _m_UpdateText(self, uid: str, text: str) -> str:
        """Edita el contenido de una entrada de texto (resultado en JSON)."""
        if not crypto.is_valid_uuid(uid):
            return json.dumps({"ok": False, "reason": "no-existe"})
        clean = (text or "").replace("\x00", "")
        limit = int(self.config.get("max-text-bytes"))
        if len(clean.encode("utf-8", "replace")) > limit:
            return json.dumps({"ok": False, "reason": "demasiado-grande"})
        ok, reason = self.storage.update_text(uid, clean)
        if ok:
            self._sync_write()
            self.log(f"texto editado {uid[:8]} ({len(clean.encode('utf-8', 'replace'))} bytes)")
            self._emit_changed()
        return json.dumps({"ok": ok, "reason": reason})

    def _m_SetPinned(self, uid: str, pinned: bool) -> bool:
        if not crypto.is_valid_uuid(uid):
            return False
        ok = self.storage.set_pinned(uid, pinned, int(self.config.get("pinned-max")))
        if ok:
            self._sync_write()
            self._emit_changed()
        return ok

    def _snapshot(self, item: dict) -> dict:
        """Copia en memoria de una entrada (con imagen) para poder deshacer."""
        snapshot = {"row": dict(item), "png": None, "thumb": None}
        if item["kind"] == "image":
            uid = item["uuid"]
            try:
                snapshot["png"] = self.storage.read_image_bytes(uid)
                snapshot["thumb"] = self.storage._read_raw_thumb_bytes(uid)
            except crypto.DecryptionError:
                pass
        return snapshot

    def _push_undo(self, snapshots: list[dict]) -> None:
        if not snapshots:
            return
        # Límite prudente para no guardar en memoria un historial enorme
        if len(snapshots) > 128:
            return
        self._undo_stack.append(snapshots)
        self._undo_stack = self._undo_stack[-10:]

    def _m_Delete(self, uid: str) -> bool:
        if not crypto.is_valid_uuid(uid):
            return False
        item = self.storage.get(uid)
        if item is None:
            return False
        snapshot = self._snapshot(item)
        ok = self.storage.delete(uid)
        if ok:
            self._push_undo([snapshot])
            self._sync_write()
            self._emit_changed()
        return ok

    def _m_ClearAll(self, include_pinned: bool) -> bool:
        targets = self.storage.list_items(
            "", 500, only_pinned=False
        )
        protect = bool(self.config.get("pinned-survive-clear"))
        snapshots = [
            self._snapshot(item)
            for item in targets
            if include_pinned or not item["pinned"] or not protect
        ]
        removed = self.storage.clear(
            include_pinned=include_pinned,
            protect_pinned=protect,
        )
        self._push_undo(snapshots)
        self._sync_write()
        self.log(f"historial limpiado: {removed} entradas")
        self._emit_changed()
        return True

    def _m_UndoDelete(self) -> bool:
        if not self._undo_stack:
            return False
        snapshots = self._undo_stack.pop()
        restored = 0
        for snapshot in snapshots:
            try:
                if self.storage.restore(
                    snapshot["row"], snapshot.get("png"), snapshot.get("thumb")
                ):
                    restored += 1
            except Exception as exc:
                self.log(f"deshacer falló para una entrada: {exc!r}")
        if restored:
            self._sync_write()
            self.log(f"deshecho: {restored} entradas restauradas")
            self._emit_changed()
        return restored > 0

    def _m_Stats(self) -> str:
        return json.dumps(self.storage.stats())

    def _m_Optimize(self) -> str:
        removed = self.storage.cleanup_orphans()
        self.storage.vacuum()
        self.log(f"optimización: {removed} imágenes huérfanas eliminadas")
        return json.dumps(
            {"removed": removed, "db_size_bytes": self.storage.db_size_bytes()}
        )

    def _set_private(self, enabled: bool, reason: str = "") -> None:
        """Activa/desactiva el modo privado con sus efectos asociados."""
        enabled = bool(enabled)
        was = self.private_mode
        self.private_mode = enabled
        self.monitor.reload_config()
        self._private_since = time.time() if enabled else None
        if enabled and not was and bool(self.config.get("clear-on-private")):
            removed = self.storage.clear(
                include_pinned=False,
                protect_pinned=bool(self.config.get("pinned-survive-clear")),
            )
            # Limpiar también la pila de deshacer para no retener secretos en memoria
            self._undo_stack.clear()
            if removed:
                self.log(f"modo privado: vaciadas {removed} entradas no fijadas")
        if enabled != was:
            suffix = f" ({reason})" if reason else ""
            self.log(f"modo privado: {'activado' if enabled else 'desactivado'}{suffix}")
        self._emit_changed()

    def _m_SetPrivate(self, enabled: bool) -> bool:
        self._set_private(enabled)
        return True

    def _m_TogglePrivate(self) -> bool:
        self._set_private(not self.private_mode)
        return self.private_mode

    def _m_Export(self, scope: str) -> str:
        return json.dumps(self.storage.export_data(scope or "all"))

    def _m_Import(self, payload: str, replace: bool) -> str:
        result = self.storage.import_json(payload, replace=bool(replace))
        self._sync_write()
        self._emit_changed()
        return json.dumps(result)

    def _m_GetStatus(self) -> str:
        return json.dumps(
            {
                "version": __version__,
                "private_mode": self.private_mode,
                "enabled": bool(self.config.get("enabled")),
                "screen_locked": self._screen_locked,
                "count": self.storage.count(),
                "pinned_count": self.storage.count_pinned(),
                "db_path": str(self.storage.db_path),
                "db_size_bytes": self.storage.db_size_bytes(),
                "data_dir": str(self.storage.root),
                "log_path": str(paths.diagnostics_log()),
                "config_backend": self.config.backend,
                "config_path": str(self.config.path_backend()),
                "xtest_available": x11.xtest_available(),
                "undo_available": bool(self._undo_stack),
                "pinned_sync_dir": str(self._sync_path.parent) if self._sync_path else "",
                "pinned_sync_file": str(self._sync_path) if self._sync_path else "",
                "active_profile": (profiles.active_profile(self.config) or {}).get("name", ""),
                "conflicts": self.conflicts,
                "max_items": int(self.config.get("max-items")),
                "max_age_days": int(self.config.get("max-age-days")),
                "max_text_bytes": int(self.config.get("max-text-bytes")),
                "max_image_bytes": int(self.config.get("max-image-bytes")),
                **self.storage.encryption_status(),
            }
        )

    def _m_Ping(self) -> str:
        return "pong"

    # -- ciclo de vida --------------------------------------------------------
    def run(self) -> int:
        self._log_conflicts()
        self._name_id = Gio.bus_own_name(
            Gio.BusType.SESSION,
            BUS_NAME,
            Gio.BusNameOwnerFlags.NONE,
            self._on_bus_acquired,
            None,
            self._on_name_lost,
        )
        for sig in (signal.SIGINT, signal.SIGTERM):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, self._on_signal)
        self.log(f"demonio arrancado; datos en {self.storage.root}")
        self._loop.run()
        self.monitor.stop()
        if self._sync_monitor is not None:
            try:
                self._sync_monitor.cancel()
            except Exception:
                pass
        self.storage.close()
        if self._name_id:
            Gio.bus_unown_name(self._name_id)
        return 0

    def _on_signal(self) -> bool:
        self.log("señal recibida; apagando")
        self._loop.quit()
        return GLib.SOURCE_REMOVE


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="portapd", description=__doc__)
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="directorio de datos (por defecto ~/.local/share/portap)",
    )
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args(argv)

    if not Gtk.init_check(sys.argv[:1])[0]:
        print(
            "portapd: no hay servidor X11 disponible ($DISPLAY); "
            "la monitorización del portapapeles requiere X11.",
            file=sys.stderr,
        )
        return 2

    migration.run(report_log=print if args.verbose else None)
    root = args.data_dir if args.data_dir else paths.data_dir()
    try:
        daemon = Daemon(root, verbose=args.verbose)
    except (StorageDecryptionError, crypto.KeyStoreError) as exc:
        print(
            f"portapd: ERROR DE CIFRADO — {exc}\n"
            "La base de datos NO se ha modificado ni sobrescrito para proteger tus datos.",
            file=sys.stderr,
        )
        return 3
    return daemon.run()


if __name__ == "__main__":
    raise SystemExit(main())
