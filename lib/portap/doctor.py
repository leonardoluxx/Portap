"""Diagnóstico de Portap (`portapctl doctor`).

Comprueba el entorno y el estado de la instalación y devuelve una lista de
comprobaciones con nivel ``ok``, ``warn`` o ``fail``. No modifica nada.
"""

from __future__ import annotations

import os
import shutil

from . import __version__, autostart, conflicts, keybindings, paths, profiles, x11


def _check(check_id: str, label: str, level: str, detail: str) -> dict:
    return {"id": check_id, "label": label, "level": level, "detail": detail}


def run_checks(config=None, client=None, env=None) -> list[dict]:
    env = dict(os.environ if env is None else env)
    results: list[dict] = []

    session = (env.get("XDG_SESSION_TYPE") or "").lower()
    display = env.get("DISPLAY")
    if session == "wayland" or (not display and env.get("WAYLAND_DISPLAY")):
        results.append(
            _check(
                "session",
                "Sesión gráfica",
                "warn",
                "Wayland: el pegado automático y la ventana activa no funcionan "
                "igual; Portap solo copiará al portapapeles.",
            )
        )
    elif display:
        results.append(_check("session", "Sesión gráfica", "ok", f"X11 ({display})"))
    else:
        results.append(
            _check("session", "Sesión gráfica", "fail", "Sin DISPLAY: no hay X11")
        )

    inst = x11.instance()
    results.append(
        _check(
            "libx11",
            "libX11",
            "ok" if inst.ok else "fail",
            "disponible" if inst.ok else "no se pudo abrir la conexión X11",
        )
    )
    results.append(
        _check(
            "xtest",
            "Extensión XTEST",
            "ok" if inst.xtest else "warn",
            "disponible (pegado automático)" if inst.xtest else "no disponible: solo copiará",
        )
    )

    if config is not None:
        backend = config.backend
        results.append(
            _check(
                "schema",
                "Esquema GSettings",
                "ok" if backend == "gsettings" else "warn",
                "org.portap.clipboard"
                if backend == "gsettings"
                else f"no instalado; usando {config.path_backend()}",
            )
        )

    if client is not None:
        if client.ping():
            try:
                status = client.status()
            except Exception as exc:
                status = {}
                results.append(
                    _check("daemon", "Servicio", "warn", f"responde con errores: {exc!r}")
                )
            else:
                results.append(
                    _check(
                        "daemon",
                        "Servicio",
                        "ok",
                        f"en ejecución (versión {status.get('version', '?')}, "
                        f"{status.get('count', 0)} elementos)",
                    )
                )
            conflicts_info = (status or {}).get("conflicts") or {}
        else:
            results.append(
                _check(
                    "daemon",
                    "Servicio",
                    "fail",
                    "no responde en el bus de sesión (ejecuta «portapd» o «portap setup»)",
                )
            )
            conflicts_info = conflicts.detect()
        if conflicts_info.get("any"):
            names = sorted(
                {i.get("name", i.get("id", "")) for i in conflicts_info.get("processes", [])}
            )
            idle = sorted(
                {i.get("name", i.get("id", "")) for i in conflicts_info.get("autostart", [])}
            )
            detail = ", ".join(filter(None, [", ".join(names), ", ".join(idle)]))
            results.append(
                _check(
                    "conflicts",
                    "Otros gestores de portapapeles",
                    "warn",
                    f"detectados: {detail or 'sí'}",
                )
            )
        else:
            results.append(
                _check("conflicts", "Otros gestores de portapapeles", "ok", "ninguno")
            )

    if keybindings.available():
        binding = keybindings.get_binding("panel")
        results.append(
            _check(
                "shortcut",
                "Atajo del panel",
                "ok" if binding else "warn",
                keybindings.accel_to_human(binding) if binding else "sin atajo registrado",
            )
        )
    else:
        results.append(
            _check(
                "shortcut",
                "Atajo del panel",
                "warn",
                "esquemas de Cinnamon no disponibles (no es Cinnamon)",
            )
        )

    results.append(
        _check(
            "autostart",
            "Inicio automático",
            "ok" if autostart.is_enabled() else "warn",
            "activado" if autostart.is_enabled() else "desactivado",
        )
    )

    try:
        from .tray import TrayIcon

        tray_ok = TrayIcon.available()
    except Exception:
        tray_ok = False
    results.append(
        _check(
            "tray",
            "Bandeja del sistema",
            "ok" if tray_ok else "warn",
            "disponible" if tray_ok else "sin Gtk.StatusIcon (icono no disponible)",
        )
    )

    have_xclip = bool(shutil.which("xclip"))
    results.append(
        _check(
            "xclip",
            "xclip (opcional)",
            "ok" if have_xclip else "warn",
            "instalado" if have_xclip else "no instalado (solo útil para pruebas)",
        )
    )

    if config is not None:
        try:
            active = profiles.active_profile(config)
        except Exception:
            active = None
        results.append(
            _check(
                "profile",
                "Perfil de privacidad",
                "ok",
                active["name"] if active else "ninguno",
            )
        )

    results.append(
        _check("version", "Versión", "ok", f"Portap {__version__} · datos en {paths.data_dir()}")
    )

    data_root = paths.data_dir()
    enc_db = data_root / "clipboard.db.enc"
    legacy_db = data_root / "clipboard.db"
    if legacy_db.exists():
        results.append(
            _check(
                "encryption",
                "Cifrado del almacenamiento",
                "warn",
                "existe clipboard.db en texto plano; reinicia portapd para migrar a AES-256-GCM",
            )
        )
    elif enc_db.exists():
        mode = enc_db.stat().st_mode & 0o777
        backend_detail = ""
        if client is not None and client.ping():
            try:
                st = client.status()
                kb = st.get("key_backend", "")
                if kb == "libsecret":
                    backend_detail = " (llavero del sistema)"
                elif kb == "keyfile":
                    backend_detail = " (clave local 0600)"
            except Exception:
                pass
        if mode & 0o077:
            results.append(
                _check(
                    "encryption",
                    "Cifrado del almacenamiento",
                    "warn",
                    f"AES-256-GCM{backend_detail}, pero permisos amplios en clipboard.db.enc ({oct(mode)})",
                )
            )
        else:
            results.append(
                _check(
                    "encryption",
                    "Cifrado del almacenamiento",
                    "ok",
                    f"AES-256-GCM{backend_detail} · permisos 0600",
                )
            )
    else:
        results.append(
            _check(
                "encryption",
                "Cifrado del almacenamiento",
                "ok",
                "AES-256-GCM listo (aún sin base de datos creada)",
            )
        )
    return results


def format_report(results: list[dict]) -> str:
    symbols = {"ok": "[ OK ]", "warn": "[AVISO]", "fail": "[FALLO]"}
    lines = []
    for item in results:
        lines.append(
            f"{symbols.get(item['level'], '[?]')} {item['label']}: {item['detail']}"
        )
    problems = sum(1 for item in results if item["level"] != "ok")
    lines.append("")
    lines.append(
        "Todo correcto." if problems == 0 else f"{problems} punto(s) a revisar."
    )
    return "\n".join(lines)
