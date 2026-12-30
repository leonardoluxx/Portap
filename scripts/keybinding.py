#!/usr/bin/env python3
"""Atajos de Cinnamon de Portap (interfaz de línea de órdenes de desarrollo).

Delega en `portapctl`:
    keybinding.py status      estado en GSettings y en Cinnamon
    keybinding.py install     aplica atajos, autostart y migración (setup)
    keybinding.py uninstall   quita los atajos de Cinnamon
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))

from portap import cli  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    command = argv[0] if argv else "status"
    mapping = {
        "install": ["setup"],
        "uninstall": ["remove-shortcuts"],
        "status": ["shortcuts"],
    }
    if command in mapping:
        return cli.main(mapping[command] + argv[1:])
    return cli.main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
