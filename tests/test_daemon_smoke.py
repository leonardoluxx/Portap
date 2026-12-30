"""Prueba de humo de extremo a extremo: servicio + portapapeles X11 + D-Bus.

Arranca un portapd con un directorio de datos temporal, copia texto por X11 y
comprueba captura, métodos D-Bus, modo privado y efecto en vivo de un ajuste.

Necesita sesión X11 ($DISPLAY) y el bus de sesión. Requiere que no haya otro
portapd en marcha (usa el mismo nombre de bus).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DAEMON = ROOT / "bin" / "portapd"

if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))

SKIP = os.environ.get("DISPLAY") is None or shutil.which("python3") is None


@unittest.skipIf(SKIP, "requiere sesión X11 con $DISPLAY")
class DaemonSmokeTest(unittest.TestCase):
    proc: subprocess.Popen
    tmp: tempfile.TemporaryDirectory
    data_dir: Path

    @classmethod
    def setUpClass(cls) -> None:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gdk, Gtk

        cls.Gtk = Gtk
        cls.Gdk = Gdk
        Gtk.init_check(sys.argv[:1])

        # Aislar el perfil de privacidad del usuario: un perfil activo con modo
        # privado haría que la captura descartara todo durante la prueba.
        cls._saved_profile = {}
        for key in ("active-profile", "privacy-profiles"):
            out = subprocess.run(
                ["gsettings", "get", "org.portap.clipboard", key],
                capture_output=True, text=True,
            ).stdout.strip()
            cls._saved_profile[key] = out
        subprocess.run(
            ["gsettings", "set", "org.portap.clipboard", "active-profile", "''"],
            capture_output=True, text=True,
        )

        cls.tmp = tempfile.TemporaryDirectory()
        cls.data_dir = Path(cls.tmp.name)
        env = dict(os.environ, PORTAP_DATA_DIR=str(cls.data_dir))
        # La salida del servicio va a un fichero: con --verbose una tubería sin
        # drenar podría llenarse y bloquear al servicio.
        cls.log_handle = open(cls.data_dir / "daemon.log", "w", encoding="utf-8")
        cls.proc = subprocess.Popen(
            [str(DAEMON), "--verbose", "--data-dir", str(cls.data_dir)],
            stdout=cls.log_handle,
            stderr=subprocess.STDOUT,
            env=env,
            text=True,
        )
        from portap.client import DaemonClient

        cls.client = DaemonClient()
        deadline = time.time() + 8
        while time.time() < deadline:
            if cls.client.ping():
                return
            time.sleep(0.1)
        cls.proc.terminate()
        raise RuntimeError("el servicio no respondió a Ping en 8 s")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        try:
            cls.log_handle.close()
        except Exception:
            pass
        for key, value in getattr(cls, "_saved_profile", {}).items():
            if value:
                subprocess.run(
                    ["gsettings", "set", "org.portap.clipboard", key, value],
                    capture_output=True, text=True,
                )
        cls.tmp.cleanup()

    def _set_clipboard_text(self, text: str) -> None:
        clipboard = self.Gtk.Clipboard.get(self.Gdk.SELECTION_CLIPBOARD)
        clipboard.set_text(text, -1)
        clipboard.store()
        ctx = self.Gtk.Clipboard.get(self.Gdk.SELECTION_CLIPBOARD)
        for _ in range(30):
            while self.Gtk.events_pending():
                self.Gtk.main_iteration_do(False)
            time.sleep(0.05)
            if ctx.wait_is_text_available():
                break

    def _wait_for_item(self, query: str, timeout: float = 6.0) -> list[dict]:
        deadline = time.time() + timeout
        items: list[dict] = []
        while time.time() < deadline:
            items = self.client.list_items(query)
            if items:
                return items
            time.sleep(0.2)
        return items

    def test_1_ping(self) -> None:
        self.assertTrue(self.client.ping())

    def test_2_registra_texto_y_lista(self) -> None:
        marca = "portap smoke 12345"
        self._set_clipboard_text(marca)
        items = self._wait_for_item(marca)
        self.assertTrue(items, "el servicio no registró el texto copiado")
        self.assertEqual(items[0]["preview"].strip(), marca)

    def test_3_copiar_de_nuevo_fija_y_borra(self) -> None:
        self._set_clipboard_text("para fijar y borrar 777")
        items = self._wait_for_item("para fijar y borrar 777")
        self.assertTrue(items)
        uid = items[0]["uuid"]
        self.assertTrue(self.client.copy_item(uid))
        self.assertTrue(self.client.verify_item(uid))
        self.assertTrue(self.client.set_pinned(uid, True))
        self.assertTrue(self.client.list_items()[0]["pinned"])
        self.assertEqual(self.client.list_items()[0]["uses"], 1)
        self.assertTrue(self.client.set_pinned(uid, False))
        self.assertTrue(self.client.delete(uid))

    def test_4_modo_privado_no_registra(self) -> None:
        self.assertTrue(self.client.set_private(True))
        try:
            self._set_clipboard_text("no debería guardarse 9876")
            time.sleep(1.0)
            self.assertEqual(self.client.list_items("no debería guardarse"), [])
        finally:
            self.client.set_private(False)

    def test_5_estado(self) -> None:
        status = self.client.status()
        self.assertEqual(status["config_backend"], "gsettings")
        from portap import __version__

        self.assertEqual(status["version"], __version__)
        self.assertIn("count", status)
        self.assertIn("conflicts", status)
        self.assertFalse(status["private_mode"])
        self.assertTrue(status["enabled"])
        self.assertIn("xtest_available", status)
        self.assertEqual(status["max_items"], 200)

    def test_6_toggle_private(self) -> None:
        self.assertTrue(self.client.toggle_private())
        self.assertTrue(self.client.status()["private_mode"])
        self.assertFalse(self.client.toggle_private())
        self.assertFalse(self.client.status()["private_mode"])

    def test_7_export_import_dbus(self) -> None:
        self._set_clipboard_text("exportable 555")
        items = self._wait_for_item("exportable 555")
        self.assertTrue(items)
        self.client.set_pinned(items[0]["uuid"], True)
        try:
            payload = self.client.export("pinned")
            self.assertTrue(
                any(
                    str(i.get("content") or "").strip().startswith("exportable 555")
                    for i in payload["items"]
                )
            )
            result = self.client.import_data(payload, replace=False)
            self.assertEqual(result["added"], 0)
            self.assertGreaterEqual(result["updated"], 1)
        finally:
            self.client.set_pinned(items[0]["uuid"], False)
            self.client.delete(items[0]["uuid"])

    def test_7b_deshacer_borrado_y_stats(self) -> None:
        self._set_clipboard_text("deshacer 888")
        items = self._wait_for_item("deshacer 888")
        self.assertTrue(items)
        uid = items[0]["uuid"]
        self.assertTrue(self.client.delete(uid))
        self.assertEqual(self.client.list_items("deshacer 888"), [])
        self.assertTrue(self.client.undo_delete())
        restored = self.client.list_items("deshacer 888")
        self.assertTrue(restored)
        self.assertEqual(restored[0]["uuid"], uid)
        stats = self.client.stats()
        self.assertIn("text", stats)
        self.assertGreaterEqual(stats["count"], 1)
        self.assertTrue(self.client.delete(uid))

    def test_7c_privacidad_clear_on_private(self) -> None:
        from portap.config import Config

        config = Config()
        original = bool(config.get("clear-on-private"))
        try:
            self._set_clipboard_text("fijado-cp")
            pinned_item = self._wait_for_item("fijado-cp")[0]
            self.assertTrue(self.client.set_pinned(pinned_item["uuid"], True))
            self._set_clipboard_text("no-fijado-cp")
            self._wait_for_item("no-fijado-cp")
            config.set("clear-on-private", True)
            self.assertTrue(self.client.set_private(True))
            time.sleep(0.6)
            self.assertEqual(self.client.list_items("no-fijado-cp"), [])
            self.assertTrue(
                self.client.list_items("fijado-cp"),
                "los fijados se conservan al vaciar por modo privado",
            )
            self.client.set_private(False)
            self.client.set_pinned(pinned_item["uuid"], False)
            self.client.delete(pinned_item["uuid"])
        finally:
            config.set("clear-on-private", original)
            self.client.set_private(False)

    def test_7d_sincronizacion_de_fijados(self) -> None:
        from portap.config import Config

        config = Config()
        original = str(config.get("pinned-sync-dir") or "")
        sync_dir = tempfile.mkdtemp(prefix="portap-sync-")
        try:
            config.set("pinned-sync-dir", sync_dir)
            time.sleep(0.8)
            sync_file = Path(sync_dir) / "portap-pinned.json"
            self.assertTrue(sync_file.exists(), "debe crear portap-pinned.json")
            self._set_clipboard_text("para sincronizar 999")
            item = self._wait_for_item("para sincronizar 999")[0]
            self.assertTrue(self.client.set_pinned(item["uuid"], True))
            deadline = time.time() + 3
            content = ""
            while time.time() < deadline:
                content = sync_file.read_text(encoding="utf-8")
                if "para sincronizar 999" in content:
                    break
                time.sleep(0.2)
            self.assertIn("para sincronizar 999", content)

            # Cambio externo del fichero: otra máquina añade un fijado
            payload = json.loads(content)
            payload["items"].append(
                {
                    "kind": "text",
                    "content": "desde otra maquina 321",
                    "pinned": True,
                    "mime": "text/plain",
                }
            )
            sync_file.write_text(json.dumps(payload), encoding="utf-8")
            imported = self._wait_for_item("desde otra maquina 321", timeout=6)
            self.assertTrue(imported, "debe importar los fijados del fichero sincronizado")
            self.assertTrue(imported[0]["pinned"])

            for uid in (item["uuid"], imported[0]["uuid"]):
                self.client.set_pinned(uid, False)
                self.client.delete(uid)
        finally:
            config.set("pinned-sync-dir", original)
            shutil.rmtree(sync_dir, ignore_errors=True)

    def test_7e_etiquetas_por_dbus(self) -> None:
        self._set_clipboard_text("https://github.com/leonardoluxx/Portap")
        items = self._wait_for_item("github.com/leonardoluxx")
        self.assertTrue(items)
        uid = items[0]["uuid"]
        self.assertTrue(self.client.set_tags(uid, "trabajo, repo"))
        tagged = self.client.list_items("tag:trabajo")
        self.assertTrue(tagged)
        self.assertEqual(tagged[0]["tags"], ["trabajo", "repo"])
        self.assertTrue(tagged[0]["link"])
        full = self.client.get_item(uid)
        self.assertEqual(full["content"], "https://github.com/leonardoluxx/Portap")
        stats = self.client.stats()
        self.assertIn({"tag": "repo", "count": 1}, stats["tags"])
        self.client.delete(uid)

    def test_7g_perfil_de_privacidad(self) -> None:
        from portap import profiles
        from portap.config import Config

        config = Config()
        original_profiles = str(config.get("privacy-profiles") or "")
        original_active = str(config.get("active-profile") or "")
        try:
            work = profiles.new_profile(
                "PerfilPrueba", exclude_windows=["app-excluida"], private_mode=True
            )
            profiles.save_profiles(config, [work])
            self.assertFalse(self.client.status()["private_mode"])
            profiles.activate(config, "PerfilPrueba")
            deadline = time.time() + 4
            while time.time() < deadline and not self.client.status()["private_mode"]:
                time.sleep(0.15)
            status = self.client.status()
            self.assertTrue(status["private_mode"])
            self.assertEqual(status["active_profile"], "PerfilPrueba")
            profiles.activate(config, "off")
            deadline = time.time() + 4
            while time.time() < deadline and self.client.status()["private_mode"]:
                time.sleep(0.15)
            self.assertFalse(
                self.client.status()["private_mode"],
                "al quitar el perfil se apaga el modo privado que activó",
            )
        finally:
            config.set("privacy-profiles", original_profiles)
            config.set("active-profile", original_active)
            self.client.set_private(False)

    def test_7f_optimizar(self) -> None:
        result = self.client.optimize()
        self.assertIn("removed", result)
        self.assertIn("db_size_bytes", result)
        self.assertGreaterEqual(result["db_size_bytes"], 0)

    def test_7h_editar_perfil_activo_aplica_modo_privado(self) -> None:
        from portap import profiles
        from portap.config import Config

        config = Config()
        original_profiles = str(config.get("privacy-profiles") or "")
        original_active = str(config.get("active-profile") or "")
        try:
            profile = profiles.new_profile("PerfilEditable", private_mode=True)
            profiles.save_profiles(config, [profile])
            profiles.activate(config, profile["id"])
            deadline = time.time() + 4
            while time.time() < deadline and not self.client.status()["private_mode"]:
                time.sleep(0.15)
            self.assertTrue(self.client.status()["private_mode"])
            # Editar el perfil activo para que ya no active el modo privado:
            # se apaga solo, sin cambiar de perfil.
            profile["private-mode"] = False
            profiles.save_profiles(config, [profile])
            deadline = time.time() + 4
            while time.time() < deadline and self.client.status()["private_mode"]:
                time.sleep(0.15)
            self.assertFalse(
                self.client.status()["private_mode"],
                "al quitar el modo privado del perfil activo debe apagarse",
            )
            # Y volver a activarlo en el perfil lo enciende de nuevo
            profile["private-mode"] = True
            profiles.save_profiles(config, [profile])
            deadline = time.time() + 4
            while time.time() < deadline and not self.client.status()["private_mode"]:
                time.sleep(0.15)
            self.assertTrue(self.client.status()["private_mode"])
            # El modo privado manual no lo pisa un perfil que no lo activa
            profiles.activate(config, "off")
            self.client.set_private(True)
            profile["private-mode"] = False
            profiles.save_profiles(config, [profile])
            profiles.activate(config, profile["id"])
            time.sleep(0.6)
            self.assertTrue(
                self.client.status()["private_mode"],
                "un perfil sin modo privado no debe apagar el modo privado manual",
            )
        finally:
            config.set("privacy-profiles", original_profiles)
            config.set("active-profile", original_active)
            self.client.set_private(False)

    def test_7i_import_invalido_da_error_del_servicio(self) -> None:
        from portap.client import DaemonError

        with self.assertRaises(DaemonError) as ctx:
            self.client.import_data({"foo": 1})
        self.assertIn("items", str(ctx.exception))

    def test_7j_editar_texto_por_dbus(self) -> None:
        marker = f"editable-{int(time.time() * 1000)}"
        self._set_clipboard_text(f"{marker}-original")
        items = self._wait_for_item(f"{marker}-original")
        self.assertTrue(items, "no se capturó el texto base")
        uid = items[0]["uuid"]
        self.client.set_tags(uid, "trabajo")
        self.assertTrue(self.client.set_pinned(uid, True))
        result = self.client.update_text(uid, f"{marker}-editado")
        self.assertEqual(result, {"ok": True, "reason": "ok"})
        editados = self._wait_for_item(f"{marker}-editado")
        self.assertEqual(editados[0]["uuid"], uid)
        self.assertEqual(editados[0]["tags"], ["trabajo"])
        self.assertTrue(editados[0]["pinned"])
        self.assertEqual(self._wait_for_item(f"{marker}-original"), [])
        # mismo texto: no es error ni duplicado
        self.assertEqual(
            self.client.update_text(uid, f"{marker}-editado"),
            {"ok": True, "reason": "ok"},
        )
        # vacío y duplicado
        self.assertEqual(
            self.client.update_text(uid, "   "),
            {"ok": False, "reason": "vacio"},
        )
        self._set_clipboard_text(f"{marker}-otro")
        self.assertTrue(self._wait_for_item(f"{marker}-otro"))
        self.assertEqual(
            self.client.update_text(uid, f"{marker}-otro"),
            {"ok": False, "reason": "duplicado"},
        )
        self.assertEqual(
            self.client.update_text("no-existe", "x"),
            {"ok": False, "reason": "no-existe"},
        )
        self.client.delete(uid)

    def test_8_ajuste_en_vivo_poda(self) -> None:
        from portap.config import Config

        config = Config()
        original = int(config.get("max-items"))
        try:
            for i in range(6):
                self._set_clipboard_text(f"poda en vivo {i}")
                time.sleep(0.25)
            config.set("max-items", 3)
            deadline = time.time() + 4
            while time.time() < deadline and self.client.status()["count"] > 3:
                time.sleep(0.2)
            self.assertLessEqual(self.client.status()["count"], 3)
        finally:
            config.set("max-items", original)


if __name__ == "__main__":
    unittest.main(verbosity=2)
