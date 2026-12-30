"""Comprobador opcional de actualizaciones (vía GitHub Releases).

Solo hace peticiones de red cuando el usuario pulsa explícitamente «Buscar
actualizaciones» en Ajustes → Acerca de (o ejecuta ``portapctl check-update``).
No hay comprobaciones automáticas ni telemetría.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from . import __version__

REPO_SLUG = "leonardoluxx/Portap"
LATEST_API_URL = f"https://api.github.com/repos/{REPO_SLUG}/releases/latest"
RELEASES_PAGE_URL = f"https://github.com/{REPO_SLUG}/releases"
ALLOWED_HOSTS = (
    "github.com",
    "api.github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
)
MAX_DEB_BYTES = 50 * 1024 * 1024
REQUEST_TIMEOUT = 6

_VER_RE = re.compile(r"^\s*v?(\d+(?:\.\d+)*)")


@dataclass(frozen=True)
class UpdateResult:
    status: str  # 'up-to-date' | 'update-available' | 'no-release' | 'rate-limited' | 'error'
    current_version: str
    latest_version: str = ""
    release_url: str = RELEASES_PAGE_URL
    deb_url: str = ""
    deb_name: str = ""
    deb_sha256: str = ""
    notes: str = ""
    message: str = ""


def parse_version(text: str) -> tuple[int, ...]:
    """Convierte 'v1.2.3' o '1.2.3-rc1' en (1, 2, 3)."""
    match = _VER_RE.match(str(text or ""))
    if not match:
        return (0,)
    return tuple(int(part) for part in match.group(1).split("."))


def is_newer(latest: str, current: str) -> bool:
    """True si ``latest`` es estrictamente mayor que ``current``."""
    a = list(parse_version(latest))
    b = list(parse_version(current))
    size = max(len(a), len(b))
    a += [0] * (size - len(a))
    b += [0] * (size - len(b))
    return tuple(a) > tuple(b)


def _is_trusted_url(url: str) -> bool:
    clean = (url or "").strip()
    if not clean or any(ch in clean for ch in ("\r", "\n", "\x00")):
        return False
    try:
        parsed = urlsplit(clean)
    except ValueError:
        return False
    host = (parsed.hostname or "").lower()
    return parsed.scheme.lower() == "https" and host in ALLOWED_HOSTS


def _extract_deb_asset(release: dict) -> tuple[str, str, str]:
    """Devuelve (url, nombre, sha256) del primer activo .deb válido."""
    for asset in release.get("assets") or []:
        if not isinstance(asset, dict):
            continue
        name = str(asset.get("name") or "")
        url = str(asset.get("browser_download_url") or "")
        if (
            name.startswith("portap_")
            and name.endswith(".deb")
            and _is_trusted_url(url)
        ):
            digest = ""
            raw_digest = str(asset.get("digest") or "")
            if raw_digest.lower().startswith("sha256:"):
                candidate = raw_digest.split(":", 1)[1].strip().lower()
                if re.fullmatch(r"[0-9a-f]{64}", candidate):
                    digest = candidate
            return url, name, digest
    return "", "", ""


def check_for_updates(
    current_version: str = __version__,
    api_url: str = LATEST_API_URL,
    timeout: int = REQUEST_TIMEOUT,
) -> UpdateResult:
    """Consulta la última versión en GitHub Releases (solo bajo demanda)."""
    if not _is_trusted_url(api_url):
        return UpdateResult(
            status="error",
            current_version=current_version,
            message="URL de comprobación no válida.",
        )
    req = urllib.request.Request(
        api_url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"Portap/{current_version}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read(2 * 1024 * 1024).decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return UpdateResult(
                status="no-release",
                current_version=current_version,
                message="Aún no hay versiones publicadas o el repositorio es privado.",
            )
        if exc.code in (403, 429):
            return UpdateResult(
                status="rate-limited",
                current_version=current_version,
                message="Límite de consultas de GitHub alcanzado. Inténtalo más tarde.",
            )
        return UpdateResult(
            status="error",
            current_version=current_version,
            message=f"El servidor respondió con un error ({exc.code}).",
        )
    except (urllib.error.URLError, TimeoutError, OSError):
        return UpdateResult(
            status="error",
            current_version=current_version,
            message="No se pudo conectar para buscar actualizaciones.",
        )
    except ValueError:
        return UpdateResult(
            status="error",
            current_version=current_version,
            message="Respuesta inválida del servidor de actualizaciones.",
        )

    if not isinstance(data, dict):
        return UpdateResult(
            status="error",
            current_version=current_version,
            message="Respuesta inválida del servidor de actualizaciones.",
        )

    tag = str(data.get("tag_name") or "").strip()
    latest = tag.lstrip("vV")
    html_url = str(data.get("html_url") or "")
    if not _is_trusted_url(html_url):
        html_url = RELEASES_PAGE_URL
    body = str(data.get("body") or "").strip()
    notes = body[:600] + ("…" if len(body) > 600 else "")
    deb_url, deb_name, deb_sha256 = _extract_deb_asset(data)

    if not latest:
        return UpdateResult(
            status="no-release",
            current_version=current_version,
            release_url=html_url,
            message="Aún no hay versiones publicadas o el repositorio es privado.",
        )
    if is_newer(latest, current_version):
        return UpdateResult(
            status="update-available",
            current_version=current_version,
            latest_version=latest,
            release_url=html_url,
            deb_url=deb_url,
            deb_name=deb_name,
            deb_sha256=deb_sha256,
            notes=notes,
            message=f"Hay una nueva versión disponible: {latest} (tienes {current_version}).",
        )
    return UpdateResult(
        status="up-to-date",
        current_version=current_version,
        latest_version=latest,
        release_url=html_url,
        message=f"Ya tienes la última versión ({current_version}).",
    )


def download_and_verify_deb(
    deb_url: str,
    deb_name: str,
    expected_sha256: str = "",
    timeout: int = 30,
) -> tuple[Path, Path]:
    """Descarga un .deb confiable en un temporal privado y lo valida.

    Devuelve ``(tmp_dir, deb_path)``. Lanza ``RuntimeError`` con mensaje claro
    si falla la URL, la descarga, la suma SHA-256 o ``dpkg-deb --info``.
    """
    if not _is_trusted_url(deb_url):
        raise RuntimeError("La URL de descarga no pertenece a GitHub.")
    safe_name = Path(deb_name or "portap-update.deb").name
    if not safe_name.endswith(".deb"):
        raise RuntimeError("El archivo de actualización no es un paquete .deb.")

    tmp_dir = Path(tempfile.mkdtemp(prefix="portap-update-"))
    dest = tmp_dir / safe_name
    try:
        req = urllib.request.Request(
            deb_url, headers={"User-Agent": f"Portap/{__version__}"}
        )
        hasher = hashlib.sha256()
        total = 0
        with urllib.request.urlopen(req, timeout=timeout) as resp, dest.open(
            "wb"
        ) as out:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_DEB_BYTES:
                    raise RuntimeError("El paquete supera el tamaño máximo permitido.")
                out.write(chunk)
                hasher.update(chunk)
        if expected_sha256 and hasher.hexdigest().lower() != expected_sha256.lower():
            raise RuntimeError(
                "La verificación SHA-256 del paquete descargado falló."
            )
        if shutil.which("dpkg-deb"):
            check = subprocess.run(
                ["dpkg-deb", "--info", str(dest)],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if check.returncode != 0 or "Package: portap" not in check.stdout:
                raise RuntimeError("El archivo descargado no es un paquete Portap válido.")
        return tmp_dir, dest
    except BaseException:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise


def install_deb(deb_path: Path) -> tuple[bool, str]:
    """Instala el paquete .deb usando pkexec + apt (requiere permiso del usuario)."""
    pkexec = shutil.which("pkexec")
    apt = shutil.which("apt")
    if not pkexec or not apt:
        return False, "No se encontró pkexec/apt. Abre el enlace para instalarlo manualmente."
    try:
        result = subprocess.run(
            [pkexec, apt, "install", "-y", str(deb_path)],
            capture_output=True,
            text=True,
            timeout=180,
        )
    except subprocess.TimeoutExpired:
        return False, "La instalación tardó demasiado y se canceló."
    except OSError as exc:
        return False, f"No se pudo lanzar el instalador: {exc}"
    if result.returncode == 0:
        return True, "Actualización instalada. Reinicia Portap para usar la nueva versión."
    if result.returncode in (126, 127):
        return False, "Instalación cancelada por el usuario."
    detail = (result.stderr or result.stdout or "").strip().splitlines()
    return False, detail[-1] if detail else f"apt terminó con código {result.returncode}."
