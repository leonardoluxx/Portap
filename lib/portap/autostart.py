"""Autostart del demonio (ámbito de usuario, con respaldo del sistema).

Dos ficheros con el mismo nombre, según la especificación XDG:
  * /etc/xdg/autostart/portap-daemon.desktop  (lo instala el paquete .deb;
    arranca el demonio para todos los usuarios)
  * ~/.config/autostart/portap-daemon.desktop (lo usa la instalación de
    desarrollo y es el que "apaga" el autostart con Hidden=true, que tiene
    prioridad sobre el del sistema).

`autostart = true`  → si existe el del sistema no se escribe nada (lo hereda);
                      si no existe, se escribe el del usuario.
`autostart = false` → se escribe el del usuario con Hidden=true.
"""

from __future__ import annotations

from . import paths

SYSTEM_AUTOSTART = "/etc/xdg/autostart/portap-daemon.desktop"

TEMPLATE = """[Desktop Entry]
Type=Application
Name=Portap (demonio)
Comment=Historial del portapapeles para Cinnamon
Exec={exec_cmd}
Icon=portap
Terminal=false
NoDisplay=true
X-GNOME-Autostart-enabled={enabled}
{hidden}X-GNOME-Autostart-Delay=2
"""


def _exec_command() -> str:
    launcher = paths.launcher_path("portapd")
    return launcher or "portapd"


def system_autostart_present() -> bool:
    return paths.Path(SYSTEM_AUTOSTART).exists()


def is_enabled() -> bool:
    path = paths.autostart_file()
    if path.exists():
        content = path.read_text(encoding="utf-8", errors="replace")
        return "Hidden=true" not in content
    return system_autostart_present()


def set_enabled(enabled: bool) -> bool:
    path = paths.autostart_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    if enabled and system_autostart_present():
        # El del sistema ya hace el trabajo: se quita el del usuario.
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        return True
    content = TEMPLATE.format(
        exec_cmd=_exec_command(),
        enabled="true" if enabled else "false",
        hidden="" if enabled else "Hidden=true\n",
    )
    path.write_text(content, encoding="utf-8")
    return True
