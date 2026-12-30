#!/usr/bin/env python3
"""Genera data/org.portap.clipboard.gschema.xml a partir de portap.config.

Herramienta de desarrollo: mantiene el esquema GSettings sincronizado con
DEFAULTS/TYPES de lib/portap/config.py. Uso:

    python3 scripts/gen-gschema.py
    glib-compile-schemas --strict --dry-run data/

tests/test_settings_spec.py comprueba que el XML resultante cubre todas las
claves con el tipo correcto.
"""

from __future__ import annotations

import html
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))

from portap.config import DEFAULTS, TYPES  # noqa: E402

DESCR: dict[str, tuple[str, str]] = {
    "enabled": ("Activar el historial", "Si es false no se registra ninguna copia nueva."),
    "autostart": ("Iniciar con la sesión", "Arranca el servicio al iniciar sesión."),
    "shortcut": ("Atajo para abrir el panel", "Acelerador de Cinnamon, por ejemplo <Super>v. Vacío = sin atajo."),
    "shortcut-private": ("Atajo para el modo privado", "Acelerador de Cinnamon. Vacío = sin atajo."),
    "language": ("Idioma de la interfaz", "auto | es | en"),
    "show-tray-icon": ("Mostrar el icono en la bandeja del sistema", "Icono con menú rápido en la bandeja de Cinnamon."),
    "max-items": ("Número máximo de elementos", "0 = sin límite. Los fijados no cuentan."),
    "max-text-bytes": ("Tamaño máximo de texto", "Bytes. Los textos mayores se descartan."),
    "max-image-bytes": ("Tamaño máximo de imagen", "Bytes del PNG. Las imágenes mayores se descartan."),
    "thumbnail-px": ("Tamaño de la miniatura", "Lado mayor en píxeles."),
    "max-db-mb": ("Tamaño máximo del historial", "MiB totales (base de datos e imágenes). 0 = sin límite."),
    "duplicate-mode": ("Elementos duplicados", "move-top | discard | allow"),
    "sort-order": ("Orden de la lista", "recent | usage"),
    "max-age-days": ("Antigüedad máxima", "Días. 0 = sin límite."),
    "pinned-max": ("Número máximo de fijados", "0 = ilimitado."),
    "pinned-survive-clear": ("Conservar los fijados al vaciar", "Los fijados sobreviven a vaciar el historial y a la purga."),
    "pinned-sync-dir": ("Carpeta de sincronización de fijados", "Carpeta donde se guarda portap-pinned.json; si otra máquina actualiza el archivo, se importa."),
    "confirm-delete": ("Confirmar antes de borrar", "Pide confirmación al borrar un elemento o al vaciar el historial."),
    "private-on-lock": ("Modo privado al bloquear la pantalla", "Escucha org.cinnamon.ScreenSaver."),
    "private-auto-off-minutes": ("Desactivar el modo privado automáticamente", "Minutos tras los que se desactiva solo. 0 = nunca."),
    "clear-on-private": ("Vaciar lo no fijado al activar el modo privado", "Limpia el historial reciente al activar el modo privado."),
    "private-off-on-unlock": ("Desactivar el modo privado al desbloquear", "Solo si lo activó el bloqueo."),
    "exclude-secret-hint": ("Descartar secretos anunciados", "Respeta el átomo x-kde-passwordManagerHint."),
    "exclude-patterns": ("Patrones de texto excluidos", "Expresiones regulares de Python."),
    "exclude-windows": ("Ventanas excluidas", "Parte del nombre de clase o del título."),
    "privacy-profiles": ("Perfiles de privacidad", "JSON con los perfiles: nombre, ventanas y patrones excluidos y estado de modo privado."),
    "active-profile": ("Perfil de privacidad activo", "Id del perfil activo; vacío = ninguno."),
    "auto-clear-minutes": ("Vaciar tras inactividad", "Minutos sin copias antes de vaciar lo no fijado. 0 = nunca."),
    "theme": ("Tema", "system | light | dark"),
    "panel-width": ("Anchura del panel", "Píxeles."),
    "panel-height": ("Altura del panel", "Píxeles."),
    "panel-position": ("Posición en pantalla", "center | cursor | top-left | top-right | bottom-center"),
    "panel-monitor": ("Monitor", "auto | primary | índice (0, 1, 2…)"),
    "remember-position": ("Recordar la última posición", "Se activa al arrastrar el panel."),
    "panel-x": ("Coordenada X del panel", "Posición recordada."),
    "panel-y": ("Coordenada Y del panel", "Posición recordada."),
    "accent-color": ("Color de acento", "Vacío = color del tema; si no, #rrggbb."),
    "bg-color": ("Color de fondo", "Vacío = color del tema; si no, #rrggbb."),
    "bg-opacity": ("Opacidad del fondo", "Porcentaje 0-100."),
    "fg-color": ("Color del texto", "Vacío = color del tema; si no, #rrggbb."),
    "border-color": ("Color del borde", "Vacío = color del tema; si no, #rrggbb."),
    "border-width": ("Grosor del borde", "Píxeles 0-4."),
    "corner-radius": ("Radio de las esquinas", "Píxeles 0-28."),
    "shadow-intensity": ("Intensidad de la sombra", "Porcentaje 0-100."),
    "font-scale": ("Tamaño de letra", "Porcentaje 80-140."),
    "row-density": ("Densidad de las filas", "compact | normal | comfortable"),
    "row-spacing": ("Espacio entre filas", "Píxeles entre cada elemento de la lista (0-12)."),
    "row-radius": ("Radio de las filas", "Redondeo de las esquinas de cada elemento (0-16 px)."),
    "animation-type": ("Animación", "none | fade | scale"),
    "animation-duration": ("Duración de la animación", "Milisegundos 0-400."),
    "show-header": ("Mostrar la cabecera", "Búsqueda y botones."),
    "show-footer": ("Mostrar el pie con los atajos", "Barra inferior de ayuda."),
    "show-row-buttons": ("Mostrar los botones de fijar y borrar", "En cada fila."),
    "show-thumbnails": ("Mostrar miniaturas de imagen", "Miniatura en las entradas de imagen."),
    "show-item-numbers": ("Mostrar números 1–9", "Muestra insignias numéricas y permite pegar al instante con Alt+1..9."),
    "preview-lines": ("Líneas de vista previa", "1-5 líneas por fila."),
    "show-metadata": ("Mostrar los metadatos", "Tipo, tamaño, líneas y fecha."),
    "show-source": ("Mostrar la aplicación de origen", "Nombre de la aplicación desde la que se copió."),
    "timestamp-format": ("Formato de fecha y hora", "relative | clock | date"),
    "paste-auto": ("Pegar automáticamente al seleccionar", "Comprueba el portapapeles y envía la combinación de pegado."),
    "paste-mode": ("Combinación de pegado", "auto | ctrl-v | ctrl-shift-v"),
    "paste-delay-ms": ("Retardo del pegado automático", "Milisegundos de espera antes de inyectar la combinación (0-500)."),
    "paste-terminal-apps": ("Aplicaciones de terminal", "Clases de ventana (WM_CLASS) donde el modo automático usa Ctrl+Shift+V."),
    "close-on-select": ("Cerrar el panel al seleccionar", "Si es false, el panel sigue abierto."),
    "close-on-focus-out": ("Cerrar el panel al perder el foco", "Se oculta al hacer clic fuera."),
    "single-click-paste": ("Pegar con un solo clic", "Si se desactiva, se pega con doble clic para facilitar arrastrar y soltar."),
    "remember-search": ("Recordar la última búsqueda", "Reutiliza la búsqueda al reabrir."),
    "focus-on-open": ("Foco al abrir el panel", "search | first-row | list"),
    "diagnostics-log": ("Registro de diagnóstico", "Escribe el registro del servicio en ~/.cache/portap/daemon.log."),
}


def gvariant_default(value, gtype: str) -> str:
    if gtype == "b":
        return "true" if value else "false"
    if gtype in ("u", "i"):
        return str(int(value))
    if gtype == "s":
        return "'" + str(value).replace("'", "\\'") + "'"
    if gtype == "as":
        return "[" + ", ".join("'" + str(v).replace("'", "\\'") + "'" for v in value) + "]"
    raise ValueError(gtype)


def build() -> str:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<schemalist gettext-domain="portap">',
        '  <schema id="org.portap.clipboard" path="/org/portap/clipboard/">',
    ]
    for key, default in DEFAULTS.items():
        gtype = TYPES[key]
        summary, description = DESCR.get(key, (key, ""))
        lines += [
            f'    <key name="{key}" type="{gtype}">',
            f'      <default>{html.escape(gvariant_default(default, gtype))}</default>',
            f'      <summary>{html.escape(summary)}</summary>',
            f'      <description>{html.escape(description)}</description>',
            "    </key>",
        ]
    lines += ["  </schema>", "</schemalist>", ""]
    return "\n".join(lines)


def main() -> int:
    target = ROOT / "data" / "org.portap.clipboard.gschema.xml"
    target.write_text(build(), encoding="utf-8")
    print(f"escrito {target} ({len(DEFAULTS)} claves)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
