"""Cifrado autenticado y gestión de claves para el almacenamiento de Portap.

Diseño criptográfico (sin algoritmos caseros):
  * Cifrado autenticado **AES-256-GCM** (vía ``cryptography`` / OpenSSL).
  * Nonce aleatorio de 96 bits (``os.urandom(12)``) en cada operación.
  * Datos asociados (AAD) ligados al dominio y al UUID del elemento para
    impedir intercambios o manipulaciones entre ficheros/filas.
  * Jerarquía de subclaves derivadas con **HKDF-SHA256** a partir de una única
    clave maestra aleatoria de 256 bits (DEK):
      - ``db``    → base de datos SQLite completa (``clipboard.db.enc``)
      - ``image`` → imágenes originales (``images/<uuid>.enc``)
      - ``thumb`` → miniaturas (``thumbnails/<uuid>.enc``)
      - ``hmac``  → hashes HMAC-SHA256 de deduplicación dentro de la BD
  * Almacenamiento de la clave maestra (``KeyManager``):
      1. ``libsecret`` (llavero del sistema, GNOME Keyring en Cinnamon): se
         desbloquea automáticamente con la sesión. Si alguien copia
         ``~/.local/share/portap/``, no obtiene la clave.
      2. ``keyfile`` (respaldo local ``0600``): cuando ``libsecret`` no está
         disponible o se usa un directorio de datos aislado (``PORTAP_DATA_DIR``).
  * Copias de exportación cifradas con contraseña mediante **Scrypt**
    (N=2^15, r=8, p=1) + **AES-256-GCM**.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import tempfile
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MAGIC_HEADER = b"PTPE1\x00"
NONCE_SIZE = 12
KEY_SIZE = 32
SALT_SIZE = 16

SCRYPT_N = 1 << 15
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_MAX_N = 1 << 19  # techo al descifrar para evitar DoS por memoria

BACKUP_FORMAT = "portap-encrypted"
BACKUP_VERSION = 1
BACKUP_AAD = b"portap:export:v1"

SECRET_SCHEMA_NAME = "org.portap.EncryptionKey"
SECRET_LABEL = "Portap clipboard storage key"
SECRET_ATTRS = {
    "app": "portap",
    "purpose": "storage-master-key",
    "version": "1",
}

_UUID_RE = re.compile(r"^[0-9a-f]{32}$")
_KEYFILE_NAME = "storage.key"
_SUBKEY_DOMAINS = {
    "db": b"portap:subkey:db:v1",
    "image": b"portap:subkey:image:v1",
    "thumb": b"portap:subkey:thumb:v1",
    "hmac": b"portap:subkey:hmac:v1",
}


class CryptoError(RuntimeError):
    """Error criptográfico base."""


class DecryptionError(CryptoError):
    """No se pudo descifrar o la autenticación GCM falló."""


class KeyStoreError(CryptoError):
    """No se pudo leer ni guardar la clave maestra."""


def is_valid_uuid(uid: str) -> bool:
    """True si ``uid`` es un UUID hexadecimal de 32 caracteres."""
    return isinstance(uid, str) and bool(_UUID_RE.match(uid))


def _hkdf_derive(master_key: bytes, info: bytes) -> bytes:
    return HKDF(
        algorithm=hashes.SHA256(),
        length=KEY_SIZE,
        salt=b"portap:hkdf-salt:v1",
        info=info,
    ).derive(master_key)


def secure_mkdir(path: Path, mode: int = 0o700) -> Path:
    """Crea un directorio (si no existe) y asegura permisos privados."""
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    try:
        path.chmod(mode)
    except OSError:
        pass
    return path


def atomic_write(path: Path, data: bytes, mode: int = 0o600) -> None:
    """Escribe ``data`` en ``path`` de forma atómica y segura frente a symlinks.

    Crea un temporal exclusivo (``O_EXCL``) en el mismo directorio con permisos
    ``mode``, sincroniza a disco y sustituye el destino con ``os.replace``.
    """
    path = Path(path)
    if path.is_symlink():
        raise OSError(f"el destino es un enlace simbólico: {path}")
    secure_mkdir(path.parent, 0o700)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
    )
    tmp_path = Path(tmp_name)
    try:
        try:
            os.fchmod(fd, mode)
        except OSError:
            pass
        view = memoryview(data)
        written = 0
        while written < len(view):
            written += os.write(fd, view[written:])
        os.fsync(fd)
        os.close(fd)
        fd = -1
        os.replace(tmp_path, path)
        try:
            os.chmod(path, mode)
        except OSError:
            pass
        # Fsync del directorio para garantizar persistencia del renombre
        try:
            dir_fd = os.open(str(path.parent), os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except OSError:
            pass
    except BaseException:
        if fd >= 0:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise


def atomic_write_text(path: Path, text: str, mode: int = 0o600) -> None:
    atomic_write(path, text.encode("utf-8"), mode=mode)


def secure_unlink(path: Path) -> None:
    """Sobrescribe con bytes aleatorios (mejor esfuerzo) antes de borrar."""
    path = Path(path)
    if not path.exists() and not path.is_symlink():
        return
    try:
        if path.is_file() and not path.is_symlink():
            size = path.stat().st_size
            if size > 0:
                with path.open("r+b", buffering=0) as handle:
                    remaining = size
                    chunk = 65536
                    while remaining > 0:
                        step = min(chunk, remaining)
                        handle.write(os.urandom(step))
                        remaining -= step
                    os.fsync(handle.fileno())
    except OSError:
        pass
    try:
        path.unlink()
    except OSError:
        pass


def append_private_log(path: Path, line: str) -> None:
    """Añade una línea a un fichero de registro con permisos ``0600``."""
    path = Path(path)
    if path.is_symlink():
        return
    secure_mkdir(path.parent, 0o700)
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        fd = os.open(str(path), flags, 0o600)
        try:
            try:
                os.fchmod(fd, 0o600)
            except OSError:
                pass
            os.write(fd, line.encode("utf-8", "replace"))
        finally:
            os.close(fd)
    except OSError:
        pass


def _libsecret_module():
    try:
        import gi

        gi.require_version("Secret", "1")
        from gi.repository import Secret

        return Secret
    except Exception:
        return None


def _libsecret_schema(Secret, namespace: str):
    attrs = dict(SECRET_ATTRS)
    attrs["scope"] = namespace
    return (
        Secret.Schema.new(
            SECRET_SCHEMA_NAME,
            Secret.SchemaFlags.NONE,
            {k: Secret.SchemaAttributeType.STRING for k in attrs},
        ),
        attrs,
    )


def _libsecret_available() -> bool:
    Secret = _libsecret_module()
    if Secret is None:
        return False
    try:
        service = Secret.Service.get_sync(Secret.ServiceFlags.OPEN_SESSION, None)
        if service is None:
            return False
        collection = Secret.Collection.for_alias_sync(
            service, Secret.COLLECTION_DEFAULT, Secret.CollectionFlags.NONE, None
        )
        return collection is not None and not collection.get_locked()
    except Exception:
        return False


def _libsecret_load(namespace: str) -> bytes | None:
    Secret = _libsecret_module()
    if Secret is None:
        return None
    schema, attrs = _libsecret_schema(Secret, namespace)
    try:
        encoded = Secret.password_lookup_sync(schema, attrs, None)
    except Exception as exc:
        raise KeyStoreError(f"no se pudo consultar libsecret: {exc}") from exc
    if not encoded:
        return None
    try:
        raw = base64.b64decode(encoded.encode("ascii"), validate=True)
    except Exception as exc:
        raise KeyStoreError("la clave guardada en libsecret está dañada") from exc
    if len(raw) != KEY_SIZE:
        raise KeyStoreError("longitud de clave inválida en libsecret")
    return raw


def _libsecret_store(namespace: str, key: bytes) -> None:
    Secret = _libsecret_module()
    if Secret is None:
        raise KeyStoreError("libsecret no disponible")
    schema, attrs = _libsecret_schema(Secret, namespace)
    encoded = base64.b64encode(key).decode("ascii")
    try:
        ok = Secret.password_store_sync(
            schema,
            attrs,
            Secret.COLLECTION_DEFAULT,
            SECRET_LABEL,
            encoded,
            None,
        )
    except Exception as exc:
        raise KeyStoreError(f"no se pudo guardar la clave en libsecret: {exc}") from exc
    if not ok:
        raise KeyStoreError("libsecret rechazó guardar la clave")


class KeyManager:
    """Gestiona la clave maestra y sus subclaves HKDF por dominio."""

    def __init__(
        self,
        keyfile_path: Path | None = None,
        backend: str = "auto",
        namespace: str = "default",
    ) -> None:
        """
        Args:
            keyfile_path: ruta del archivo de clave local (respaldo ``0600``).
            backend: ``'auto'`` | ``'libsecret'`` | ``'keyfile'``.
            namespace: ámbito para ``libsecret`` (permite aislar perfiles/pruebas).
        """
        self._keyfile_path = Path(keyfile_path) if keyfile_path else None
        self._namespace = namespace or "default"
        self._requested_backend = backend
        self.backend: str = ""
        self._master_key: bytes = b""
        self._subkeys: dict[str, bytes] = {}
        self._load_or_create()

    @classmethod
    def for_data_dir(cls, root: Path, config_dir: Path | None = None) -> "KeyManager":
        """Crea el ``KeyManager`` apropiado para ``root``.

        Si ``root`` no es el directorio estándar del usuario (p. ej.
        ``PORTAP_DATA_DIR``, ``--data-dir`` o pruebas con ``tempfile``), usa
        un archivo de clave ``0600`` dentro de ``root`` para no mezclar ni
        contaminar el llavero real del usuario. En la instalación normal
        intenta primero ``libsecret`` y cae a ``<config_dir>/storage.key`` solo
        si el llavero no está disponible.
        """
        root = Path(root)
        env_backend = (os.environ.get("PORTAP_KEY_BACKEND") or "").strip().lower()
        default_root = (
            Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local/share"))
            / "portap"
        )
        try:
            isolated = bool(os.environ.get("PORTAP_DATA_DIR")) or (
                root.resolve() != default_root.resolve()
            )
        except OSError:
            isolated = True
        if env_backend in ("keyfile", "libsecret"):
            backend = env_backend
        elif isolated:
            backend = "keyfile"
        else:
            backend = "auto"
        key_dir = root if isolated else (Path(config_dir) if config_dir else root)
        keyfile = key_dir / _KEYFILE_NAME
        return cls(keyfile_path=keyfile, backend=backend, namespace="default")

    def _load_keyfile(self) -> bytes | None:
        if self._keyfile_path is None or not self._keyfile_path.exists():
            return None
        if self._keyfile_path.is_symlink():
            raise KeyStoreError(
                f"el archivo de clave no puede ser un enlace simbólico: {self._keyfile_path}"
            )
        try:
            self._keyfile_path.chmod(0o600)
        except OSError:
            pass
        text = self._keyfile_path.read_text(encoding="ascii").strip()
        try:
            raw = base64.b64decode(text.encode("ascii"), validate=True)
        except Exception as exc:
            raise KeyStoreError("el archivo de clave está dañado") from exc
        if len(raw) != KEY_SIZE:
            raise KeyStoreError("longitud de clave inválida en el archivo de clave")
        return raw

    def _save_keyfile(self, key: bytes) -> None:
        if self._keyfile_path is None:
            raise KeyStoreError("no se definió ruta para el archivo de clave")
        encoded = base64.b64encode(key) + b"\n"
        atomic_write(self._keyfile_path, encoded, mode=0o600)

    def _set_master_key(self, key: bytes) -> None:
        self._master_key = key
        self._subkeys = {
            name: _hkdf_derive(key, info) for name, info in _SUBKEY_DOMAINS.items()
        }

    def _load_or_create(self) -> None:
        if self._requested_backend == "keyfile":
            existing = self._load_keyfile()
            if existing is None:
                existing = os.urandom(KEY_SIZE)
                self._save_keyfile(existing)
            self.backend = "keyfile"
            self._set_master_key(existing)
            return

        if self._requested_backend == "libsecret":
            existing = _libsecret_load(self._namespace)
            if existing is None:
                existing = os.urandom(KEY_SIZE)
                _libsecret_store(self._namespace, existing)
            self.backend = "libsecret"
            self._set_master_key(existing)
            return

        # 'auto': preferir libsecret, con respaldo automático a keyfile si falla
        # o si ya existe un keyfile previo (no perder acceso a una BD cifrada
        # con keyfile al instalar o arrancar el llavero).
        if _libsecret_available():
            try:
                existing = _libsecret_load(self._namespace)
                if existing is not None:
                    self.backend = "libsecret"
                    self._set_master_key(existing)
                    return
                # Si ya había un keyfile creado antes (p. ej. sin llavero), se
                # migra esa misma clave a libsecret para no perder datos.
                kf = self._load_keyfile()
                key = kf if kf is not None else os.urandom(KEY_SIZE)
                _libsecret_store(self._namespace, key)
                if kf is not None:
                    secure_unlink(self._keyfile_path)
                self.backend = "libsecret"
                self._set_master_key(key)
                return
            except KeyStoreError:
                pass

        existing = self._load_keyfile()
        if existing is None:
            existing = os.urandom(KEY_SIZE)
            self._save_keyfile(existing)
        self.backend = "keyfile"
        self._set_master_key(existing)

    def _persist_key(self, key: bytes) -> None:
        if self.backend == "libsecret":
            _libsecret_store(self._namespace, key)
        else:
            self._save_keyfile(key)

    def rotate(self) -> "KeyManager":
        """Genera una nueva clave maestra y la persiste en el mismo almacén."""
        new_key = os.urandom(KEY_SIZE)
        self._persist_key(new_key)
        self._set_master_key(new_key)
        return self

    def clone_with_new_key(self) -> tuple["KeyManager", bytes]:
        """Devuelve un KeyManager en memoria con una clave nueva (sin guardar).

        Permite re-cifrar y verificar toda la base de datos antes de sustituir
        la clave guardada (rotación atómica y segura ante fallos).
        """
        new_key = os.urandom(KEY_SIZE)
        temp = object.__new__(KeyManager)
        temp._keyfile_path = self._keyfile_path
        temp._namespace = self._namespace
        temp._requested_backend = self._requested_backend
        temp.backend = self.backend
        temp._set_master_key(new_key)
        return temp, new_key

    def commit_key(self, key: bytes) -> None:
        """Persiste y activa una clave previamente verificada."""
        self._persist_key(key)
        self._set_master_key(key)

    # -- cifrado / descifrado ------------------------------------------------
    def encrypt(self, domain: str, plaintext: bytes, aad: bytes = b"") -> bytes:
        subkey = self._subkeys[domain]
        nonce = os.urandom(NONCE_SIZE)
        ct = AESGCM(subkey).encrypt(nonce, plaintext, aad)
        return MAGIC_HEADER + nonce + ct

    def decrypt(self, domain: str, blob: bytes, aad: bytes = b"") -> bytes:
        if not blob.startswith(MAGIC_HEADER):
            raise DecryptionError("cabecera de cifrado inválida o desconocida")
        min_len = len(MAGIC_HEADER) + NONCE_SIZE + 16  # tag GCM = 16 bytes
        if len(blob) < min_len:
            raise DecryptionError("datos cifrados truncados")
        start = len(MAGIC_HEADER)
        nonce = blob[start : start + NONCE_SIZE]
        ct = blob[start + NONCE_SIZE :]
        subkey = self._subkeys[domain]
        try:
            return AESGCM(subkey).decrypt(nonce, ct, aad)
        except InvalidTag as exc:
            raise DecryptionError(
                "falló la autenticación AES-256-GCM (clave incorrecta o archivo manipulado)"
            ) from exc

    def hmac_digest(self, kind: str, payload: bytes) -> str:
        """Hash HMAC-SHA256 con subclave secreta (inmune a diccionarios)."""
        mac = hmac.new(
            self._subkeys["hmac"],
            kind.encode("ascii") + b"\x00" + payload,
            hashlib.sha256,
        )
        return mac.hexdigest()

    def status_info(self) -> dict:
        if self.backend == "libsecret":
            summary = "AES-256-GCM activo (llavero del sistema)"
        else:
            summary = "AES-256-GCM activo (clave local 0600)"
        return {
            "encrypted": True,
            "algorithm": "AES-256-GCM",
            "kdf": "HKDF-SHA256",
            "key_backend": self.backend,
            "encryption_summary": summary,
        }


# -- copias de exportación cifradas con contraseña ---------------------------
def is_encrypted_backup(payload: object) -> bool:
    return (
        isinstance(payload, dict)
        and payload.get("format") == BACKUP_FORMAT
        and payload.get("cipher") == "AES-256-GCM"
    )


def encrypt_backup(payload: dict, password: str) -> dict:
    """Cifra un volcado JSON con Scrypt + AES-256-GCM."""
    if not password:
        raise CryptoError("la contraseña no puede estar vacía")
    salt = os.urandom(SALT_SIZE)
    nonce = os.urandom(NONCE_SIZE)
    kdf = Scrypt(salt=salt, length=KEY_SIZE, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P)
    key = kdf.derive(password.encode("utf-8"))
    plaintext = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )
    ct = AESGCM(key).encrypt(nonce, plaintext, BACKUP_AAD)
    return {
        "format": BACKUP_FORMAT,
        "version": BACKUP_VERSION,
        "kdf": "scrypt",
        "kdf_params": {
            "n": SCRYPT_N,
            "r": SCRYPT_R,
            "p": SCRYPT_P,
            "dklen": KEY_SIZE,
        },
        "salt": base64.b64encode(salt).decode("ascii"),
        "cipher": "AES-256-GCM",
        "nonce": base64.b64encode(nonce).decode("ascii"),
        "ciphertext": base64.b64encode(ct).decode("ascii"),
    }


def decrypt_backup(envelope: dict, password: str) -> dict:
    """Descifra un volcado producido por ``encrypt_backup()``."""
    if not is_encrypted_backup(envelope):
        raise DecryptionError("formato de copia cifrada no reconocido")
    if not password:
        raise DecryptionError("se requiere contraseña para descifrar la copia")
    if envelope.get("kdf") != "scrypt":
        raise DecryptionError("función de derivación de clave no soportada")
    params = envelope.get("kdf_params") or {}
    try:
        n = int(params.get("n", SCRYPT_N))
        r = int(params.get("r", SCRYPT_R))
        p = int(params.get("p", SCRYPT_P))
        dklen = int(params.get("dklen", KEY_SIZE))
        salt = base64.b64decode(envelope["salt"], validate=True)
        nonce = base64.b64decode(envelope["nonce"], validate=True)
        ct = base64.b64decode(envelope["ciphertext"], validate=True)
    except Exception as exc:
        raise DecryptionError("metadatos de copia cifrada inválidos") from exc
    if n <= 1 or n > SCRYPT_MAX_N or (n & (n - 1)) != 0:
        raise DecryptionError("parámetro Scrypt N fuera de rango")
    if r <= 0 or r > 64 or p <= 0 or p > 16 or dklen != KEY_SIZE:
        raise DecryptionError("parámetros Scrypt inválidos")
    if len(salt) < 8 or len(nonce) != NONCE_SIZE or len(ct) < 16:
        raise DecryptionError("campos de copia cifrada truncados")
    key = Scrypt(salt=salt, length=dklen, n=n, r=r, p=p).derive(
        password.encode("utf-8")
    )
    try:
        plaintext = AESGCM(key).decrypt(nonce, ct, BACKUP_AAD)
    except InvalidTag as exc:
        raise DecryptionError(
            "contraseña incorrecta o copia cifrada manipulada"
        ) from exc
    try:
        return json.loads(plaintext.decode("utf-8"))
    except ValueError as exc:
        raise DecryptionError("el contenido descifrado no es JSON válido") from exc
