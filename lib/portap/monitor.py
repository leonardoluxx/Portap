"""Monitorización del portapapeles X11 con Gtk.Clipboard (sin bloqueos).

Captura
-------
`owner-change` avisa de cada cambio de dueño de CLIPBOARD. La lectura se hace
con la API **asíncrona** de Gtk (request_targets / request_text /
request_image), nunca con las funciones `wait_for_*`: esas bloquean el bucle
principal del demonio y, si el dueño del portapapeles ha muerto o no responde,
lo dejan colgado (se comprobó en una máquina real: el demonio dejaba de atender
D-Bus y de procesar SIGTERM). Con la API asíncrona hay un temporizador acotado
y reintentos: si el dueño no contesta, la copia se descarta sin bloquear nada.

Escritura (CopyItem)
--------------------
1. Se pone el contenido con `set_text` / `set_image` y **no** se llama a
   `clipboard.store()`. `store()` entrega una instantánea al CLIPBOARD_MANAGER
   (csd-clipboard en Cinnamon); si después otra aplicación copia algo y se
   cierra, el gestor puede restaurar esa instantánea antigua y aparece
   «contenido viejo» al pegar. El demonio es residente y sirve la selección por
   sí mismo, así que no lo necesita.
2. Se verifica que seguimos siendo dueños de la selección (XGetSelectionOwner,
   sin bloqueo) y que el contenido servido es el que acabamos de poner.
3. `clipboard_matches()` responde a `VerifyItem` sin bloquearse: solo dice sí
   cuando el dueño sigue siendo el nuestro y el hash corresponde.
"""

from __future__ import annotations

import hashlib
import re
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")

from gi.repository import Gdk, GdkPixbuf, GLib, Gtk  # noqa: E402

SECRET_HINT_ATOM = "x-kde-passwordManagerHint"

TEXT_TARGETS = {
    "UTF8_STRING",
    "text/plain;charset=utf-8",
    "text/plain",
    "STRING",
    "TEXT",
}

IMAGE_TARGETS = {
    "image/png",
    "image/bmp",
    "image/x-MS-bmp",
    "image/tiff",
    "image/jpeg",
    "image/webp",
}

# Captura asíncrona: espera máxima por la respuesta del dueño y reintentos.
CAPTURE_TIMEOUT_MS = 400
CAPTURE_RETRIES = 3
CAPTURE_RETRY_MS = 150

VERIFY_ATTEMPTS = 3
VERIFY_DELAY_MS = 40


class Capture:
    """Resultado de una lectura del portapapeles."""

    def __init__(self, kind: str, **data) -> None:
        self.kind = kind
        self.data = data

    def __repr__(self) -> str:  # pragma: no cover - depuración
        return f"<Capture {self.kind} {list(self.data)}>"


def _compile(patterns: list[str]) -> list[re.Pattern]:
    compiled = []
    for pattern in patterns or []:
        try:
            compiled.append(re.compile(pattern))
        except re.error:
            continue
    return compiled


def text_hash(text: str) -> str:
    return hashlib.sha256(("text\0" + text).encode("utf-8", "replace")).hexdigest()


def image_hash(png: bytes) -> str:
    return hashlib.sha256(b"image\0" + png).hexdigest()


def _target_names(atoms) -> list[str]:
    names = []
    for atom in atoms or []:
        try:
            names.append(atom.name())
        except Exception:
            continue
    return names


def validate_text(
    text: str | None, config, regexes: list[re.Pattern]
) -> tuple[Capture | None, str]:
    """Aplica límites y filtros a un texto leído del portapapeles."""
    if text is None:
        return None, "sin-texto"
    text = text.replace("\x00", "")
    if not text.strip():
        return None, "texto-vacio"
    size = len(text.encode("utf-8", "replace"))
    if size > int(config.get("max-text-bytes")):
        return None, "texto-demasiado-grande"
    for regex in regexes:
        if regex.search(text):
            return None, "patron-excluido"
    return Capture("text", text=text, mime="text/plain", bytes=size), "ok"


def build_image_capture(pixbuf, config) -> tuple[Capture | None, str]:
    """Convierte un GdkPixbuf en captura (PNG + miniatura) con sus límites."""
    if pixbuf is None:
        return None, "imagen-ilegible"
    # Ojo con la firma de PyGObject: save_to_bufferv(type, keys, values)
    # devuelve (ok, bytes), no escribe en un BytesIO como la API de C.
    try:
        ok, png = pixbuf.save_to_bufferv("png", [], [])
    except Exception:
        return None, "imagen-no-codificable"
    if not ok or not png:
        return None, "imagen-no-codificable"
    if len(png) > int(config.get("max-image-bytes")):
        return None, "imagen-demasiado-grande"

    max_px = max(32, int(config.get("thumbnail-px")))
    width, height = pixbuf.get_width(), pixbuf.get_height()
    scale = min(1.0, max_px / max(1, max(width, height)))
    thumb = pixbuf
    if scale < 1.0:
        thumb = pixbuf.scale_simple(
            max(1, int(width * scale)),
            max(1, int(height * scale)),
            GdkPixbuf.InterpType.BILINEAR,
        )
    thumb_png = None
    if thumb is not None:
        try:
            ok_thumb, thumb_png = thumb.save_to_bufferv("png", [], [])
            if not ok_thumb:
                thumb_png = None
        except Exception:
            thumb_png = None
    return (
        Capture(
            "image",
            png=png,
            width=width,
            height=height,
            thumb=thumb_png,
            mime="image/png",
        ),
        "ok",
    )


class ClipboardMonitor:
    """Escucha 'owner-change', captura sin bloquear y escribe con verificación."""

    def __init__(
        self,
        config,
        on_capture,
        is_private,
        active_window_getter=None,
        log=print,
    ) -> None:
        self.config = config
        self.on_capture = on_capture
        self.is_private = is_private
        self.active_window_getter = active_window_getter or (lambda: None)
        self.log = log
        self.clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        self._generation = 0
        self._busy = False
        self._timeout_source = 0
        self._retry_source = 0
        self._retries_left = 0
        self._self_copy: tuple[float, str, str] | None = None
        self._owned_hash: str | None = None
        self._owner_xid = 0
        self._regexes = _compile(config.exclude_patterns())
        self._handler_id = self.clipboard.connect(
            "owner-change", self._on_owner_change
        )
        self._last_pixbuf = None  # mantiene viva la imagen mientras somos dueños

    def stop(self) -> None:
        if self._handler_id:
            self.clipboard.disconnect(self._handler_id)
            self._handler_id = 0
        for attr in ("_timeout_source", "_retry_source"):
            source = getattr(self, attr)
            if source:
                GLib.source_remove(source)
                setattr(self, attr, 0)
        self._last_pixbuf = None

    def reload_config(self) -> None:
        self._regexes = _compile(self.config.exclude_patterns())

    # -- captura asíncrona ---------------------------------------------------
    def _on_owner_change(self, clipboard, event) -> None:
        # Cualquier cambio de dueño invalida nuestra marca hasta que la captura
        # demuestre que es el eco de lo que acabamos de copiar.
        self._owned_hash = None
        if self._busy:
            return
        self._retries_left = CAPTURE_RETRIES
        self._start_capture()

    def _start_capture(self) -> None:
        if not bool(self.config.get("enabled")) or self.is_private():
            return
        self._generation += 1
        generation = self._generation
        self._busy = True
        if self._timeout_source:
            GLib.source_remove(self._timeout_source)
        self._timeout_source = GLib.timeout_add(
            CAPTURE_TIMEOUT_MS, self._on_timeout, generation
        )
        self.clipboard.request_targets(self._on_targets, generation)

    def _on_timeout(self, generation: int) -> bool:
        self._timeout_source = 0
        if generation == self._generation and self._busy:
            self._finish_capture(generation, None, "sin-respuesta")
        return GLib.SOURCE_REMOVE

    def _on_targets(self, clipboard, atoms, n_atoms, generation) -> None:
        # PyGObject pasa (clipboard, atoms, n_atoms, user_data)
        if generation != self._generation or not self._busy:
            return
        names = _target_names(atoms)
        if not names:
            self._finish_capture(generation, None, "sin-datos")
            return
        if SECRET_HINT_ATOM in names and bool(self.config.get("exclude-secret-hint")):
            self._finish_capture(generation, None, "secreto")
            return
        if self._window_excluded():
            self._finish_capture(generation, None, "ventana-excluida")
            return
        if TEXT_TARGETS & set(names):
            self.clipboard.request_text(self._on_text, generation)
        elif IMAGE_TARGETS & set(names):
            self.clipboard.request_image(self._on_image, generation)
        else:
            self._finish_capture(generation, None, "sin-datos")

    def _on_text(self, clipboard, text, generation) -> None:
        if generation != self._generation or not self._busy:
            return
        capture, reason = validate_text(text, self.config, self._regexes)
        self._finish_capture(generation, capture, reason)

    def _on_image(self, clipboard, pixbuf, generation) -> None:
        if generation != self._generation or not self._busy:
            return
        capture, reason = build_image_capture(pixbuf, self.config)
        self._finish_capture(generation, capture, reason)

    def _finish_capture(self, generation: int, capture, reason: str) -> None:
        if generation != self._generation:
            return
        if self._timeout_source:
            GLib.source_remove(self._timeout_source)
            self._timeout_source = 0
        self._busy = False
        if capture is None:
            if reason in ("sin-respuesta", "sin-datos", "sin-texto", "imagen-ilegible"):
                if self._retries_left > 0:
                    self._retries_left -= 1
                    self._schedule_retry()
                    return
                self.log(f"captura descartada: el dueño no respondió ({reason})")
                return
            if reason not in ("texto-vacio",):
                self.log(f"descartado: {reason}")
            return
        if self._is_self_copy(capture):
            return
        try:
            self.on_capture(capture)
        except Exception as exc:  # nunca tirar el demonio por una captura
            self.log(f"captura fallida: {exc!r}")

    def _schedule_retry(self) -> None:
        if self._retry_source:
            return

        def _tick() -> bool:
            self._retry_source = 0
            self._start_capture()
            return GLib.SOURCE_REMOVE

        self._retry_source = GLib.timeout_add(CAPTURE_RETRY_MS, _tick)

    def _window_excluded(self) -> bool:
        patterns = self.config.exclude_windows()
        if not patterns:
            return False
        try:
            from .paste_rules import window_excluded

            target = self.active_window_getter()
            if target is None:
                return False
            return window_excluded(patterns, target.wm_class, target.title)
        except Exception:
            return False

    def _is_self_copy(self, capture: Capture) -> bool:
        """True si esta captura es el eco exacto de nuestro propio CopyItem."""
        if self._self_copy is None:
            return False
        deadline, kind, digest = self._self_copy
        if GLib.get_monotonic_time() / 1e6 > deadline:
            self._self_copy = None
            return False
        if capture.kind != kind:
            return False
        if kind == "text":
            digest_now = text_hash(capture.data.get("text", ""))
        else:
            digest_now = image_hash(capture.data.get("png", b""))
        if digest_now == digest:
            self._self_copy = None
            self._owned_hash = digest
            self._owner_xid = self._current_owner_xid()
            return True
        return False

    # -- propiedad y escritura con verificación ------------------------------
    def _current_owner_xid(self) -> int:
        """Ventana dueña de CLIPBOARD según X11 (consulta directa, sin bloqueo).

        Gtk.Clipboard.get_owner() devuelve None cuando la selección la posee el
        propio GTK, así que la fuente fiable es XGetSelectionOwner. Justo
        después de un set_text() nuestro, ese dueño es nuestra ventana.
        """
        try:
            from .x11 import selection_owner

            return selection_owner("CLIPBOARD")
        except Exception:
            return 0

    def _is_owner(self) -> bool:
        """¿Seguimos siendo el dueño de CLIPBOARD? (consulta X directa)"""
        if not self._owner_xid:
            return False
        current = self._current_owner_xid()
        return current != 0 and current == self._owner_xid

    def _mark_self_copy(self, kind: str, digest: str) -> None:
        self._self_copy = (GLib.get_monotonic_time() / 1e6 + 2.5, kind, digest)

    def set_text(self, text: str) -> bool:
        """Pone texto en el portapapeles y verifica que es el que se sirve."""
        digest = text_hash(text)
        self._mark_self_copy("text", digest)
        ok = self._verify_text(text)
        if ok:
            self._owned_hash = digest
        return ok

    def _verify_text(self, text: str) -> bool:
        for attempt in range(VERIFY_ATTEMPTS):
            self.clipboard.set_text(text, -1)
            self._owner_xid = self._current_owner_xid()
            if self._is_owner():
                # Somos el dueño: leer es local e instantáneo (no hay espera).
                got = self.clipboard.wait_for_text()
                if got == text:
                    self.log(f"copy texto verificado en el intento {attempt}")
                    return True
            self.log(f"copy texto: intento {attempt} sin confirmar, reintentando")
            time.sleep(VERIFY_DELAY_MS / 1000.0)
        self.clipboard.set_text(text, -1)
        self._owner_xid = self._current_owner_xid()
        if not self._is_owner():
            return False
        return self.clipboard.wait_for_text() == text

    def set_image_bytes(self, payload: bytes) -> bool:
        """Pone una imagen PNG en el portapapeles desde memoria (sin disco)."""
        if not payload:
            return False
        try:
            loader = GdkPixbuf.PixbufLoader.new_with_type("png")
            loader.write(payload)
            loader.close()
            pixbuf = loader.get_pixbuf()
        except GLib.Error:
            return False
        if pixbuf is None:
            return False
        digest = image_hash(payload)
        self._mark_self_copy("image", digest)
        self._last_pixbuf = pixbuf
        ok = self._verify_image(pixbuf)
        if ok:
            self._owned_hash = digest
        return ok

    def set_image(self, path) -> bool:
        try:
            with open(path, "rb") as handle:
                payload = handle.read()
        except OSError:
            return False
        return self.set_image_bytes(payload)

    def _verify_image(self, pixbuf) -> bool:
        for _attempt in range(VERIFY_ATTEMPTS):
            self.clipboard.set_image(pixbuf)
            self._owner_xid = self._current_owner_xid()
            if not self._is_owner():
                time.sleep(VERIFY_DELAY_MS / 1000.0)
                continue
            try:
                available = self.clipboard.wait_is_image_available()
            except Exception:
                available = False
            if available:
                current = self.clipboard.wait_for_image()
                if (
                    current is not None
                    and current.get_width() == pixbuf.get_width()
                    and current.get_height() == pixbuf.get_height()
                ):
                    return True
            time.sleep(VERIFY_DELAY_MS / 1000.0)
        return False

    # -- comprobación desde el panel -----------------------------------------
    def clipboard_matches(self, kind: str, expected_hash: str) -> bool:
        """¿El portapapeles contiene ahora mismo el contenido indicado?

        Sin bloqueo: solo responde que sí cuando seguimos siendo el dueño de la
        selección y el contenido es exactamente el que pusimos nosotros.
        """
        if self._owned_hash != expected_hash:
            return False
        if not self._is_owner():
            return False
        # Somos dueños: la lectura es local e instantánea.
        if kind == "text":
            got = self.clipboard.wait_for_text()
            return got is not None and text_hash(got.replace("\x00", "")) == expected_hash
        if kind == "image":
            try:
                if not self.clipboard.wait_is_image_available():
                    return False
                pixbuf = self.clipboard.wait_for_image()
            except Exception:
                return False
            if pixbuf is None:
                return False
            ok, png = pixbuf.save_to_bufferv("png", [], [])
            return bool(ok) and image_hash(png) == expected_hash
        return False
