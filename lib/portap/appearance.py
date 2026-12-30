"""CSS dinámico a partir de los ajustes de Apariencia.

El CSS base (style.css) usa los colores del tema. Aquí se generan solo los
bloques que el usuario haya personalizado (colores, radio, borde, sombra,
tipografía, densidad de filas) para superponerlos al base.
"""

from __future__ import annotations

import re
from pathlib import Path

_HEX_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")

# Paleta de acentos ofrecida en Ajustes (etiqueta -> #rrggbb).
ACCENT_PALETTE: list[tuple[str, str]] = [
    ("Mint", "#8dd35f"),
    ("Verde azulado", "#4fc1a8"),
    ("Azul", "#5294e2"),
    ("Aguamarina", "#4fc1e9"),
    ("Naranja", "#ffa726"),
    ("Rojo", "#ef5350"),
    ("Rosa", "#ec407a"),
    ("Púrpura", "#ab47bc"),
    ("Gris", "#9aa0a6"),
]

ROW_PADDING = {
    "compact": "4px 10px",
    "normal": "7px 10px",
    "comfortable": "11px 10px",
}

# Preajustes de estilo de un clic para Ajustes → Apariencia.
STYLE_PRESETS: list[tuple[str, str, dict[str, object]]] = [
    (
        "system",
        "Sistema",
        {
            "theme": "system",
            "accent-color": "",
            "bg-color": "",
            "fg-color": "",
            "border-color": "",
            "bg-opacity": 100,
            "border-width": 1,
            "corner-radius": 12,
            "shadow-intensity": 60,
            "row-density": "normal",
            "row-spacing": 0,
            "row-radius": 0,
        },
    ),
    (
        "mint-cards",
        "Tarjetas Mint",
        {
            "theme": "dark",
            "accent-color": "#8dd35f",
            "bg-color": "#1e2220",
            "fg-color": "#e8eeea",
            "border-color": "#343d37",
            "bg-opacity": 96,
            "border-width": 1,
            "corner-radius": 16,
            "shadow-intensity": 75,
            "row-density": "normal",
            "row-spacing": 5,
            "row-radius": 10,
        },
    ),
    (
        "frosted-blue",
        "Cristal azul",
        {
            "theme": "dark",
            "accent-color": "#5294e2",
            "bg-color": "#171c26",
            "fg-color": "#e6edf7",
            "border-color": "#30405a",
            "bg-opacity": 88,
            "border-width": 1,
            "corner-radius": 18,
            "shadow-intensity": 80,
            "row-density": "comfortable",
            "row-spacing": 6,
            "row-radius": 12,
        },
    ),
    (
        "clean-light",
        "Claro minimal",
        {
            "theme": "light",
            "accent-color": "#4fc1a8",
            "bg-color": "#f8f9fa",
            "fg-color": "#1e2428",
            "border-color": "#d5dce0",
            "bg-opacity": 100,
            "border-width": 1,
            "corner-radius": 14,
            "shadow-intensity": 40,
            "row-density": "normal",
            "row-spacing": 4,
            "row-radius": 9,
        },
    ),
    (
        "compact-pro",
        "Compacto",
        {
            "theme": "dark",
            "accent-color": "#ffa726",
            "bg-color": "#1c1d1f",
            "fg-color": "#eceef0",
            "border-color": "#35373c",
            "bg-opacity": 100,
            "border-width": 1,
            "corner-radius": 8,
            "shadow-intensity": 50,
            "row-density": "compact",
            "row-spacing": 2,
            "row-radius": 6,
        },
    ),
]


def normalize_hex(value: str) -> str:
    """Devuelve '#rrggbb' o '' si el valor no es un color válido."""
    text = (value or "").strip()
    match = _HEX_RE.match(text)
    if not match:
        return ""
    return "#" + match.group(1).lower()


def hex_to_rgb(value: str) -> tuple[int, int, int] | None:
    normalized = normalize_hex(value)
    if not normalized:
        return None
    body = normalized[1:]
    return int(body[0:2], 16), int(body[2:4], 16), int(body[4:6], 16)


def rgba(value: str, alpha: float) -> str:
    rgb = hex_to_rgb(value)
    if rgb is None:
        return value
    alpha = max(0.0, min(1.0, float(alpha)))
    return f"rgba({rgb[0]}, {rgb[1]}, {rgb[2]}, {alpha:.2f})"


def contrast_color(value: str) -> str:
    """Blanco o negro según la luminancia del color de fondo."""
    rgb = hex_to_rgb(value)
    if rgb is None:
        return "#ffffff"
    r, g, b = (channel / 255.0 for channel in rgb)
    luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return "#101010" if luminance > 0.55 else "#ffffff"


def base_css() -> str:
    path = Path(__file__).resolve().parent / "style.css"
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def build_panel_css(settings: dict) -> str:
    """CSS completo del panel: base + personalización del usuario."""
    parts: list[str] = []

    radius = max(0, min(28, int(settings.get("corner-radius", 12))))
    border_width = max(0, min(4, int(settings.get("border-width", 1))))
    shadow = max(0, min(100, int(settings.get("shadow-intensity", 60))))
    bg = normalize_hex(str(settings.get("bg-color", "")))
    fg = normalize_hex(str(settings.get("fg-color", "")))
    accent = normalize_hex(str(settings.get("accent-color", "")))
    border = normalize_hex(str(settings.get("border-color", "")))
    opacity = max(0, min(100, int(settings.get("bg-opacity", 100)))) / 100.0
    font_scale = max(80, min(140, int(settings.get("font-scale", 100))))
    density = str(settings.get("row-density", "normal"))
    row_spacing = max(0, min(12, int(settings.get("row-spacing", 0))))
    row_radius = max(0, min(16, int(settings.get("row-radius", 0))))

    surface = [f"border-radius: {radius}px;"]
    surface.append(f"border-width: {border_width}px;")
    surface.append("border-style: solid;" if border_width > 0 else "border-style: none;")
    if border:
        surface.append(f"border-color: {border};")
    if bg:
        surface.append(f"background-color: {rgba(bg, opacity)};")
    elif opacity < 1.0:
        surface.append(f"background-color: alpha(@theme_bg_color, {opacity:.2f});")
    if shadow > 0:
        blur = round(shadow * 0.32)
        offset = max(2, round(shadow * 0.12))
        alpha = round(shadow / 100.0 * 0.45, 2)
        surface.append(f"box-shadow: 0 {offset}px {blur}px rgba(0, 0, 0, {alpha});")
    else:
        surface.append("box-shadow: none;")
    parts.append(".portap-surface { " + " ".join(surface) + " }")

    if fg:
        parts.append(
            f"window.portap-panel {{ color: {fg}; }}\n"
            f".portap-meta, .portap-footer, .portap-kind-icon {{ color: {fg}; }}"
        )
    if accent:
        parts.append(
            f".portap-list row:selected {{ background-color: {accent}; "
            f"color: {contrast_color(accent)}; }}\n"
            f".portap-icon-button.portap-active {{ background-color: {accent}; "
            f"color: {contrast_color(accent)}; }}"
        )
    if density in ROW_PADDING:
        parts.append(
            f".portap-list row {{ padding: {ROW_PADDING[density]}; }}\n"
            f".portap-list row.portap-section-row {{ padding: 4px 10px 3px 10px; }}"
        )
    if row_spacing > 0 or row_radius > 0:
        row_style = [f"border-radius: {row_radius}px;"]
        if row_spacing > 0:
            side = max(4, min(12, row_spacing + 4))
            half = max(1, row_spacing // 2)
            row_style.append(f"margin: {half}px {side}px;")
            row_style.append("border-bottom: 1px solid alpha(@borders, 0.35);")
            row_style.append("border: 1px solid alpha(@borders, 0.32);")
        parts.append(".portap-list row { " + " ".join(row_style) + " }")
        parts.append(
            ".portap-list row.portap-section-row { "
            "margin: 2px 0 0 0; border-radius: 0; border: none; "
            "border-bottom: 1px solid alpha(@borders, 0.35); }"
        )
    if font_scale != 100:
        parts.append(f"window.portap-panel {{ font-size: {font_scale}%; }}")
    parts.append(
        f".portap-header {{ border-top-left-radius: {radius}px; "
        f"border-top-right-radius: {radius}px; }}"
    )
    parts.append(
        f".portap-list, .portap-footer {{ border-bottom-left-radius: {radius}px; "
        f"border-bottom-right-radius: {radius}px; }}"
    )
    return base_css() + "\n/* --- personalización --- */\n" + "\n".join(parts) + "\n"


def build_settings_css(settings: dict) -> str:
    """CSS de la ventana de ajustes (base + tamaño de letra opcional)."""
    extra = []
    font_scale = max(80, min(140, int(settings.get("font-scale", 100))))
    if font_scale != 100:
        extra.append(f"window.portap-settings {{ font-size: {font_scale}%; }}")
    return base_css() + "\n" + "\n".join(extra) + "\n"
