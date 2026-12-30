"""Reglas puras del pegado automático (sin X11, testeables en cualquier sitio).

Separar estas decisiones de las llamadas a libX11/libXtst permite probar la
lógica (exclusiones, elección de modificador, fallback) sin sesión gráfica.
"""

from __future__ import annotations

from dataclasses import dataclass

# Ventanas donde Ctrl+V no pega (o hace otra cosa): en modo 'auto' se usa
# Ctrl+Shift+V. Se compara en minúsculas contra el WM_CLASS (instancia y clase).
TERMINAL_CLASSES = {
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
    "terminator",
}

PASTE_MODES = ("auto", "ctrl-v", "ctrl-shift-v")


@dataclass(frozen=True)
class TargetWindow:
    window_id: int = 0
    wm_class: str = ""
    title: str = ""
    pid: int = 0

    @property
    def valid(self) -> bool:
        return bool(self.window_id)


@dataclass(frozen=True)
class PastePlan:
    """Decisión final: si se pega y con qué modificador."""

    enabled: bool
    modifier: str | None = None
    reason: str = ""


def window_excluded(patterns: list[str], wm_class: str, title: str) -> bool:
    """True si la ventana coincide con alguno de los patrones (subcadena)."""
    haystack = f"{wm_class or ''}\n{title or ''}".lower()
    for pattern in patterns or []:
        needle = (pattern or "").strip().lower()
        if needle and needle in haystack:
            return True
    return False


def resolve_modifier(paste_mode: str, wm_class: str, terminals=None) -> str:
    """Devuelve 'ctrl-v' o 'ctrl-shift-v' según el ajuste y la ventana.

    `terminals` permite sustituir la lista de terminales conocidos (ajuste
    `paste-terminal-apps`); si es None se usa la lista por defecto.
    """
    mode = (paste_mode or "auto").strip()
    if mode in ("ctrl-v", "ctrl-shift-v"):
        return mode
    name = (wm_class or "").lower()
    # WM_CLASS llega como "instancia\0clase" y nuestro lector lo une con espacio:
    # se compara por partes sueltas.
    normalized = name.replace("\0", "\n").replace("\n", " ")
    parts = {part for part in normalized.split(" ") if part}
    known = TERMINAL_CLASSES if terminals is None else {
        str(t).strip().lower() for t in terminals if str(t).strip()
    }
    if parts & known:
        return "ctrl-shift-v"
    return "ctrl-v"


def plan_paste(
    settings: dict,
    target: TargetWindow | None,
    xtest_available: bool,
    own_window_id: int = 0,
) -> PastePlan:
    """Decide si hay que inyectar Ctrl+V y con qué modificador.

    Cualquier motivo por el que no se pueda pegar deja el fallback: el contenido
    ya está en el portapapeles y el usuario pulsa Ctrl+V a mano.
    """
    if not bool(settings.get("paste-auto", True)):
        return PastePlan(False, None, "desactivado")
    if not xtest_available:
        return PastePlan(False, None, "sin-XTEST")
    if target is None or not target.valid:
        return PastePlan(False, None, "sin-ventana-destino")
    if own_window_id and target.window_id == own_window_id:
        return PastePlan(False, None, "ventana-propia")
    if window_excluded(list(settings.get("exclude-windows") or []), target.wm_class, target.title):
        return PastePlan(False, None, "ventana-excluida")
    modifier = resolve_modifier(
        str(settings.get("paste-mode", "auto")),
        target.wm_class,
        settings.get("paste-terminal-apps"),
    )
    return PastePlan(True, modifier, "ok")
