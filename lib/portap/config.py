"""Configuración de Portap.

Fuente de verdad: GSettings, esquema ``org.portap.clipboard`` (lo instala el
paquete .deb en /usr/share/glib-2.0/schemas o scripts/install-dev.sh en
~/.local/share/glib-2.0/schemas). Si el esquema no está disponible se usa JSON
en ~/.config/portap/config.json.

GSettings propaga los cambios entre procesos: la ventana de ajustes, el panel y
el demonio escuchan 'changed' y aplican todo en caliente.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from gi.repository import Gio, GLib

from . import crypto
from .paths import config_dir

SCHEMA_ID = "org.portap.clipboard"

DEFAULTS: dict[str, object] = {
    # -- General ------------------------------------------------------------
    "enabled": True,
    "autostart": True,
    "shortcut": "<Super>v",
    "shortcut-private": "",
    "language": "auto",                 # auto | es | en
    "show-tray-icon": True,             # icono en la bandeja del sistema
    # -- Historial ----------------------------------------------------------
    "max-items": 200,                   # 0 = sin límite
    "max-text-bytes": 1048576,
    "max-image-bytes": 8388608,
    "thumbnail-px": 320,
    "max-db-mb": 200,                   # 0 = sin límite
    "duplicate-mode": "move-top",       # move-top | discard | allow
    "sort-order": "recent",             # recent | usage
    "max-age-days": 30,                 # 0 = sin límite
    "confirm-delete": True,             # pedir confirmación al borrar
    # -- Fijados ------------------------------------------------------------
    "pinned-max": 0,                    # 0 = ilimitado
    "pinned-survive-clear": True,
    "pinned-sync-dir": "",              # carpeta para sincronizar fijados ("" = desactivado)
    # -- Privacidad y seguridad --------------------------------------------
    "private-on-lock": False,
    "private-auto-off-minutes": 0,      # 0 = nunca; desactiva el modo privado solo
    "clear-on-private": False,          # vaciar lo no fijado al activar modo privado
    "private-off-on-unlock": False,
    "exclude-secret-hint": True,
    "exclude-patterns": ["-----BEGIN [A-Z ]*PRIVATE KEY-----"],
    "exclude-windows": [],
    "privacy-profiles": "",             # JSON con los perfiles de privacidad
    "active-profile": "",               # id del perfil activo ("" = ninguno)
    "auto-clear-minutes": 0,            # 0 = nunca
    # -- Apariencia ---------------------------------------------------------
    "theme": "system",                  # system | light | dark
    "panel-width": 660,
    "panel-height": 540,
    "panel-position": "center",         # center | cursor | top-left | top-right | bottom-center
    "panel-monitor": "auto",            # auto | primary | 0 | 1 | 2 ...
    "remember-position": False,
    "panel-x": 0,
    "panel-y": 0,
    "accent-color": "",                 # "" = color de selección del tema; si no, #rrggbb
    "bg-color": "",                     # "" = fondo del tema
    "bg-opacity": 100,                  # 0..100
    "fg-color": "",                     # "" = texto del tema
    "border-color": "",                 # "" = borde del tema
    "border-width": 1,                  # 0..4
    "corner-radius": 12,                # 0..28
    "shadow-intensity": 60,             # 0..100
    "font-scale": 100,                  # 80..140 (%)
    "row-density": "normal",            # compact | normal | comfortable
    "row-spacing": 0,                   # 0..12 px entre filas
    "row-radius": 0,                    # 0..16 px radio de cada fila
    "animation-type": "fade",           # none | fade | scale
    "animation-duration": 105,          # 0..400 ms
    "show-header": True,
    "show-footer": True,
    "show-row-buttons": True,
    "show-thumbnails": True,
    "show-item-numbers": False,         # mostrar números 1..9 y pegar con Alt+1..9
    "preview-lines": 2,                 # 1..5
    "show-metadata": True,
    "show-source": True,                # mostrar la app de origen en los metadatos
    "timestamp-format": "relative",     # relative | clock | date
    # -- Comportamiento -----------------------------------------------------
    "paste-auto": True,
    "paste-mode": "auto",               # auto | ctrl-v | ctrl-shift-v
    "paste-delay-ms": 110,              # espera entre activar la ventana e inyectar
    "paste-terminal-apps": [             # apps donde el modo auto usa Ctrl+Shift+V
        "gnome-terminal",
        "gnome-terminal-server",
        "xterm",
        "uxterm",
        "konsole",
        "tilix",
        "terminator",
        "alacritty",
        "kitty",
        "xfce4-terminal",
        "mate-terminal",
        "guake",
        "tilda",
        "sakura",
        "lxterminal",
    ],
    "close-on-select": True,
    "close-on-focus-out": True,
    "single-click-paste": True,         # False = doble clic para pegar (facilita arrastrar)
    "remember-search": False,
    "focus-on-open": "search",          # search | first-row | list
    # -- Avanzado -----------------------------------------------------------
    "diagnostics-log": False,
}

TYPES: dict[str, str] = {
    "enabled": "b",
    "autostart": "b",
    "shortcut": "s",
    "shortcut-private": "s",
    "language": "s",
    "show-tray-icon": "b",
    "max-items": "u",
    "max-text-bytes": "u",
    "max-image-bytes": "u",
    "thumbnail-px": "u",
    "max-db-mb": "u",
    "duplicate-mode": "s",
    "sort-order": "s",
    "max-age-days": "u",
    "confirm-delete": "b",
    "pinned-max": "u",
    "pinned-survive-clear": "b",
    "pinned-sync-dir": "s",
    "private-on-lock": "b",
    "private-auto-off-minutes": "u",
    "clear-on-private": "b",
    "private-off-on-unlock": "b",
    "exclude-secret-hint": "b",
    "exclude-patterns": "as",
    "exclude-windows": "as",
    "privacy-profiles": "s",
    "active-profile": "s",
    "auto-clear-minutes": "u",
    "theme": "s",
    "panel-width": "u",
    "panel-height": "u",
    "panel-position": "s",
    "panel-monitor": "s",
    "remember-position": "b",
    "panel-x": "i",
    "panel-y": "i",
    "accent-color": "s",
    "bg-color": "s",
    "bg-opacity": "u",
    "fg-color": "s",
    "border-color": "s",
    "border-width": "u",
    "corner-radius": "u",
    "shadow-intensity": "u",
    "font-scale": "u",
    "row-density": "s",
    "row-spacing": "u",
    "row-radius": "u",
    "animation-type": "s",
    "animation-duration": "u",
    "show-header": "b",
    "show-footer": "b",
    "show-row-buttons": "b",
    "show-thumbnails": "b",
    "show-item-numbers": "b",
    "preview-lines": "u",
    "show-metadata": "b",
    "show-source": "b",
    "timestamp-format": "s",
    "paste-auto": "b",
    "paste-mode": "s",
    "paste-delay-ms": "u",
    "paste-terminal-apps": "as",
    "close-on-select": "b",
    "close-on-focus-out": "b",
    "single-click-paste": "b",
    "remember-search": "b",
    "focus-on-open": "s",
    "diagnostics-log": "b",
}

# Claves renombradas respecto a v0.2.0 (migración desde org.clipmint.clipboard)
LEGACY_KEY_MAP = {
    "opacity": "bg-opacity",
    "animation": "animation-type",
    "shadow": "shadow-intensity",
}


_MISSING = object()


class Config:
    def __init__(self) -> None:
        self._settings: Gio.Settings | None = None
        try:
            source = Gio.SettingsSchemaSource.get_default()
            schema = source.lookup(SCHEMA_ID, True) if source else None
        except Exception:
            schema = None
        if schema is not None:
            self._settings = Gio.Settings.new_full(schema, None, None)
        self._json_path = config_dir() / "config.json"
        self._json = self._load_json()
        self._listeners: list[Callable[[str], None]] = []
        if self._settings is not None:
            self._settings.connect("changed", self._on_changed)

    # -- respaldo JSON -------------------------------------------------------
    def _load_json(self) -> dict:
        if self._json_path.exists():
            try:
                data = json.loads(self._json_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    merged = dict(DEFAULTS)
                    for key, value in data.items():
                        if key in LEGACY_KEY_MAP:
                            new_key = LEGACY_KEY_MAP[key]
                            merged[new_key] = _convert_legacy(new_key, value)
                        elif key in DEFAULTS:
                            merged[key] = value
                    return merged
            except (OSError, ValueError):
                pass
        return dict(DEFAULTS)

    def _save_json(self) -> None:
        crypto.atomic_write_text(
            self._json_path,
            json.dumps(self._json, indent=2, ensure_ascii=False) + "\n",
            mode=0o600,
        )

    # -- cambios -------------------------------------------------------------
    def _on_changed(self, _settings, key: str) -> None:
        for callback in list(self._listeners):
            try:
                callback(key)
            except Exception:
                pass

    def on_change(self, callback: Callable[[str], None]) -> int:
        self._listeners.append(callback)
        return len(self._listeners) - 1

    def disconnect(self, handler: int) -> None:
        if 0 < handler <= len(self._listeners):
            self._listeners[handler - 1] = lambda _key: None

    # -- API -----------------------------------------------------------------
    @property
    def backend(self) -> str:
        return "gsettings" if self._settings is not None else "json"

    def path_backend(self) -> Path:
        return self._json_path

    def get(self, key: str, default=_MISSING):
        if key not in DEFAULTS:
            if default is not _MISSING:
                return default
            raise KeyError(key)
        if self._settings is not None:
            return self._settings.get_value(key).unpack()
        return self._json.get(key, DEFAULTS[key])

    def set(self, key: str, value) -> None:
        if key not in DEFAULTS:
            raise KeyError(key)
        if self._settings is None:
            self._json[key] = value
            self._save_json()
            for callback in list(self._listeners):
                callback(key)
            return
        if TYPES[key] == "as":
            if isinstance(value, str):
                value = [value] if value else []
            else:
                value = list(value or [])
        variant = GLib.Variant(TYPES[key], value)
        if self._settings.get_value(key) == variant:
            return
        self._settings.set_value(key, variant)
        Gio.Settings.sync()

    def has_user_value(self, key: str) -> bool:
        if self._settings is None:
            return key in self._json
        return self._settings.get_user_value(key) is not None

    def set_value_variant(self, key: str, variant: GLib.Variant) -> None:
        """Escribe un GVariant ya construido (usado por la migración)."""
        if self._settings is None:
            raise RuntimeError("sin backend GSettings")
        self._settings.set_value(key, variant)

    def reset(self, key: str) -> None:
        if self._settings is not None:
            self._settings.reset(key)
            Gio.Settings.sync()
        else:
            self._json[key] = DEFAULTS[key]
            self._save_json()
            for callback in list(self._listeners):
                callback(key)

    def reset_all(self) -> None:
        for key in DEFAULTS:
            self.reset(key)

    def snapshot(self) -> dict:
        return {key: self.get(key) for key in DEFAULTS}

    def export_settings(self) -> dict:
        """Volcado de todos los ajustes para copia de seguridad."""
        return {
            "format": "portap-settings",
            "version": 1,
            "settings": self.snapshot(),
        }

    def import_settings(self, payload) -> dict:
        """Aplica un volcado de ajustes. Devuelve {'applied': n, 'skipped': [...]}."""
        if isinstance(payload, dict) and isinstance(payload.get("settings"), dict):
            raw = payload["settings"]
        else:
            raw = payload if isinstance(payload, dict) else {}
        applied = 0
        skipped: list[str] = []
        for key, value in raw.items():
            if key not in DEFAULTS:
                skipped.append(str(key))
                continue
            coerced = _coerce(key, value)
            if coerced is None:
                skipped.append(str(key))
                continue
            try:
                self.set(key, coerced)
                applied += 1
            except Exception:
                skipped.append(str(key))
        return {"applied": applied, "skipped": skipped}

    def _profile_exclusions(self) -> tuple[list[str], list[str]]:
        """Exclusiones efectivas: globales + las del perfil activo."""
        from . import profiles as profiles_module

        active_id = str(self.get("active-profile") or "")
        if not active_id:
            return [], []
        loaded = profiles_module.load_profiles(self)
        return profiles_module.effective_lists(
            loaded,
            active_id,
            self.get("exclude-windows") or [],
            self.get("exclude-patterns") or [],
        )

    def exclude_patterns(self) -> list[str]:
        windows, patterns = self._profile_exclusions()
        return patterns or list(self.get("exclude-patterns") or [])

    def exclude_windows(self) -> list[str]:
        windows, patterns = self._profile_exclusions()
        return windows or list(self.get("exclude-windows") or [])

    def language(self) -> str:
        """Idioma efectivo: 'es' o 'en' (resuelve 'auto' con el entorno)."""
        import os

        value = str(self.get("language") or "auto")
        if value in ("es", "en"):
            return value
        env = (
            os.environ.get("LC_ALL")
            or os.environ.get("LC_MESSAGES")
            or os.environ.get("LANG")
            or ""
        )
        return "es" if env.lower().startswith("es") else "en"


def _coerce(key: str, value):
    """Valida y convierte un valor JSON al tipo de la clave, o None si no vale."""
    gtype = TYPES[key]
    if gtype == "b":
        return value if isinstance(value, bool) else None
    if gtype == "u":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        number = int(value)
        return number if number >= 0 else None
    if gtype == "i":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        return int(value)
    if gtype == "s":
        return value if isinstance(value, str) else None
    if gtype == "as":
        if isinstance(value, list) and all(isinstance(v, str) for v in value):
            return list(value)
        return None
    return None


def _convert_legacy(new_key: str, value):
    """Convierte valores de claves renombradas de la v0.2.0."""
    if new_key == "animation-type":
        return "fade" if value else "none"
    if new_key == "shadow-intensity":
        return 60 if value else 0
    return value
