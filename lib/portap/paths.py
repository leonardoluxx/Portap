"""Rutas de usuario, rutas heredadas (para migración) y localización de
lanzadores. Todo dentro del home del usuario; nada del sistema se escribe."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

# Nota: "clipmint" y "clipboard-native-mint" solo aparecen en este módulo y en
# migration.py como nombres de la versión 0.x, para poder migrar sus datos.

APP_ID = "portap"
from . import __version__ as VERSION  # noqa: E402  (fuente única de la versión)

# Rutas de la versión de desarrollo anterior (v0.x, "Clipboard Native Mint").
# Solo se usan para migrar datos; nunca se escriben.
LEGACY_APP_ID = "clipboard-native-mint"
LEGACY_SCHEMA_ID = "org.clipmint.clipboard"
LEGACY_SCHEMA_PATH = "/org/clipmint/clipboard/"
LEGACY_AUTOSTART_NAMES = [
    "clipboard-native-mint-daemon.desktop",
]


def legacy_data_dirs() -> list[Path]:
    """Directorios de datos de la versión 0.x (solo para migrar)."""
    return [
        _xdg("XDG_DATA_HOME", ".local/share") / LEGACY_APP_ID,
    ]


def legacy_config_dirs() -> list[Path]:
    return [
        _xdg("XDG_CONFIG_HOME", ".config") / LEGACY_APP_ID,
    ]


def _xdg(env: str, fallback: str) -> Path:
    base = os.environ.get(env) or str(Path.home() / fallback)
    return Path(base)


def config_dir() -> Path:
    return _xdg("XDG_CONFIG_HOME", ".config") / APP_ID


def data_dir() -> Path:
    """Directorio de datos (BD SQLite + imágenes). Sobrescribible por entorno."""
    override = os.environ.get("PORTAP_DATA_DIR")
    if override:
        return Path(override)
    return _xdg("XDG_DATA_HOME", ".local/share") / APP_ID


def cache_dir() -> Path:
    return _xdg("XDG_CACHE_HOME", ".cache") / APP_ID


def diagnostics_log() -> Path:
    return cache_dir() / "daemon.log"


def autostart_dir() -> Path:
    return _xdg("XDG_CONFIG_HOME", ".config") / "autostart"


def autostart_file() -> Path:
    return autostart_dir() / "portap-daemon.desktop"


CHANGELOG_FILE = "CHANGELOG.md"


def _lib_dir() -> Path:
    return Path(__file__).resolve().parent.parent


def launcher_path(name: str) -> str | None:
    """Localiza un lanzador (portap-settings, portapctl…) en dev o instalado."""
    found = shutil.which(name)
    if found:
        return found
    candidates = [
        _lib_dir().parent / "bin" / name,
        Path("/usr/bin") / name,
        Path("/usr/lib/portap/bin") / name,
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return None


def spawn_command(module_flag: str) -> list[str]:
    """Orden para relanzar un proceso interno (panel, ajustes) sea cual sea el
    modo de instalación. Se apoya en el propio `portap` de bin/ o /usr/bin."""
    launcher = launcher_path("portap")
    if launcher:
        return [sys.executable, launcher, module_flag]
    return [sys.executable, "-c", f"from portap import cli; cli.main({module_flag!r})"]
