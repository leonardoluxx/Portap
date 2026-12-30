"""Detección de otros gestores de portapapeles (solo lectura, nunca se mata nada).

Portap no depende de que no haya otros gestores, pero conviene avisar: dos
gestores a la vez pueden turnarse la propiedad de CLIPBOARD y provocar pegas
inesperadas si uno de ellos guarda y restaura contenido antiguo.

La detección mira:
  * procesos en /proc (nombre del ejecutable / primer argumento),
  * lanzadores de autostart en ~/.config/autostart y /etc/xdg/autostart.
"""

from __future__ import annotations

import os
from pathlib import Path

from . import paths

KNOWN_MANAGERS = {
    "copyq": "CopyQ",
    "gpaste-daemon": "GPaste",
    "gpaste-client": "GPaste",
    "clipman": "clipman",
    "parcellite": "Parcellite",
    "clipit": "ClipIt",
    "diodon": "Diodon",
    "xfce4-clipman": "Clipman (Xfce)",
    "clipcatd": "Clipcat",
    "clipcat-menu": "Clipcat",
    "greenclip": "greenclip",
    "klipper": "Klipper",
    "clipq": "ClipQ",
}

OWN_NAMES = {"portapd", "portap"}


def _read_proc(path: str) -> str:
    try:
        with open(path, "rb") as handle:
            return handle.read().decode("utf-8", "replace").strip("\x00")
    except OSError:
        return ""


def _process_names() -> list[tuple[int, str]]:
    found = []
    proc = Path("/proc")
    try:
        entries = list(proc.iterdir())
    except OSError:
        return found
    for entry in entries:
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        comm = _read_proc(str(entry / "comm"))
        cmdline = _read_proc(str(entry / "cmdline"))
        first = cmdline.split("\x00")[0] if cmdline else ""
        base = os.path.basename(first) if first else ""
        found.append((pid, comm or base))
        if base and base != comm:
            found.append((pid, base))
    return found


def detect_processes() -> list[dict]:
    seen: dict[str, dict] = {}
    for pid, name in _process_names():
        if name in KNOWN_MANAGERS and name not in OWN_NAMES:
            entry = seen.setdefault(
                name, {"id": name, "name": KNOWN_MANAGERS[name], "pids": []}
            )
            if pid not in entry["pids"]:
                entry["pids"].append(pid)
    return sorted(seen.values(), key=lambda item: item["id"])


def detect_autostart() -> list[dict]:
    dirs = [paths.autostart_dir(), Path("/etc/xdg/autostart")]
    found: dict[str, dict] = {}
    for directory in dirs:
        try:
            entries = sorted(directory.glob("*.desktop"))
        except OSError:
            continue
        for entry in entries:
            try:
                text = entry.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if "Hidden=true" in text:
                continue
            for line in text.splitlines():
                if not line.startswith("Exec="):
                    continue
                command = line[5:].strip()
                base = os.path.basename(command.split()[0]) if command else ""
                if base in KNOWN_MANAGERS:
                    found.setdefault(
                        base,
                        {
                            "id": base,
                            "name": KNOWN_MANAGERS[base],
                            "file": str(entry),
                            "scope": "usuario"
                            if directory == paths.autostart_dir()
                            else "sistema",
                        },
                    )
    return sorted(found.values(), key=lambda item: item["id"])


def detect() -> dict:
    """Devuelve {'processes': [...], 'autostart': [...], 'any': bool}."""
    processes = detect_processes()
    autostart = detect_autostart()
    return {
        "processes": processes,
        "autostart": autostart,
        "any": bool(processes or autostart),
    }


def summary_text(info: dict) -> str:
    names = sorted({item["name"] for item in info.get("processes", [])})
    if not names:
        return ""
    return ", ".join(names)
