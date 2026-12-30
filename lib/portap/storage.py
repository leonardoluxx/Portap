"""Persistencia cifrada del historial del portapapeles (AES-256-GCM).

Una única conexión SQLite en memoria, propiedad del demonio: el panel y la
ventana de ajustes nunca abren la base de datos ni leen ficheros de imagen,
siempre pasan por D-Bus. Así hay un solo escritor, cero ficheros WAL/SHM en
texto plano en disco y cero bloqueos.

Cifrado en reposo (vía ``portap.crypto``):
  * ``clipboard.db.enc``     base de datos SQLite completa cifrada con
                             AES-256-GCM (sin cabecera SQLite visible, sin
                             metadatos, sin fechas, sin esquemas legibles).
  * ``images/<uuid>.enc``    imágenes originales cifradas con AES-256-GCM y
                             AAD ligada al UUID.
  * ``thumbnails/<uuid>.enc`` miniaturas cifradas con AES-256-GCM y AAD ligada
                             al UUID.
  * ``hash``                 HMAC-SHA256 con subclave secreta (inmune a
                             ataques de diccionario sobre hashes).

Migración automática: si existe una base antigua en texto plano
(``clipboard.db`` y/o ``images/*.png``, ``thumbnails/*.png``), se importa a
memoria, se cifra, se verifica el descifrado íntegro y solo entonces se
sobrescriben y eliminan los ficheros en texto plano.

Tabla ``items``:
  uuid        identificador de la entrada (32 hex)
  kind        'text' | 'image'
  content     texto íntegro (solo para kind='text')
  hash        HMAC-SHA256 del contenido; deduplica (si duplicate-mode = allow
              se añade sal aleatoria para permitir repetidos)
  bytes       tamaño del contenido original
  width/height dimensiones de la imagen
  mime        MIME detectado
  created_at  primera vez que se vio
  updated_at  última vez que se copió (ordena por 'recent')
  uses        veces que se ha pegado desde el historial (ordena por 'usage')
  pinned      1 si está fijada
  source      aplicación de origen (WM_CLASS) en el momento de copiar
  tags        etiquetas separadas por comas (p. ej. "trabajo,ideas")
"""

from __future__ import annotations

import base64
import datetime
import json
import os
import re
import sqlite3
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from . import crypto, paths

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    uuid       TEXT PRIMARY KEY,
    kind       TEXT NOT NULL CHECK (kind IN ('text', 'image')),
    content    TEXT,
    hash       TEXT NOT NULL UNIQUE,
    bytes      INTEGER NOT NULL DEFAULT 0,
    width      INTEGER DEFAULT 0,
    height     INTEGER DEFAULT 0,
    mime       TEXT DEFAULT '',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    pinned     INTEGER NOT NULL DEFAULT 0,
    uses       INTEGER NOT NULL DEFAULT 0,
    source     TEXT NOT NULL DEFAULT '',
    tags       TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_items_order ON items (pinned DESC, updated_at DESC);
"""

DB_ENC_NAME = "clipboard.db.enc"
DB_LEGACY_NAME = "clipboard.db"
DB_AAD = b"portap:db:v1"

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
MAX_IMPORT_IMAGE_BYTES = 64 * 1024 * 1024
MAX_IMPORT_TEXT_BYTES = 64 * 1024 * 1024

PREVIEW_CHARS = 400
DUPLICATE_MODES = ("move-top", "discard", "allow")
SORT_ORDERS = ("recent", "usage")

# Operadores de búsqueda admitidos: is:image, is:text, is:pinned, in:<app>
QUERY_FILTERS = ("image", "text", "pinned")

_RELATIVE_RE = re.compile(r"^(\d+)([hd])$")
_URL_RE = re.compile(r"^https?://\S+$", re.IGNORECASE)
MAX_TAGS = 12
MAX_TAG_LENGTH = 40


class StorageDecryptionError(RuntimeError):
    """La base de datos cifrada no se pudo descifrar con la clave actual."""


def is_url(text: str) -> bool:
    """True si el texto es una única URL http(s) válida y sin espacios."""
    clean = (text or "").strip()
    if not clean or not _URL_RE.match(clean):
        return False
    try:
        parsed = urlsplit(clean)
    except ValueError:
        return False
    return parsed.scheme.lower() in ("http", "https") and bool(parsed.netloc)


def normalize_tags(value) -> str:
    """Normaliza etiquetas: minúsculas, sin repetidas, separadas por comas."""
    if isinstance(value, (list, tuple, set)):
        raw = [str(item) for item in value]
    else:
        raw = re.split(r"[,\n;]+", str(value or ""))
    seen: list[str] = []
    for tag in raw:
        clean = " ".join(tag.strip().lower().split())[:MAX_TAG_LENGTH]
        if clean and clean not in seen:
            seen.append(clean)
        if len(seen) >= MAX_TAGS:
            break
    return ",".join(seen)


def split_tags(value) -> list[str]:
    return [tag for tag in (str(value or "")).split(",") if tag]


def _parse_time(value: str, now: float) -> float | None:
    """Interpreta «7d», «24h» (hace ese tiempo) o una fecha YYYY-MM-DD."""
    value = (value or "").strip()
    match = _RELATIVE_RE.match(value)
    if match:
        amount = int(match.group(1))
        seconds = amount * (3600 if match.group(2) == "h" else 86400)
        return now - seconds
    try:
        moment = datetime.datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return None
    return time.mktime(moment.timetuple())


def parse_query(query: str, now: float | None = None) -> tuple[dict, str]:
    """Separa los operadores de la búsqueda del texto libre.

    Operadores: ``is:image``, ``is:text``, ``is:pinned``, ``is:today``,
    ``is:week``, ``is:link``, ``tag:<etiqueta>``, ``in:<app>``,
    ``after:<fecha|7d|24h>``, ``before:<…>``.
    Los operadores desconocidos se tratan como texto.
    """
    now = time.time() if now is None else now
    filters: dict = {
        "kinds": [],
        "pinned": False,
        "sources": [],
        "tags": [],
        "link": False,
        "after": None,
        "before": None,
    }
    words: list[str] = []
    for token in (query or "").split():
        low = token.lower()
        if low in ("is:image", "is:imagen"):
            filters["kinds"].append("image")
        elif low in ("is:text", "is:texto"):
            filters["kinds"].append("text")
        elif low == "is:pinned":
            filters["pinned"] = True
        elif low == "is:today":
            today = time.localtime(now)
            midnight = time.mktime(
                (today.tm_year, today.tm_mon, today.tm_mday, 0, 0, 0, 0, 0, -1)
            )
            filters["after"] = max(filters["after"] or 0, midnight)
        elif low == "is:week":
            filters["after"] = max(filters["after"] or 0, now - 7 * 86400)
        elif low == "is:link":
            filters["link"] = True
        elif low.startswith(("tag:", "etiqueta:")):
            tag = normalize_tags(token.split(":", 1)[1])
            if tag:
                filters["tags"].extend(tag.split(","))
            else:
                words.append(token)
        elif low.startswith("in:") and len(token) > 3:
            filters["sources"].append(token[3:])
        elif low.startswith(("after:", "desde:")):
            parsed = _parse_time(token.split(":", 1)[1], now)
            if parsed is not None:
                filters["after"] = (
                    parsed if filters["after"] is None else max(filters["after"], parsed)
                )
            else:
                words.append(token)
        elif low.startswith(("before:", "hasta:", "antes:")):
            parsed = _parse_time(token.split(":", 1)[1], now)
            if parsed is not None:
                filters["before"] = (
                    parsed if filters["before"] is None else min(filters["before"], parsed)
                )
            else:
                words.append(token)
        else:
            words.append(token)
    filters["kinds"] = sorted(set(filters["kinds"]))
    return filters, " ".join(words)


def _image_aad(uid: str) -> bytes:
    return f"portap:image:v1:{uid}".encode("ascii")


def _thumb_aad(uid: str) -> bytes:
    return f"portap:thumb:v1:{uid}".encode("ascii")


class Storage:
    def __init__(
        self,
        root: Path,
        key_manager: crypto.KeyManager | None = None,
    ) -> None:
        self.root = Path(root)
        self.images_dir = self.root / "images"
        self.thumbs_dir = self.root / "thumbnails"
        for directory in (self.root, self.images_dir, self.thumbs_dir):
            crypto.secure_mkdir(directory, 0o700)

        self.keys = key_manager or crypto.KeyManager.for_data_dir(
            self.root, config_dir=paths.config_dir()
        )
        self.db_path = self.root / DB_ENC_NAME
        self._legacy_db_path = self.root / DB_LEGACY_NAME
        self._db = self._open_memory_db()
        self.migrated_from_plaintext = False

        if self.db_path.exists():
            self._load_encrypted()
            self._migrate_schema()
            # Limpiar posibles restos en texto plano de una migración previa
            self._encrypt_legacy_images()
            self._db.commit()
        elif self._legacy_db_path.exists():
            self._migrate_from_plaintext()
            self.migrated_from_plaintext = True
        else:
            self._db.executescript(SCHEMA)
            self._migrate_schema()
            self._db.commit()
            self._persist()

    @staticmethod
    def _open_memory_db() -> sqlite3.Connection:
        conn = sqlite3.connect(":memory:", timeout=5.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA secure_delete = ON")
        except sqlite3.Error:
            pass
        return conn

    def _migrate_schema(self) -> None:
        """Añade columnas nuevas a bases de datos de versiones anteriores."""
        columns = {
            row["name"] for row in self._db.execute("PRAGMA table_info(items)")
        }
        if "uses" not in columns:
            self._db.execute(
                "ALTER TABLE items ADD COLUMN uses INTEGER NOT NULL DEFAULT 0"
            )
        if "source" not in columns:
            self._db.execute(
                "ALTER TABLE items ADD COLUMN source TEXT NOT NULL DEFAULT ''"
            )
        if "tags" not in columns:
            self._db.execute(
                "ALTER TABLE items ADD COLUMN tags TEXT NOT NULL DEFAULT ''"
            )

    def _load_encrypted(self) -> None:
        if self.db_path.is_symlink():
            raise StorageDecryptionError(
                f"la base de datos no puede ser un enlace simbólico: {self.db_path}"
            )
        try:
            self.db_path.chmod(0o600)
        except OSError:
            pass
        blob = self.db_path.read_bytes()
        try:
            raw_db = self.keys.decrypt("db", blob, DB_AAD)
        except crypto.DecryptionError as exc:
            raise StorageDecryptionError(
                f"no se pudo descifrar {self.db_path}: {exc}"
            ) from exc
        if len(raw_db) >= 20 and (raw_db[18] == 2 or raw_db[19] == 2):
            buf = bytearray(raw_db)
            buf[18] = 1
            buf[19] = 1
            raw_db = bytes(buf)
        try:
            self._db.deserialize(raw_db)
            self._db.row_factory = sqlite3.Row
            self._db.execute("PRAGMA secure_delete = ON")
            self._db.executescript(SCHEMA)
        except sqlite3.Error as exc:
            raise StorageDecryptionError(
                f"la base de datos descifrada está dañada: {exc}"
            ) from exc

    def _persist(self) -> None:
        """Serializa la BD en memoria y la guarda cifrada con AES-256-GCM."""
        raw = self._db.serialize()
        blob = self.keys.encrypt("db", raw, DB_AAD)
        crypto.atomic_write(self.db_path, blob, mode=0o600)

    def _migrate_from_plaintext(self) -> None:
        """Migra de forma segura una BD SQLite antigua (texto plano) a cifrada.

        Solo elimina los ficheros originales tras escribir y verificar el
        descifrado de la nueva BD y de todas las imágenes/miniaturas.
        """
        legacy_conn = sqlite3.connect(str(self._legacy_db_path), timeout=5.0)
        try:
            legacy_conn.backup(self._db)
        finally:
            legacy_conn.close()
        self._db.row_factory = sqlite3.Row
        # Si la BD antigua usaba WAL, backup() copia los bytes WAL (0202) en la
        # cabecera; VACUUM los convierte a modo rollback estándar (0101).
        self._db.execute("VACUUM")
        self._db.execute("PRAGMA secure_delete = ON")
        self._db.executescript(SCHEMA)
        self._migrate_schema()

        # Cifrar imágenes y miniaturas existentes antes de recalcular hashes
        legacy_plain_files = self._encrypt_legacy_images(verify=True)

        # Recalcular hashes con HMAC-SHA256 para impedir ataques de diccionario
        rows = self._db.execute("SELECT uuid, kind, content FROM items").fetchall()
        for row in rows:
            uid = row["uuid"]
            if row["kind"] == "text":
                payload = (row["content"] or "").encode("utf-8", "replace")
                new_hash = self._hash("text", payload)
            else:
                img_bytes = self.read_image_bytes(uid)
                if img_bytes is None:
                    continue
                new_hash = self._hash("image", img_bytes)
            try:
                self._db.execute(
                    "UPDATE items SET hash = ? WHERE uuid = ?", (new_hash, uid)
                )
            except sqlite3.IntegrityError:
                salted = self._hash("text" if row["kind"] == "text" else "image", uid.encode("ascii"))
                self._db.execute(
                    "UPDATE items SET hash = ? WHERE uuid = ?", (salted, uid)
                )
        self._db.commit()

        # Persistir y verificar descifrado antes de borrar el original
        expected_count = self.count()
        self._persist()
        check_blob = self.db_path.read_bytes()
        check_raw = self.keys.decrypt("db", check_blob, DB_AAD)
        # Normalizar bytes de cabecera WAL por seguridad (18/19 -> rollback)
        if len(check_raw) >= 20 and (check_raw[18] == 2 or check_raw[19] == 2):
            buf = bytearray(check_raw)
            buf[18] = 1
            buf[19] = 1
            check_raw = bytes(buf)
        check_conn = sqlite3.connect(":memory:")
        try:
            check_conn.deserialize(check_raw)
            got_count = check_conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        finally:
            check_conn.close()
        if got_count != expected_count:
            raise StorageDecryptionError(
                f"verificación de migración fallida ({got_count} != {expected_count})"
            )

        # Sobrescribir y borrar ficheros en texto plano solo tras verificar todo
        for suffix in ("", "-wal", "-shm", "-journal"):
            candidate = self.root / f"{DB_LEGACY_NAME}{suffix}"
            crypto.secure_unlink(candidate)
        for plain_path in legacy_plain_files:
            crypto.secure_unlink(plain_path)

    def _encrypt_legacy_images(self, verify: bool = False) -> list[Path]:
        """Cifra cualquier ``*.png`` antiguo presente en images/ o thumbnails/."""
        migrated_files: list[Path] = []
        specs = (
            (self.images_dir, "image", _image_aad),
            (self.thumbs_dir, "thumb", _thumb_aad),
        )
        for directory, domain, aad_fn in specs:
            try:
                entries = list(directory.glob("*.png"))
            except OSError:
                continue
            for png_path in entries:
                if png_path.is_symlink():
                    continue
                uid = png_path.stem
                if not crypto.is_valid_uuid(uid):
                    continue
                enc_path = directory / f"{uid}.enc"
                if not enc_path.exists():
                    raw = png_path.read_bytes()
                    blob = self.keys.encrypt(domain, raw, aad_fn(uid))
                    crypto.atomic_write(enc_path, blob, mode=0o600)
                    if verify:
                        dec = self.keys.decrypt(domain, enc_path.read_bytes(), aad_fn(uid))
                        if dec != raw:
                            raise StorageDecryptionError(
                                f"verificación fallida al cifrar {png_path.name}"
                            )
                migrated_files.append(png_path)
        return migrated_files

    def encryption_status(self) -> dict:
        return self.keys.status_info()

    def rotate_key(self) -> dict:
        """Rota la clave maestra de forma atómica y re-cifra BD e imágenes."""
        new_km, new_key = self.keys.clone_with_new_key()
        images_plain: dict[str, bytes] = {}
        thumbs_plain: dict[str, bytes] = {}

        rows = self._db.execute("SELECT uuid, kind, content FROM items").fetchall()
        for row in rows:
            uid = row["uuid"]
            if row["kind"] == "image":
                img = self.read_image_bytes(uid)
                if img is not None:
                    images_plain[uid] = img
                th = self._read_raw_thumb_bytes(uid)
                if th is not None:
                    thumbs_plain[uid] = th

        # Clonar BD en memoria y recalcular hashes HMAC con la nueva subclave
        tmp_db = self._open_memory_db()
        try:
            self._db.backup(tmp_db)
            tmp_db.row_factory = sqlite3.Row
            seen_hashes: set[str] = set()
            for row in rows:
                uid = row["uuid"]
                if row["kind"] == "text":
                    payload = (row["content"] or "").encode("utf-8", "replace")
                    digest = new_km.hmac_digest("text", payload)
                else:
                    payload = images_plain.get(uid)
                    if payload is None:
                        continue
                    digest = new_km.hmac_digest("image", payload)
                if digest in seen_hashes:
                    digest = new_km.hmac_digest(row["kind"], payload + b"\x00" + uuid.uuid4().bytes)
                seen_hashes.add(digest)
                tmp_db.execute("UPDATE items SET hash = ? WHERE uuid = ?", (digest, uid))
            tmp_db.commit()
            new_raw_db = tmp_db.serialize()
        finally:
            tmp_db.close()

        # Cifrar y verificar todo antes de sustituir los ficheros en disco
        new_db_blob = new_km.encrypt("db", new_raw_db, DB_AAD)
        if new_km.decrypt("db", new_db_blob, DB_AAD) != new_raw_db:
            raise StorageDecryptionError("falló la verificación del nuevo cifrado de BD")

        new_image_blobs: dict[str, bytes] = {}
        for uid, raw in images_plain.items():
            blob = new_km.encrypt("image", raw, _image_aad(uid))
            if new_km.decrypt("image", blob, _image_aad(uid)) != raw:
                raise StorageDecryptionError("falló la verificación de una imagen re-cifrada")
            new_image_blobs[uid] = blob

        new_thumb_blobs: dict[str, bytes] = {}
        for uid, raw in thumbs_plain.items():
            blob = new_km.encrypt("thumb", raw, _thumb_aad(uid))
            if new_km.decrypt("thumb", blob, _thumb_aad(uid)) != raw:
                raise StorageDecryptionError("falló la verificación de una miniatura re-cifrada")
            new_thumb_blobs[uid] = blob

        # Guardar copias en memoria para revertir si algo falla durante el reemplazo
        old_db_blob = self.db_path.read_bytes() if self.db_path.exists() else None
        old_images = {
            uid: (self.images_dir / f"{uid}.enc").read_bytes()
            for uid in new_image_blobs
            if (self.images_dir / f"{uid}.enc").exists()
        }
        old_thumbs = {
            uid: (self.thumbs_dir / f"{uid}.enc").read_bytes()
            for uid in new_thumb_blobs
            if (self.thumbs_dir / f"{uid}.enc").exists()
        }

        try:
            for uid, blob in new_image_blobs.items():
                crypto.atomic_write(self.images_dir / f"{uid}.enc", blob, mode=0o600)
            for uid, blob in new_thumb_blobs.items():
                crypto.atomic_write(self.thumbs_dir / f"{uid}.enc", blob, mode=0o600)
            crypto.atomic_write(self.db_path, new_db_blob, mode=0o600)
            self.keys.commit_key(new_key)
        except Exception:
            # Revertir ficheros para mantener consistencia con la clave antigua
            for uid, blob in old_images.items():
                crypto.atomic_write(self.images_dir / f"{uid}.enc", blob, mode=0o600)
            for uid, blob in old_thumbs.items():
                crypto.atomic_write(self.thumbs_dir / f"{uid}.enc", blob, mode=0o600)
            if old_db_blob is not None:
                crypto.atomic_write(self.db_path, old_db_blob, mode=0o600)
            raise

        # Actualizar conexión activa en memoria con los nuevos hashes
        self._db.deserialize(new_raw_db)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA secure_delete = ON")
        return {
            "ok": True,
            "items": self.count(),
            "images": len(new_image_blobs),
            "thumbnails": len(new_thumb_blobs),
            **self.encryption_status(),
        }

    def close(self) -> None:
        try:
            self._persist()
        except Exception:
            pass
        try:
            self._db.close()
        except sqlite3.Error:
            pass

    # -- helpers de ruta y cifrado ------------------------------------------
    def _hash(self, kind: str, payload: bytes) -> str:
        return self.keys.hmac_digest(kind, payload)

    def _existing(self, digest: str) -> dict | None:
        row = self._db.execute(
            "SELECT * FROM items WHERE hash = ?", (digest,)
        ).fetchone()
        return dict(row) if row else None

    def _write_encrypted_image(
        self, uid: str, png_bytes: bytes, thumb_png: bytes | None = None
    ) -> None:
        img_blob = self.keys.encrypt("image", png_bytes, _image_aad(uid))
        crypto.atomic_write(self.images_dir / f"{uid}.enc", img_blob, mode=0o600)
        if thumb_png:
            th_blob = self.keys.encrypt("thumb", thumb_png, _thumb_aad(uid))
            crypto.atomic_write(self.thumbs_dir / f"{uid}.enc", th_blob, mode=0o600)

    def _unlink_image_files(self, uid: str) -> None:
        if not crypto.is_valid_uuid(uid):
            return
        for path in (
            self.images_dir / f"{uid}.enc",
            self.thumbs_dir / f"{uid}.enc",
            self.images_dir / f"{uid}.png",
            self.thumbs_dir / f"{uid}.png",
        ):
            crypto.secure_unlink(path)

    # -- altas ---------------------------------------------------------------
    def add_text(
        self,
        text: str,
        mime: str = "text/plain",
        duplicate_mode: str = "move-top",
        source: str = "",
        tags: str = "",
    ) -> tuple[dict | None, str]:
        """Devuelve (entrada, motivo). motivo: 'ok' | 'duplicado-descartado'."""
        if not text:
            return None, "texto-vacio"
        payload = text.encode("utf-8", "replace")
        digest = self._hash("text", payload)
        mode = duplicate_mode if duplicate_mode in DUPLICATE_MODES else "move-top"
        now = time.time()
        existing = self._existing(digest)
        if existing:
            if mode == "discard":
                return existing, "duplicado-descartado"
            if mode == "move-top":
                self._db.execute(
                    "UPDATE items SET updated_at = ?, bytes = ? WHERE uuid = ?",
                    (now, len(payload), existing["uuid"]),
                )
                self._db.commit()
                self._persist()
                return self.get(existing["uuid"]), "ok"
            digest = self._hash("text", payload + b"\x00" + uuid.uuid4().bytes)
        row = {
            "uuid": uuid.uuid4().hex,
            "kind": "text",
            "content": text,
            "hash": digest,
            "bytes": len(payload),
            "width": 0,
            "height": 0,
            "mime": mime,
            "created_at": now,
            "updated_at": now,
            "pinned": 0,
            "uses": 0,
            "source": source or "",
            "tags": normalize_tags(tags),
        }
        self._insert(row)
        self._persist()
        return row, "ok"

    def _insert(self, row: dict) -> None:
        self._db.execute(
            """INSERT INTO items (uuid, kind, content, hash, bytes, width, height,
                                  mime, created_at, updated_at, pinned, uses,
                                  source, tags)
               VALUES (:uuid, :kind, :content, :hash, :bytes, :width, :height,
                       :mime, :created_at, :updated_at, :pinned, :uses,
                       COALESCE(:source, ''), COALESCE(:tags, ''))""",
            row,
        )
        self._db.commit()

    def add_image(
        self,
        png_bytes: bytes,
        width: int,
        height: int,
        thumb_png: bytes | None = None,
        mime: str = "image/png",
        duplicate_mode: str = "move-top",
        source: str = "",
        tags: str = "",
    ) -> tuple[dict | None, str]:
        if not png_bytes:
            return None, "imagen-vacia"
        digest = self._hash("image", png_bytes)
        mode = duplicate_mode if duplicate_mode in DUPLICATE_MODES else "move-top"
        now = time.time()
        existing = self._existing(digest)
        if existing:
            if mode == "discard":
                return existing, "duplicado-descartado"
            if mode == "move-top":
                self._db.execute(
                    "UPDATE items SET updated_at = ? WHERE uuid = ?",
                    (now, existing["uuid"]),
                )
                self._db.commit()
                self._persist()
                return self.get(existing["uuid"]), "ok"
            digest = self._hash("image", png_bytes + uuid.uuid4().bytes)
        uid = uuid.uuid4().hex
        self._write_encrypted_image(uid, png_bytes, thumb_png)
        row = {
            "uuid": uid,
            "kind": "image",
            "content": None,
            "hash": digest,
            "bytes": len(png_bytes),
            "width": width,
            "height": height,
            "mime": mime,
            "created_at": now,
            "updated_at": now,
            "pinned": 0,
            "uses": 0,
            "source": source or "",
            "tags": normalize_tags(tags),
        }
        try:
            self._insert(row)
            self._persist()
        except BaseException:
            self._unlink_image_files(uid)
            raise
        return row, "ok"

    # -- consultas -----------------------------------------------------------
    def get(self, uid: str) -> dict | None:
        if not crypto.is_valid_uuid(uid):
            return None
        row = self._db.execute("SELECT * FROM items WHERE uuid = ?", (uid,)).fetchone()
        return dict(row) if row else None

    def image_path(self, uid: str) -> Path | None:
        if not crypto.is_valid_uuid(uid):
            return None
        path = self.images_dir / f"{uid}.enc"
        return path if path.exists() else None

    def thumb_path(self, uid: str) -> Path | None:
        if not crypto.is_valid_uuid(uid):
            return None
        path = self.thumbs_dir / f"{uid}.enc"
        if path.exists():
            return path
        return self.image_path(uid)

    def read_image_bytes(self, uid: str) -> bytes | None:
        if not crypto.is_valid_uuid(uid):
            return None
        path = self.images_dir / f"{uid}.enc"
        if not path.exists() or path.is_symlink():
            return None
        return self.keys.decrypt("image", path.read_bytes(), _image_aad(uid))

    def _read_raw_thumb_bytes(self, uid: str) -> bytes | None:
        if not crypto.is_valid_uuid(uid):
            return None
        path = self.thumbs_dir / f"{uid}.enc"
        if not path.exists() or path.is_symlink():
            return None
        return self.keys.decrypt("thumb", path.read_bytes(), _thumb_aad(uid))

    def read_thumb_bytes(self, uid: str) -> bytes | None:
        thumb = self._read_raw_thumb_bytes(uid)
        if thumb is not None:
            return thumb
        return self.read_image_bytes(uid)

    def count(self) -> int:
        return self._db.execute("SELECT COUNT(*) AS c FROM items").fetchone()["c"]

    def count_pinned(self) -> int:
        return self._db.execute(
            "SELECT COUNT(*) AS c FROM items WHERE pinned = 1"
        ).fetchone()["c"]

    def db_size_bytes(self) -> int:
        total = 0
        for path in (self.db_path, self._legacy_db_path):
            try:
                if path.exists():
                    total += path.stat().st_size
            except OSError:
                pass
        for directory in (self.images_dir, self.thumbs_dir):
            try:
                for entry in directory.iterdir():
                    try:
                        total += entry.stat().st_size
                    except OSError:
                        pass
            except OSError:
                pass
        return total

    def list_items(
        self,
        query: str = "",
        limit: int = 200,
        only_pinned: bool = False,
        sort: str = "recent",
    ) -> list[dict]:
        order = "uses DESC, updated_at DESC" if sort == "usage" else "updated_at DESC"
        sql = ["SELECT * FROM items"]
        params: list = []
        where = []
        filters, text = parse_query(query)
        if text:
            escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            where.append(
                "(content LIKE ? ESCAPE '\\' OR mime LIKE ? ESCAPE '\\' "
                "OR source LIKE ? ESCAPE '\\')"
            )
            params += [f"%{escaped}%"] * 3
        if filters["kinds"]:
            placeholders = ", ".join("?" for _ in filters["kinds"])
            where.append(f"kind IN ({placeholders})")
            params += list(filters["kinds"])
        if filters["pinned"]:
            where.append("pinned = 1")
        for source in filters["sources"]:
            esc = source.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            where.append("source LIKE ? ESCAPE '\\'")
            params.append(f"%{esc}%")
        for tag in filters.get("tags", []):
            esc = tag.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            where.append("(',' || tags || ',') LIKE ? ESCAPE '\\'")
            params.append(f"%,{esc},%")
        if filters.get("link"):
            where.append(
                "(kind = 'text' AND (LOWER(content) LIKE 'http://%' "
                "OR LOWER(content) LIKE 'https://%'))"
            )
        if filters.get("after") is not None:
            where.append("updated_at >= ?")
            params.append(float(filters["after"]))
        if filters.get("before") is not None:
            where.append("updated_at <= ?")
            params.append(float(filters["before"]))
        if only_pinned:
            where.append("pinned = 1")
        if where:
            sql.append("WHERE " + " AND ".join(where))
        sql.append(f"ORDER BY pinned DESC, {order} LIMIT ?")
        params.append(int(limit))
        rows = self._db.execute(" ".join(sql), params).fetchall()
        return [dict(r) for r in rows]

    def to_public(self, item: dict) -> dict:
        """Convierte una fila en el dict que consume el panel por D-Bus."""
        public = {
            "uuid": item["uuid"],
            "kind": item["kind"],
            "bytes": item["bytes"],
            "width": item.get("width") or 0,
            "height": item.get("height") or 0,
            "mime": item.get("mime") or "",
            "created_at": item["created_at"],
            "updated_at": item["updated_at"],
            "pinned": bool(item["pinned"]),
            "uses": int(item.get("uses") or 0),
            "source": item.get("source") or "",
            "tags": split_tags(item.get("tags")),
            "link": bool(item["kind"] == "text" and is_url(item.get("content") or "")),
            "preview": "",
            "truncated": False,
            "thumb": "",
            "has_thumb": False,
        }
        if item["kind"] == "image":
            # No exponemos rutas del disco (están cifradas): el panel pide la
            # miniatura descifrada en memoria por D-Bus (GetThumb).
            public["has_thumb"] = self.thumb_path(item["uuid"]) is not None
        else:
            text = item["content"] or ""
            public["preview"] = text[:PREVIEW_CHARS]
            public["truncated"] = len(text) > PREVIEW_CHARS
            public["lines"] = text.count("\n") + 1
        return public

    # -- mutaciones ----------------------------------------------------------
    def touch(self, uid: str) -> bool:
        """Mueve la entrada arriba y suma un uso (se llama al recopiar)."""
        if not crypto.is_valid_uuid(uid):
            return False
        cur = self._db.execute(
            "UPDATE items SET updated_at = ?, uses = uses + 1 WHERE uuid = ?",
            (time.time(), uid),
        )
        self._db.commit()
        if cur.rowcount > 0:
            self._persist()
            return True
        return False

    def set_pinned(self, uid: str, pinned: bool, pinned_max: int = 0) -> bool:
        if not crypto.is_valid_uuid(uid):
            return False
        if pinned and pinned_max > 0:
            item = self.get(uid)
            if item is not None and not item["pinned"]:
                if self.count_pinned() >= pinned_max:
                    return False
        cur = self._db.execute(
            "UPDATE items SET pinned = ? WHERE uuid = ?", (1 if pinned else 0, uid)
        )
        self._db.commit()
        if cur.rowcount > 0:
            self._persist()
            return True
        return False

    def cleanup_orphans(self) -> int:
        """Borra imágenes y miniaturas cuyo uuid ya no está en la base de datos."""
        uuids = {row["uuid"] for row in self._db.execute("SELECT uuid FROM items")}
        removed = 0
        for directory in (self.images_dir, self.thumbs_dir):
            try:
                entries = list(directory.iterdir())
            except OSError:
                continue
            for path in entries:
                if path.suffix.lower() not in (".enc", ".png"):
                    continue
                if path.stem in uuids and path.suffix.lower() == ".enc":
                    continue
                crypto.secure_unlink(path)
                removed += 1
        return removed

    def vacuum(self) -> None:
        """Compacta la base de datos en memoria y reescribe el archivo cifrado."""
        try:
            self._db.execute("VACUUM")
            self._db.commit()
            self._persist()
        except sqlite3.Error:
            pass

    def update_text(self, uid: str, text: str) -> tuple[bool, str]:
        """Sustituye el contenido de una entrada de texto.

        Devuelve (ok, motivo): 'ok' | 'no-existe' | 'no-texto' | 'vacio' |
        'duplicado'.
        """
        item = self.get(uid)
        if item is None:
            return False, "no-existe"
        if item["kind"] != "text":
            return False, "no-texto"
        clean = (text or "").replace("\x00", "")
        if not clean.strip():
            return False, "vacio"
        payload = clean.encode("utf-8", "replace")
        digest = self._hash("text", payload)
        now = time.time()
        if digest == item["hash"]:
            self._db.execute(
                "UPDATE items SET updated_at = ? WHERE uuid = ?", (now, uid)
            )
            self._db.commit()
            self._persist()
            return True, "ok"
        existing = self._existing(digest)
        if existing is not None and existing["uuid"] != uid:
            return False, "duplicado"
        self._db.execute(
            """UPDATE items
               SET content = ?, hash = ?, bytes = ?, mime = 'text/plain',
                   updated_at = ?
               WHERE uuid = ?""",
            (clean, digest, len(payload), now, uid),
        )
        self._db.commit()
        self._persist()
        return True, "ok"

    def set_tags(self, uid: str, tags) -> bool:
        if not crypto.is_valid_uuid(uid):
            return False
        cur = self._db.execute(
            "UPDATE items SET tags = ? WHERE uuid = ?", (normalize_tags(tags), uid)
        )
        self._db.commit()
        if cur.rowcount > 0:
            self._persist()
            return True
        return False

    def all_tags(self) -> list[dict]:
        rows = self._db.execute(
            "SELECT tags FROM items WHERE tags != ''"
        ).fetchall()
        counts: dict[str, int] = {}
        for row in rows:
            for tag in split_tags(row["tags"]):
                counts[tag] = counts.get(tag, 0) + 1
        return [
            {"tag": tag, "count": count}
            for tag, count in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
        ]

    def restore(
        self,
        item: dict,
        png: bytes | None = None,
        thumb: bytes | None = None,
    ) -> bool:
        """Reinserta una entrada borrada (deshacer). Mantiene uuid y fechas."""
        uid = str(item.get("uuid") or "")
        if not crypto.is_valid_uuid(uid):
            return False
        row = {
            "uuid": uid,
            "kind": item["kind"],
            "content": item.get("content"),
            "hash": item["hash"],
            "bytes": int(item.get("bytes") or 0),
            "width": int(item.get("width") or 0),
            "height": int(item.get("height") or 0),
            "mime": item.get("mime") or "",
            "created_at": float(item.get("created_at") or time.time()),
            "updated_at": float(item.get("updated_at") or time.time()),
            "pinned": 1 if item.get("pinned") else 0,
            "uses": int(item.get("uses") or 0),
            "source": item.get("source") or "",
            "tags": item.get("tags") or "",
        }
        if row["kind"] == "image":
            if png is None:
                return False
            self._write_encrypted_image(uid, png, thumb)
        try:
            self._insert(row)
        except sqlite3.IntegrityError:
            if row["kind"] == "image":
                same_uuid = self.get(uid)
                owner = self._existing(row["hash"])
                if owner is not None and owner["uuid"] == uid:
                    pass
                elif same_uuid is None or (owner and owner["uuid"] != uid):
                    self._unlink_image_files(uid)
            self._db.execute(
                """UPDATE items SET pinned = ?, uses = ?, updated_at = ?,
                                    source = COALESCE(NULLIF(?, ''), source)
                   WHERE hash = ?""",
                (
                    row["pinned"],
                    row["uses"],
                    row["updated_at"],
                    row["source"],
                    row["hash"],
                ),
            )
            self._db.commit()
        self._persist()
        return True

    def stats(self) -> dict:
        """Resumen para diagnóstico: totales, tamaños y extremos."""
        rows = self._db.execute(
            "SELECT kind, COUNT(*) AS n, COALESCE(SUM(bytes), 0) AS b FROM items GROUP BY kind"
        ).fetchall()
        by_kind = {row["kind"]: {"count": row["n"], "bytes": row["b"]} for row in rows}
        bounds = self._db.execute(
            "SELECT MIN(updated_at) AS oldest, MAX(updated_at) AS newest FROM items"
        ).fetchone()
        top = self._db.execute(
            "SELECT source, COUNT(*) AS n FROM items WHERE source != '' "
            "GROUP BY source ORDER BY n DESC LIMIT 5"
        ).fetchall()
        return {
            "count": self.count(),
            "pinned": self.count_pinned(),
            "text": by_kind.get("text", {"count": 0, "bytes": 0}),
            "image": by_kind.get("image", {"count": 0, "bytes": 0}),
            "db_size_bytes": self.db_size_bytes(),
            "oldest": bounds["oldest"],
            "newest": bounds["newest"],
            "top_sources": [{"source": r["source"], "count": r["n"]} for r in top],
            "tags": self.all_tags(),
            **self.encryption_status(),
        }

    def _delete_no_persist(self, uid: str) -> bool:
        if not crypto.is_valid_uuid(uid):
            return False
        cur = self._db.execute("DELETE FROM items WHERE uuid = ?", (uid,))
        self._db.commit()
        if cur.rowcount:
            self._unlink_image_files(uid)
            return True
        return False

    def delete(self, uid: str) -> bool:
        if self._delete_no_persist(uid):
            self._persist()
            return True
        return False

    def clear(self, include_pinned: bool = False, protect_pinned: bool = True) -> int:
        """Vacía el historial."""
        if include_pinned or not protect_pinned:
            rows = self._db.execute("SELECT uuid FROM items").fetchall()
        else:
            rows = self._db.execute("SELECT uuid FROM items WHERE pinned = 0").fetchall()
        removed = 0
        for row in rows:
            removed += 1 if self._delete_no_persist(row["uuid"]) else 0
        if removed:
            try:
                self._db.execute("VACUUM")
                self._db.commit()
            except sqlite3.Error:
                pass
            self._persist()
        return removed

    def prune(
        self, max_items: int, max_age_days: int, protect_pinned: bool = True
    ) -> int:
        """Elimina entradas viejas y sobrantes."""
        removed = 0
        guard = " AND pinned = 0" if protect_pinned else ""
        if max_age_days > 0:
            cutoff = time.time() - max_age_days * 86400
            rows = self._db.execute(
                f"SELECT uuid FROM items WHERE updated_at < ?{guard}", (cutoff,)
            ).fetchall()
            for row in rows:
                removed += 1 if self._delete_no_persist(row["uuid"]) else 0
        if max_items > 0:
            rows = self._db.execute(
                f"""SELECT uuid FROM items WHERE 1 = 1{guard}
                    ORDER BY updated_at DESC LIMIT -1 OFFSET ?""",
                (int(max_items),),
            ).fetchall()
            for row in rows:
                removed += 1 if self._delete_no_persist(row["uuid"]) else 0
        if removed:
            self._persist()
        return removed

    def prune_by_size(self, max_bytes: int, protect_pinned: bool = True) -> int:
        """Borra lo no fijado más antiguo hasta que el total quepa en el límite."""
        if max_bytes <= 0:
            return 0
        removed = 0
        while self.db_size_bytes() > max_bytes:
            guard = "WHERE pinned = 0" if protect_pinned else ""
            row = self._db.execute(
                f"SELECT uuid FROM items {guard} ORDER BY updated_at ASC LIMIT 1"
            ).fetchone()
            if row is None:
                break
            if not self._delete_no_persist(row["uuid"]):
                break
            removed += 1
            try:
                self._db.execute("VACUUM")
                self._db.commit()
            except sqlite3.Error:
                pass
            self._persist()
        return removed

    # -- exportar / importar -------------------------------------------------
    def export_data(self, scope: str = "all") -> dict:
        """Devuelve un dict serializable con texto e imágenes (PNG en base64)."""
        if scope == "pinned":
            rows = self._db.execute(
                "SELECT * FROM items WHERE pinned = 1 ORDER BY updated_at DESC"
            ).fetchall()
        else:
            rows = self._db.execute(
                "SELECT * FROM items ORDER BY pinned DESC, updated_at DESC"
            ).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            entry = {
                "uuid": item["uuid"],
                "kind": item["kind"],
                "content": item["content"],
                "hash": item["hash"],
                "bytes": item["bytes"],
                "width": item["width"],
                "height": item["height"],
                "mime": item["mime"],
                "created_at": item["created_at"],
                "updated_at": item["updated_at"],
                "pinned": bool(item["pinned"]),
                "uses": item.get("uses") or 0,
                "source": item.get("source") or "",
                "tags": split_tags(item.get("tags")),
            }
            if item["kind"] == "image":
                img_bytes = self.read_image_bytes(item["uuid"])
                if img_bytes is None:
                    continue
                entry["image_b64"] = base64.b64encode(img_bytes).decode("ascii")
                entry["thumb_b64"] = ""
                thumb_bytes = self._read_raw_thumb_bytes(item["uuid"])
                if thumb_bytes is not None:
                    entry["thumb_b64"] = base64.b64encode(thumb_bytes).decode("ascii")
            items.append(entry)
        return {
            "format": "portap",
            "version": 1,
            "exported_at": time.time(),
            "scope": scope,
            "items": items,
        }

    def import_data(self, payload: dict, replace: bool = False) -> dict:
        """Importa un volcado de export_data(). Devuelve contadores."""
        items = payload.get("items") if isinstance(payload, dict) else None
        if not isinstance(items, list):
            raise ValueError("fichero sin lista 'items'")
        if replace:
            self.clear(include_pinned=True)
        added = updated = skipped = 0
        for entry in items:
            if not isinstance(entry, dict):
                skipped += 1
                continue
            kind = entry.get("kind")
            try:
                if kind == "text":
                    text = entry.get("content")
                    if not isinstance(text, str) or not text:
                        skipped += 1
                        continue
                    text = text.replace("\x00", "")
                    raw_text = text.encode("utf-8", "replace")
                    if not text or len(raw_text) > MAX_IMPORT_TEXT_BYTES:
                        skipped += 1
                        continue
                    digest = self._hash("text", raw_text)
                    existing = self._existing(digest)
                    item, _reason = self.add_text(
                        text,
                        str(entry.get("mime") or "text/plain")[:128],
                        source=str(entry.get("source") or "")[:64],
                    )
                    if existing is not None:
                        updated += 1
                    elif item is not None:
                        added += 1
                elif kind == "image":
                    b64 = entry.get("image_b64") or ""
                    if not isinstance(b64, str) or not b64:
                        skipped += 1
                        continue
                    png = base64.b64decode(b64, validate=True)
                    if (
                        not png
                        or len(png) > MAX_IMPORT_IMAGE_BYTES
                        or not png.startswith(PNG_MAGIC)
                    ):
                        skipped += 1
                        continue
                    thumb = None
                    tb64 = entry.get("thumb_b64")
                    if isinstance(tb64, str) and tb64:
                        decoded_thumb = base64.b64decode(tb64, validate=True)
                        if (
                            decoded_thumb
                            and len(decoded_thumb) <= MAX_IMPORT_IMAGE_BYTES
                        ):
                            thumb = decoded_thumb
                    digest = self._hash("image", png)
                    existing = self._existing(digest)
                    item, _reason = self.add_image(
                        png,
                        max(0, int(entry.get("width") or 0)),
                        max(0, int(entry.get("height") or 0)),
                        thumb,
                        source=str(entry.get("source") or "")[:64],
                    )
                    if existing is not None:
                        updated += 1
                    elif item is not None:
                        added += 1
                else:
                    skipped += 1
                    continue
            except Exception:
                skipped += 1
                continue
            if item is not None:
                if entry.get("pinned"):
                    self._db.execute(
                        "UPDATE items SET pinned = 1 WHERE uuid = ?", (item["uuid"],)
                    )
                try:
                    uses = max(0, int(entry.get("uses") or 0))
                    self._db.execute(
                        "UPDATE items SET uses = MAX(uses, ?) WHERE uuid = ?",
                        (uses, item["uuid"]),
                    )
                except (TypeError, ValueError):
                    pass
                if entry.get("tags"):
                    self._db.execute(
                        "UPDATE items SET tags = ? WHERE uuid = ?",
                        (normalize_tags(entry.get("tags")), item["uuid"]),
                    )
        self._db.commit()
        self._persist()
        return {"added": added, "updated": updated, "skipped": skipped}

    def import_json(self, text: str, replace: bool = False) -> dict:
        return self.import_data(json.loads(text), replace)
