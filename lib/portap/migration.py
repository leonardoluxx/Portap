"""Migración automática desde la versión 0.x («Clipboard Native Mint»).

Qué se migra, en orden, sin perder historial ni ajustes:

1. **Datos**: ~/.local/share/clipboard-native-mint → ~/.local/share/portap
   (SQLite + imágenes + miniaturas). Se mueve el directorio completo.
2. **Configuración JSON de respaldo**: ~/.config/clipboard-native-mint/config.json
   → ~/.config/portap/config.json.
3. **GSettings**: claves del esquema antiguo `org.clipmint.clipboard` →
   `org.portap.clipboard`, traduciendo las claves que cambiaron de nombre
   (`opacity` → `bg-opacity`, `animation` → `animation-type`,
   `shadow` → `shadow-intensity`). Se lee del esquema antiguo si sigue
   instalado; si no, se vuelca con `dconf dump` (dconf está en Cinnamon).
   Solo se escriben claves que el usuario no haya fijado ya en el esquema nuevo.
4. **Autostart**: se borra el .desktop antiguo del usuario.
5. **Atajos de Cinnamon**: se eliminan las entradas antiguas (comandos
   `clipmint-toggle` / `clipmint-private-toggle`); el demonio creará las nuevas
   a partir de los ajustes ya migrados.

Todo queda marcado en ~/.config/portap/.migrated-from-v0 para no repetirlo.
"""

from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path

from gi.repository import GLib, Gio

from . import crypto, paths
from .config import DEFAULTS, LEGACY_KEY_MAP, TYPES, Config, _convert_legacy

MARKER_NAME = ".migrated-from-v0"


def _marker() -> Path:
    return paths.config_dir() / MARKER_NAME


def migrate_data_dir() -> str | None:
    target = paths.data_dir()
    if target.exists():
        return None
    for legacy in paths.legacy_data_dirs():
        if legacy.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                legacy.rename(target)
            except OSError:
                shutil.copytree(legacy, target)
                shutil.rmtree(legacy, ignore_errors=True)
            return str(target)
    return None


def migrate_json_config() -> str | None:
    target = paths.config_dir() / "config.json"
    if target.exists():
        return None
    for legacy_dir in paths.legacy_config_dirs():
        legacy = legacy_dir / "config.json"
        if legacy.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(legacy, target)
            return str(target)
    return None


def _legacy_values_from_schema() -> dict[str, object]:
    """Lee el esquema antiguo si sigue instalado (instalación de desarrollo)."""
    try:
        source = Gio.SettingsSchemaSource.get_default()
        schema = source.lookup(paths.LEGACY_SCHEMA_ID, True) if source else None
    except Exception:
        schema = None
    if schema is None:
        return {}
    settings = Gio.Settings.new_full(schema, None, None)
    values: dict[str, object] = {}
    for key in schema.list_keys():
        user_value = settings.get_user_value(key)
        if user_value is not None:
            values[key] = user_value.unpack()
    return values


def _legacy_values_from_dconf() -> dict[str, str]:
    """Respaldo: volcado de dconf en la ruta antigua (texto GVariant)."""
    try:
        result = subprocess.run(
            ["dconf", "dump", paths.LEGACY_SCHEMA_PATH],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    if result.returncode != 0:
        return {}
    values: dict[str, str] = {}
    for line in result.stdout.splitlines():
        if "=" not in line or line.startswith("["):
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip()
    return values


def migrate_gsettings(config: Config | None = None) -> dict[str, str]:
    """Copia los ajustes antiguos al esquema nuevo. Devuelve {clave: valor}."""
    config = config or Config()
    if config.backend != "gsettings":
        return {}
    migrated: dict[str, str] = {}

    for legacy_key, value in _legacy_values_from_schema().items():
        new_key = LEGACY_KEY_MAP.get(legacy_key, legacy_key)
        if new_key not in DEFAULTS or config.has_user_value(new_key):
            continue
        try:
            config.set(new_key, _convert_legacy(new_key, value))
            migrated[new_key] = str(value)
        except Exception:
            continue

    for legacy_key, text in _legacy_values_from_dconf().items():
        new_key = LEGACY_KEY_MAP.get(legacy_key, legacy_key)
        if new_key not in DEFAULTS or config.has_user_value(new_key):
            continue
        if legacy_key in ("opacity", "animation", "shadow"):
            # valores booleanos/enteros simples: se interpretan con su tipo
            converted = _convert_legacy(
                new_key, text.strip() in ("true", "1", "uint32 1")
            )
            try:
                gtype = TYPES[new_key]
                variant = (
                    GLib.Variant(gtype, converted)
                    if gtype in ("s", "b", "u", "i")
                    else None
                )
                if variant is not None:
                    config.set_value_variant(new_key, variant)
                    migrated[new_key] = text
            except Exception:
                continue
            continue
        try:
            target_type = GLib.VariantType(TYPES[new_key])
            variant = GLib.Variant.parse(target_type, text, None, None)
            config.set_value_variant(new_key, variant)
            migrated[new_key] = text
        except Exception:
            continue
    try:
        Gio.Settings.sync()
    except Exception:
        pass
    return migrated


def remove_legacy_autostart() -> list[str]:
    removed = []
    for name in paths.LEGACY_AUTOSTART_NAMES:
        candidate = paths.autostart_dir() / name
        if candidate.exists():
            try:
                candidate.unlink()
                removed.append(str(candidate))
            except OSError:
                pass
    return removed


def remove_legacy_shortcuts() -> bool:
    try:
        from . import keybindings

        return keybindings.remove_legacy()
    except Exception:
        return False


def needs_migration() -> bool:
    return not _marker().exists()


def run(report_log=None) -> dict:
    """Ejecuta la migración una sola vez. Devuelve un informe."""
    report: dict = {}
    crypto.secure_mkdir(paths.config_dir(), 0o700)
    data = migrate_data_dir()
    if data:
        report["data_dir"] = data
    legacy_json = migrate_json_config()
    if legacy_json:
        report["json_config"] = legacy_json
    if needs_migration():
        migrated = migrate_gsettings()
        if migrated:
            report["gsettings"] = migrated
        removed = remove_legacy_autostart()
        if removed:
            report["autostart_removed"] = removed
        if remove_legacy_shortcuts():
            report["shortcuts_removed"] = True
        try:
            crypto.atomic_write_text(
                _marker(), f"migrated_at={int(time.time())}\n", mode=0o600
            )
        except OSError:
            pass
    if report and report_log:
        report_log(f"migración desde v0.x: {report}")
    return report
