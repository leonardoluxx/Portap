"""Perfiles de privacidad.

Un perfil agrupa exclusiones propias (ventanas y patrones) y un estado de modo
privado. Se guardan en la clave GSettings `privacy-profiles` como JSON y el
perfil activo en `active-profile`.

- `Config.exclude_patterns()` / `exclude_windows()` ya suman las listas del
  perfil activo a las globales, así que el monitor las aplica sin cambios.
- Al activar un perfil, el servicio ajusta el modo privado al del perfil.
- `active-profile` vacío = sin perfil (solo las exclusiones globales).
"""

from __future__ import annotations

import json
import uuid

FIELDS = ("exclude-windows", "exclude-patterns")


def _clean_list(values) -> list[str]:
    if isinstance(values, str):
        values = values.splitlines()
    result: list[str] = []
    for value in values or []:
        text = str(value).strip()
        if text and text not in result:
            result.append(text)
    return result


def normalize(entry: dict, fallback_name: str = "Perfil") -> dict | None:
    if not isinstance(entry, dict):
        return None
    name = str(entry.get("name") or "").strip() or fallback_name
    return {
        "id": str(entry.get("id") or uuid.uuid4().hex[:8]),
        "name": name,
        "exclude-windows": _clean_list(entry.get("exclude-windows")),
        "exclude-patterns": _clean_list(entry.get("exclude-patterns")),
        "private-mode": bool(entry.get("private-mode")),
    }


def load_profiles(config) -> list[dict]:
    raw = str(config.get("privacy-profiles") or "").strip()
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except ValueError:
        return []
    profiles = []
    for entry in data if isinstance(data, list) else []:
        profile = normalize(entry)
        if profile is not None:
            profiles.append(profile)
    return profiles


def save_profiles(config, profiles: list[dict]) -> None:
    config.set(
        "privacy-profiles",
        json.dumps([normalize(p) for p in profiles if p], ensure_ascii=False),
    )
    active = str(config.get("active-profile") or "")
    if active and not any(p["id"] == active for p in profiles):
        config.set("active-profile", "")


def new_profile(
    name: str,
    exclude_windows=None,
    exclude_patterns=None,
    private_mode: bool = False,
) -> dict:
    return normalize(
        {
            "id": uuid.uuid4().hex[:8],
            "name": name,
            "exclude-windows": exclude_windows or [],
            "exclude-patterns": exclude_patterns or [],
            "private-mode": private_mode,
        }
    )


def find_profile(profiles: list[dict], key: str) -> dict | None:
    """Busca por id o por nombre (sin distinguir mayúsculas)."""
    needle = (key or "").strip().lower()
    if not needle:
        return None
    for profile in profiles:
        if profile["id"].lower() == needle or profile["name"].lower() == needle:
            return profile
    return None


def active_profile(config, profiles: list[dict] | None = None) -> dict | None:
    profiles = load_profiles(config) if profiles is None else profiles
    active_id = str(config.get("active-profile") or "")
    if not active_id:
        return None
    return find_profile(profiles, active_id)


def activate(config, key: str) -> dict | None:
    """Activa un perfil por id/nombre, o ninguno con "" / "off"."""
    clean = (key or "").strip()
    if not clean or clean.lower() in ("off", "ninguno", "none"):
        config.set("active-profile", "")
        return None
    profile = find_profile(load_profiles(config), clean)
    if profile is None:
        return None
    config.set("active-profile", profile["id"])
    return profile


def effective_lists(
    profiles: list[dict], active_id: str, base_windows, base_patterns
) -> tuple[list[str], list[str]]:
    """Suma las exclusiones del perfil activo a las globales (sin duplicados)."""
    windows = _clean_list(base_windows)
    patterns = _clean_list(base_patterns)
    if active_id:
        profile = find_profile(profiles, active_id)
        if profile is not None:
            for item in profile["exclude-windows"]:
                if item not in windows:
                    windows.append(item)
            for item in profile["exclude-patterns"]:
                if item not in patterns:
                    patterns.append(item)
    return windows, patterns
