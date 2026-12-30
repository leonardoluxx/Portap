"""Pruebas de cifrado AES-256-GCM, migración segura y endurecimiento."""

from __future__ import annotations

import base64
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))

from portap import crypto  # noqa: E402
from portap.storage import (  # noqa: E402
    DB_ENC_NAME,
    DB_LEGACY_NAME,
    SCHEMA,
    Storage,
    StorageDecryptionError,
    is_url,
)


class CryptoPrimitivesTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.km = crypto.KeyManager(
            keyfile_path=self.root / "storage.key", backend="keyfile"
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_roundtrip_y_nonce_unico(self) -> None:
        plain = b"secreto super importante"
        c1 = self.km.encrypt("db", plain, b"aad1")
        c2 = self.km.encrypt("db", plain, b"aad1")
        self.assertNotEqual(c1, c2)  # nonce aleatorio distinto cada vez
        self.assertTrue(c1.startswith(crypto.MAGIC_HEADER))
        self.assertNotIn(plain, c1)
        self.assertEqual(self.km.decrypt("db", c1, b"aad1"), plain)
        self.assertEqual(self.km.decrypt("db", c2, b"aad1"), plain)

    def test_manipulacion_detectada(self) -> None:
        ct = bytearray(self.km.encrypt("db", b"datos", b"ctx"))
        ct[-1] ^= 0xFF
        with self.assertRaises(crypto.DecryptionError):
            self.km.decrypt("db", bytes(ct), b"ctx")

    def test_aad_y_separacion_de_dominios(self) -> None:
        ct = self.km.encrypt("image", b"png-bytes", b"portap:image:v1:aaa")
        with self.assertRaises(crypto.DecryptionError):
            self.km.decrypt("image", ct, b"portap:image:v1:bbb")
        with self.assertRaises(crypto.DecryptionError):
            self.km.decrypt("thumb", ct, b"portap:image:v1:aaa")

    def test_hmac_es_unico_por_clave(self) -> None:
        other = crypto.KeyManager(
            keyfile_path=self.root / "other.key", backend="keyfile"
        )
        d1 = self.km.hmac_digest("text", b"password123")
        d2 = other.hmac_digest("text", b"password123")
        self.assertNotEqual(d1, d2)

    def test_backup_cifrado_con_scrypt(self) -> None:
        payload = {"format": "portap", "version": 1, "items": [{"kind": "text", "content": "clave-secreta"}]}
        envelope = crypto.encrypt_backup(payload, "mi-passphrase-fuerte")
        self.assertTrue(crypto.is_encrypted_backup(envelope))
        serialized = json.dumps(envelope)
        self.assertNotIn("clave-secreta", serialized)
        self.assertEqual(
            crypto.decrypt_backup(envelope, "mi-passphrase-fuerte"), payload
        )
        with self.assertRaises(crypto.DecryptionError):
            crypto.decrypt_backup(envelope, "otra-contraseña")
        # manipulación del ciphertext
        bad = dict(envelope)
        raw_ct = bytearray(base64.b64decode(bad["ciphertext"]))
        raw_ct[0] ^= 1
        bad["ciphertext"] = base64.b64encode(bytes(raw_ct)).decode("ascii")
        with self.assertRaises(crypto.DecryptionError):
            crypto.decrypt_backup(bad, "mi-passphrase-fuerte")

    def test_atomic_write_rechaza_symlink_y_aplica_0600(self) -> None:
        target = self.root / "secret.bin"
        crypto.atomic_write(target, b"hola", mode=0o600)
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        link = self.root / "link.bin"
        link.symlink_to(target)
        with self.assertRaises(OSError):
            crypto.atomic_write(link, b"mal", mode=0o600)


class EncryptedStorageTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_sin_texto_plano_ni_cabecera_sqlite_en_disco(self) -> None:
        secret = "SUPER_SECRET_TOKEN_XYZ_987654"
        png = b"\x89PNG\r\n\x1a\nIMAGEN_SECRETA_BINARIA_1234"
        st = Storage(self.root)
        st.add_text(secret, source="keepassxc", tags="trabajo,privado")
        img, _ = st.add_image(png, 12, 34, thumb_png=b"MINIATURA_SECRETA")
        st.close()

        enc_db = self.root / DB_ENC_NAME
        self.assertTrue(enc_db.exists())
        self.assertEqual(enc_db.stat().st_mode & 0o777, 0o600)
        # Sin ficheros en texto plano ni WAL/SHM
        for leftover in ("clipboard.db", "clipboard.db-wal", "clipboard.db-shm"):
            self.assertFalse((self.root / leftover).exists(), leftover)
        raw_db = enc_db.read_bytes()
        self.assertNotIn(b"SQLite format 3", raw_db)
        self.assertNotIn(secret.encode(), raw_db)
        self.assertNotIn(b"keepassxc", raw_db)
        self.assertNotIn(b"privado", raw_db)

        # Imágenes y miniaturas cifradas
        enc_img = self.root / "images" / f"{img['uuid']}.enc"
        enc_thumb = self.root / "thumbnails" / f"{img['uuid']}.enc"
        self.assertTrue(enc_img.exists())
        self.assertTrue(enc_thumb.exists())
        self.assertEqual(enc_img.stat().st_mode & 0o777, 0o600)
        self.assertNotIn(b"IMAGEN_SECRETA_BINARIA_1234", enc_img.read_bytes())
        self.assertNotIn(b"MINIATURA_SECRETA", enc_thumb.read_bytes())
        self.assertEqual(list((self.root / "images").glob("*.png")), [])

        # Reapertura con la misma clave recupera todo íntegro
        st2 = Storage(self.root)
        try:
            items = st2.list_items()
            self.assertEqual(len(items), 2)
            txt = next(i for i in items if i["kind"] == "text")
            self.assertEqual(txt["content"], secret)
            self.assertEqual(txt["source"], "keepassxc")
            self.assertEqual(st2.read_image_bytes(img["uuid"]), png)
            self.assertEqual(st2.read_thumb_bytes(img["uuid"]), b"MINIATURA_SECRETA")
        finally:
            st2.close()

    def test_clave_incorrecta_no_sobrescribe_la_bd(self) -> None:
        st = Storage(self.root)
        st.add_text("dato valioso")
        st.close()
        original_blob = (self.root / DB_ENC_NAME).read_bytes()

        wrong_km = crypto.KeyManager(
            keyfile_path=self.root / "wrong.key", backend="keyfile"
        )
        with self.assertRaises(StorageDecryptionError):
            Storage(self.root, key_manager=wrong_km)
        # La base cifrada original sigue intacta
        self.assertEqual((self.root / DB_ENC_NAME).read_bytes(), original_blob)

    def test_migracion_automatica_desde_sqlite_plano(self) -> None:
        legacy_db = self.root / DB_LEGACY_NAME
        img_dir = self.root / "images"
        th_dir = self.root / "thumbnails"
        img_dir.mkdir(parents=True, exist_ok=True)
        th_dir.mkdir(parents=True, exist_ok=True)
        uid_txt = "a" * 32
        uid_img = "b" * 32
        png = b"\x89PNG\r\n\x1a\nLEGACY_IMAGE"
        (img_dir / f"{uid_img}.png").write_bytes(png)
        (th_dir / f"{uid_img}.png").write_bytes(b"LEGACY_THUMB")
        conn = sqlite3.connect(str(legacy_db))
        conn.executescript(SCHEMA)
        conn.execute(
            """INSERT INTO items (uuid, kind, content, hash, bytes, width, height,
                                  mime, created_at, updated_at, pinned, uses, source, tags)
               VALUES (?, 'text', 'texto migrado', 'oldhash1', 13, 0, 0, 'text/plain',
                       1.0, 2.0, 1, 5, 'firefox', 'fav')""",
            (uid_txt,),
        )
        conn.execute(
            """INSERT INTO items (uuid, kind, content, hash, bytes, width, height,
                                  mime, created_at, updated_at, pinned, uses, source, tags)
               VALUES (?, 'image', NULL, 'oldhash2', ?, 8, 8, 'image/png',
                       1.0, 3.0, 0, 1, 'gimp', '')""",
            (uid_img, len(png)),
        )
        conn.commit()
        conn.close()

        st = Storage(self.root)
        try:
            self.assertTrue(st.migrated_from_plaintext)
            self.assertFalse(legacy_db.exists())
            self.assertFalse((img_dir / f"{uid_img}.png").exists())
            self.assertFalse((th_dir / f"{uid_img}.png").exists())
            self.assertTrue((self.root / DB_ENC_NAME).exists())
            txt = st.get(uid_txt)
            self.assertEqual(txt["content"], "texto migrado")
            self.assertEqual(txt["pinned"], 1)
            self.assertEqual(txt["uses"], 5)
            self.assertEqual(txt["source"], "firefox")
            self.assertEqual(st.read_image_bytes(uid_img), png)
            self.assertEqual(st.read_thumb_bytes(uid_img), b"LEGACY_THUMB")
            # Re-copiar el mismo texto deduplica con el nuevo hash HMAC
            dup, _ = st.add_text("texto migrado")
            self.assertEqual(dup["uuid"], uid_txt)
        finally:
            st.close()

    def test_migracion_automatica_desde_sqlite_wal(self) -> None:
        """Regresión real: una BD antigua en modo WAL debe migrar limpio a cifrada."""
        legacy_db = self.root / DB_LEGACY_NAME
        conn = sqlite3.connect(str(legacy_db))
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        conn.execute(
            """INSERT INTO items (uuid, kind, content, hash, bytes, width, height,
                                  mime, created_at, updated_at, pinned, uses, source, tags)
               VALUES (?, 'text', 'dato en wal', 'walhash1', 11, 0, 0, 'text/plain',
                       1.0, 2.0, 0, 1, 'terminal', '')""",
            ("c" * 32,),
        )
        conn.commit()
        conn.close()
        st = Storage(self.root)
        try:
            self.assertTrue(st.migrated_from_plaintext)
            self.assertFalse(legacy_db.exists())
            self.assertFalse((self.root / "clipboard.db-wal").exists())
            self.assertFalse((self.root / "clipboard.db-shm").exists())
            self.assertEqual(st.get("c" * 32)["content"], "dato en wal")
        finally:
            st.close()

    def test_rotacion_de_clave_atomica(self) -> None:
        st = Storage(self.root)
        txt, _ = st.add_text("antes de rotar", tags="sec")
        img, _ = st.add_image(b"\x89PNG\r\n\x1a\nROTAR", 4, 4, thumb_png=b"T")
        old_key = (self.root / "storage.key").read_text(encoding="ascii")
        old_db_blob = (self.root / DB_ENC_NAME).read_bytes()

        res = st.rotate_key()
        self.assertTrue(res["ok"])
        self.assertEqual(res["items"], 2)
        self.assertEqual(res["images"], 1)
        new_key = (self.root / "storage.key").read_text(encoding="ascii")
        self.assertNotEqual(old_key, new_key)
        self.assertNotEqual(old_db_blob, (self.root / DB_ENC_NAME).read_bytes())
        st.close()

        st2 = Storage(self.root)
        try:
            self.assertEqual(st2.get(txt["uuid"])["content"], "antes de rotar")
            self.assertEqual(st2.read_image_bytes(img["uuid"]), b"\x89PNG\r\n\x1a\nROTAR")
            self.assertEqual(st2.read_thumb_bytes(img["uuid"]), b"T")
        finally:
            st2.close()

    def test_rechaza_uuid_path_traversal(self) -> None:
        st = Storage(self.root)
        try:
            evil = "../../../etc/passwd"
            self.assertFalse(crypto.is_valid_uuid(evil))
            self.assertIsNone(st.get(evil))
            self.assertIsNone(st.image_path(evil))
            self.assertIsNone(st.read_image_bytes(evil))
            self.assertFalse(st.delete(evil))
            self.assertFalse(st.set_pinned(evil, True))
            self.assertFalse(st.set_tags(evil, "x"))
        finally:
            st.close()

    def test_import_valida_magic_png(self) -> None:
        st = Storage(self.root)
        try:
            bad = {
                "items": [
                    {
                        "kind": "image",
                        "image_b64": base64.b64encode(b"NOT_A_PNG").decode(),
                        "width": 1,
                        "height": 1,
                    }
                ]
            }
            res = st.import_data(bad)
            self.assertEqual(res["added"], 0)
            self.assertEqual(res["skipped"], 1)
        finally:
            st.close()

    def test_validacion_urls(self) -> None:
        self.assertTrue(is_url("https://example.com/a?b=1"))
        self.assertTrue(is_url("http://localhost:8080"))
        self.assertFalse(is_url("file:///etc/passwd"))
        self.assertFalse(is_url("javascript:alert(1)"))
        self.assertFalse(is_url("https://"))
        self.assertFalse(is_url("not a url"))

    def test_safe_http_url_bloquea_crlf_y_esquemas(self) -> None:
        from portap.panel import _safe_http_url

        self.assertEqual(_safe_http_url("https://example.com"), "https://example.com")
        self.assertIsNone(_safe_http_url("file:///etc/passwd"))
        self.assertIsNone(_safe_http_url("javascript:alert(1)"))
        self.assertIsNone(_safe_http_url("https://example.com\r\nEvil: 1"))


if __name__ == "__main__":
    unittest.main()
