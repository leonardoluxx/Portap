"""Cliente D-Bus del demonio de Portap (lo usan panel, ajustes y CLI)."""

from __future__ import annotations

import base64
import json

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

BUS_NAME = "org.portap.Daemon"
OBJECT_PATH = "/org/portap/Daemon"
INTERFACE = "org.portap.Daemon"

PANEL_BUS_NAME = "org.portap.Panel"
PANEL_OBJECT_PATH = "/org/portap/Panel"
PANEL_INTERFACE = "org.portap.Panel"

SETTINGS_BUS_NAME = "org.portap.Settings"
SETTINGS_OBJECT_PATH = "/org/portap/Settings"
SETTINGS_INTERFACE = "org.portap.Settings"

TIMEOUT_MS = 2000


class DaemonUnavailable(RuntimeError):
    """El demonio no está en el bus de sesión."""


class DaemonError(DaemonUnavailable):
    """El demonio respondió con un error propio (p. ej. fichero inválido)."""


class DaemonClient:
    def __init__(self) -> None:
        self._bus: Gio.DBusConnection | None = None

    @property
    def bus(self) -> Gio.DBusConnection:
        if self._bus is None:
            self._bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        return self._bus

    def _call(self, method: str, signature: str | None, args: tuple, timeout: int = TIMEOUT_MS):
        params = GLib.Variant(signature, args) if signature else None
        try:
            reply = self.bus.call_sync(
                BUS_NAME,
                OBJECT_PATH,
                INTERFACE,
                method,
                params,
                None,
                Gio.DBusCallFlags.NONE,
                timeout,
                None,
            )
        except GLib.Error as exc:
            if "org.portap.Error." in (exc.message or ""):
                raise DaemonError(exc.message) from exc
            raise DaemonUnavailable(exc.message) from exc
        return reply.unpack()

    # -- métodos -------------------------------------------------------------
    def ping(self) -> bool:
        try:
            return self._call("Ping", None, ())[0] == "pong"
        except DaemonUnavailable:
            return False

    def list_items(self, query: str = "", limit: int = 500) -> list[dict]:
        (payload,) = self._call("List", "(sub)", (query or "", int(limit), False))
        return json.loads(payload)

    def list_pinned(self, limit: int = 500) -> list[dict]:
        (payload,) = self._call("List", "(sub)", ("", int(limit), True))
        return json.loads(payload)

    def copy_item(self, uid: str) -> bool:
        return bool(self._call("CopyItem", "(s)", (uid,))[0])

    def verify_item(self, uid: str) -> bool:
        return bool(self._call("VerifyItem", "(s)", (uid,))[0])

    def set_tags(self, uid: str, tags: str) -> bool:
        return bool(self._call("SetTags", "(ss)", (uid, tags))[0])

    def get_item(self, uid: str) -> dict | None:
        (payload,) = self._call("GetItem", "(s)", (uid,))
        data = json.loads(payload)
        return data if isinstance(data, dict) else None

    def get_thumb(self, uid: str) -> bytes | None:
        (payload,) = self._call("GetThumb", "(s)", (uid,), timeout=5000)
        if not payload:
            return None
        try:
            return base64.b64decode(payload.encode("ascii"), validate=True)
        except Exception:
            return None

    def get_image(self, uid: str) -> bytes | None:
        (payload,) = self._call("GetImage", "(s)", (uid,), timeout=10000)
        if not payload:
            return None
        try:
            return base64.b64decode(payload.encode("ascii"), validate=True)
        except Exception:
            return None

    def rotate_key(self) -> dict:
        (payload,) = self._call("RotateKey", None, (), timeout=30000)
        return json.loads(payload)

    def update_text(self, uid: str, text: str) -> dict:
        (payload,) = self._call("UpdateText", "(ss)", (uid, text))
        data = json.loads(payload)
        return data if isinstance(data, dict) else {"ok": False, "reason": ""}

    def set_pinned(self, uid: str, pinned: bool) -> bool:
        return bool(self._call("SetPinned", "(sb)", (uid, bool(pinned)))[0])

    def delete(self, uid: str) -> bool:
        return bool(self._call("Delete", "(s)", (uid,))[0])

    def clear_all(self, include_pinned: bool = False) -> bool:
        return bool(self._call("ClearAll", "(b)", (include_pinned,))[0])

    def undo_delete(self) -> bool:
        return bool(self._call("UndoDelete", None, ())[0])

    def stats(self) -> dict:
        (payload,) = self._call("Stats", None, ())
        return json.loads(payload)

    def optimize(self) -> dict:
        (payload,) = self._call("Optimize", None, ())
        return json.loads(payload)

    def set_private(self, enabled: bool) -> bool:
        return bool(self._call("SetPrivate", "(b)", (bool(enabled),))[0])

    def toggle_private(self) -> bool:
        return bool(self._call("TogglePrivate", None, ())[0])

    def export(self, scope: str = "all") -> dict:
        (payload,) = self._call("Export", "(s)", (scope,), timeout=15000)
        return json.loads(payload)

    def import_data(self, payload: dict, replace: bool = False) -> dict:
        text = json.dumps(payload)
        (result,) = self._call("Import", "(sb)", (text, bool(replace)), timeout=30000)
        return json.loads(result)

    def status(self) -> dict:
        (payload,) = self._call("GetStatus", None, ())
        return json.loads(payload)

    # -- señal Changed -------------------------------------------------------
    def subscribe_changed(self, callback) -> int:
        return self.bus.signal_subscribe(
            BUS_NAME,
            INTERFACE,
            "Changed",
            OBJECT_PATH,
            None,
            Gio.DBusSignalFlags.NONE,
            lambda *args: callback(),
        )
