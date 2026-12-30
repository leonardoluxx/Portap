"""Atajos personalizados de Cinnamon (alta, cambio y baja) para Portap.

API verificada en Linux Mint 22.3 / Cinnamon 6.6.9 leyendo los ficheros
instalados:
  * /usr/share/glib-2.0/schemas/org.cinnamon.desktop.keybindings.gschema.xml
      - org.cinnamon.desktop.keybindings, clave 'custom-list' (as) con nombres
        de entrada ("custom0", "custom1", ...)
      - org.cinnamon.desktop.keybindings.custom-keybinding (relocalizable) con
        name / command / binding (as)
  * /usr/share/cinnamon/cinnamon-settings/bin/KeybindingTable.py
      - ruta: /org/cinnamon/desktop/keybindings/custom-keybindings/<entrada>/
      - keybindings.js solo recarga cuando cambia 'custom-list': hay que
        "tocar" esa clave añadiendo y quitando una entrada falsa.
  * Gio.Settings.sync() es obligatorio: dconf escribe de forma diferida.

Portap usa dos atajos propios:
  * panel   → comando `<lanzador> portap`          (abre/oculta el panel)
  * private → comando `<lanzador> portapctl toggle-private`
Ninguno pisa atajos ajenos: se elige un slot `customN` libre y solo se toca la
entrada cuyo comando es nuestro.
"""

from __future__ import annotations

from pathlib import Path

from gi.repository import Gio

from . import paths

PARENT_SCHEMA = "org.cinnamon.desktop.keybindings"
CUSTOM_SCHEMA = "org.cinnamon.desktop.keybindings.custom-keybinding"
CUSTOM_BASE = "/org/cinnamon/desktop/keybindings/custom-keybindings"
DUMMY = "__dummy__"

SHORTCUTS = {
    "panel": {
        "name": "Portap — abrir el historial",
        "legacy": ("clipmint-toggle",),
    },
    "private": {
        "name": "Portap — modo privado",
        "legacy": ("clipmint-private-toggle",),
    },
}


def binding_to_accel(binding: str) -> str:
    """Normaliza un atajo tipo 'Super+V' / '<Super>v' al formato de Cinnamon."""
    text = (binding or "").strip()
    if not text:
        return ""
    if "<" in text and ">" in text:
        parts = []
        rest = text
        while rest.startswith("<"):
            end = rest.find(">")
            if end < 0:
                break
            parts.append(rest[: end + 1])
            rest = rest[end + 1 :]
        if rest:
            parts.append(rest.lower())
        return "".join(parts)
    if "+" in text:
        *mods, key = text.split("+")
        if mods:
            names = {
                "ctrl": "Control",
                "control": "Control",
                "shift": "Shift",
                "alt": "Alt",
                "super": "Super",
                "win": "Super",
                "meta": "Super",
                "cmd": "Super",
            }
            parts = []
            for mod in mods:
                clean = mod.strip().lower()
                if clean:
                    parts.append(f"<{names.get(clean, mod.strip().title())}>")
            key_name = key.strip()
            if key_name[:1].lower() == "f" and key_name[1:].isdigit():
                key_name = key_name.upper()  # F1..F12 se escriben en mayúscula
            else:
                key_name = key_name.lower()
            return "".join(parts) + key_name
    return text.lower()


def accel_to_human(binding: str) -> str:
    accel = binding_to_accel(binding)
    if not accel:
        return ""
    human = (
        accel.replace("<Super>", "Super+")
        .replace("<Primary>", "Ctrl+")
        .replace("<Control>", "Ctrl+")
        .replace("<Shift>", "Shift+")
        .replace("<Alt>", "Alt+")
        .replace("<", "")
        .replace(">", "")
    )
    return human[:-1] + human[-1].upper() if human else human


def available() -> bool:
    try:
        source = Gio.SettingsSchemaSource.get_default()
        return bool(source and source.lookup(PARENT_SCHEMA, True))
    except Exception:
        return False


def _parent() -> Gio.Settings:
    return Gio.Settings.new(PARENT_SCHEMA)


def _entry_settings(entry: str) -> Gio.Settings:
    return Gio.Settings.new_with_path(CUSTOM_SCHEMA, f"{CUSTOM_BASE}/{entry}/")


def _tokens(command: str) -> list[str]:
    return [part for part in (command or "").strip().split() if part]


def command_matches(kind: str, command: str) -> bool:
    tokens = _tokens(command)
    if not tokens:
        return False
    base = Path(tokens[0]).name
    if kind == "panel":
        return base == "portap" and len(tokens) == 1
    if kind == "private":
        return base == "portapctl" and "toggle-private" in tokens[1:]
    return False


def command_is_legacy(command: str) -> bool:
    tokens = _tokens(command)
    if not tokens:
        return False
    base = Path(tokens[0]).name
    return any(base == legacy for legacy in ("clipmint-toggle", "clipmint-private-toggle"))


def read_entries() -> list[dict]:
    if not available():
        return []
    parent = _parent()
    found = []
    for entry in parent.get_strv("custom-list"):
        if entry == DUMMY:
            continue
        settings = _entry_settings(entry)
        found.append(
            {
                "entry": entry,
                "name": settings.get_string("name"),
                "command": settings.get_string("command"),
                "binding": list(settings.get_strv("binding")),
                "settings": settings,
            }
        )
    return found


def touch_custom_list(mutate=None) -> None:
    parent = _parent()
    custom_list = [e for e in parent.get_strv("custom-list") if e != DUMMY]
    if mutate is not None:
        mutate(custom_list)
    parent.set_strv("custom-list", custom_list + [DUMMY])
    parent.set_strv("custom-list", custom_list)
    Gio.Settings.sync()


def find_ours(kind: str) -> list[dict]:
    return [e for e in read_entries() if command_matches(kind, e["command"])]


def _next_entry_name() -> str:
    parent = _parent()
    used = []
    for entry in parent.get_strv("custom-list"):
        if entry == DUMMY:
            continue
        try:
            used.append(int(entry.replace("custom", "")))
        except ValueError:
            continue
    index = 0
    while index in used:
        index += 1
    return f"custom{index}"


def default_command(kind: str) -> str:
    if kind == "panel":
        return paths.launcher_path("portap") or "portap"
    return f"{paths.launcher_path('portapctl') or 'portapctl'} toggle-private"


def set_shortcut(kind: str, binding: str, command: str | None = None) -> bool:
    """Registra, actualiza o (con binding vacío) elimina el atajo."""
    if not available():
        return False
    name = SHORTCUTS[kind]["name"]
    accel = binding_to_accel(binding)
    if not accel:
        return remove_shortcut(kind)
    command = command or default_command(kind)
    ours = find_ours(kind)
    if ours:
        entry = ours[0]["entry"]
        settings = _entry_settings(entry)
        settings.set_string("name", name)
        settings.set_string("command", command)
        settings.set_strv("binding", [accel])
        Gio.Settings.sync()
        touch_custom_list()
        return True

    entry = _next_entry_name()
    settings = _entry_settings(entry)
    settings.set_string("name", name)
    settings.set_string("command", command)
    settings.set_strv("binding", [accel])
    Gio.Settings.sync()

    def add(custom_list: list[str]) -> None:
        custom_list.append(entry)

    touch_custom_list(add)
    return True


def _remove_entries(entries: list[dict]) -> bool:
    if not entries:
        return True
    names = [e["entry"] for e in entries]
    for item in entries:
        for key in ("name", "command", "binding"):
            item["settings"].reset(key)
    Gio.Settings.sync()

    def remove(custom_list: list[str]) -> None:
        for name in names:
            if name in custom_list:
                custom_list.remove(name)

    touch_custom_list(remove)
    return True


def remove_shortcut(kind: str) -> bool:
    if not available():
        return False
    return _remove_entries(find_ours(kind))


def remove_legacy() -> bool:
    """Elimina atajos de la versión 0.x (comandos clipmint-*)."""
    if not available():
        return False
    legacy = [e for e in read_entries() if command_is_legacy(e["command"])]
    if not legacy:
        return False
    return _remove_entries(legacy)


def get_binding(kind: str) -> str:
    ours = find_ours(kind)
    if not ours:
        return ""
    binding = ours[0]["binding"]
    return binding[0] if binding else ""


def reconcile(settings) -> None:
    """Mantiene Cinnamon sincronizado con GSettings (fuente de verdad)."""
    if not available():
        return
    remove_legacy()
    for kind, config_key in (("panel", "shortcut"), ("private", "shortcut-private")):
        wanted = binding_to_accel(str(settings.get(config_key) or ""))
        current = get_binding(kind)
        if wanted == current:
            continue
        if wanted:
            set_shortcut(kind, wanted)
        else:
            remove_shortcut(kind)


def status_lines() -> list[str]:
    lines = []
    for kind in SHORTCUTS:
        binding = get_binding(kind)
        if binding:
            lines.append(f"{kind}: {accel_to_human(binding)} ({binding})")
        else:
            lines.append(f"{kind}: (sin atajo)")
    return lines
