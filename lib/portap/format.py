"""Utilidades de formato compartidas por panel, Ajustes y CLI."""

from __future__ import annotations


def human_size(n: int) -> str:
    """Tamaño legible: 812 B, 1.2 KiB, 3.4 MiB…"""
    value = float(n or 0)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if value < 1024 or unit == "GiB":
            return f"{int(value)} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{n} B"
