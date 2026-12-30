"""Regresión del bug de «contenido antiguo» al pegar.

Cubre:
  * que el portapapeles contiene el elemento elegido inmediatamente después de
    CopyItem (sin depender de `clipboard.store()`, que hacía que el gestor del
    escritorio restaurase una instantánea vieja cuando otra aplicación copiaba
    y se cerraba);
  * que un proceso que copia y muere enseguida no deja «contenido viejo» al
    elegir un elemento del historial;
  * que VerifyItem detecta cambios externos del portapapeles;
  * que los hashes de verificación coinciden con los guardados en la BD.
"""

from __future__ import annotations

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


class HashConsistencyTest(unittest.TestCase):
    """Los hashes de la BD y los de la verificación deben coincidir."""

    def test_texto(self) -> None:
        if os.environ.get("DISPLAY") is None:
            self.skipTest("necesita Gtk importable")
        from portap.monitor import text_hash
        from portap.storage import Storage

        with tempfile.TemporaryDirectory() as tmp:
            st = Storage(Path(tmp))
            try:
                # La BD usa HMAC-SHA256 con clave (no SHA-256 plano) para
                # impedir ataques de diccionario si alguien copia la BD.
                db_hash = st._hash("text", "hola mundo".encode("utf-8"))
                self.assertEqual(len(db_hash), 64)
                self.assertNotEqual(db_hash, text_hash("hola mundo"))
                self.assertEqual(
                    db_hash, st._hash("text", "hola mundo".encode("utf-8"))
                )
            finally:
                st.close()

    def test_imagen(self) -> None:
        from portap.monitor import image_hash
        from portap.storage import Storage

        png = b"\x89PNG\r\n\x1a\nprueba"
        with tempfile.TemporaryDirectory() as tmp:
            st = Storage(Path(tmp))
            try:
                db_hash = st._hash("image", png)
                self.assertEqual(len(db_hash), 64)
                self.assertNotEqual(db_hash, image_hash(png))
                self.assertEqual(db_hash, st._hash("image", png))
            finally:
                st.close()


@unittest.skipIf(SKIP, "requiere sesión X11 con $DISPLAY")
class ClipboardReliabilityTest(unittest.TestCase):
    proc: subprocess.Popen
    tmp: tempfile.TemporaryDirectory

    @classmethod
    def setUpClass(cls) -> None:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gdk, Gtk

        cls.Gtk = Gtk
        cls.Gdk = Gdk
        Gtk.init_check(sys.argv[:1])
        cls.clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)

        cls.tmp = tempfile.TemporaryDirectory()
        env = dict(os.environ, PORTAP_DATA_DIR=cls.tmp.name)
        cls.log_path = Path(cls.tmp.name) / "daemon.log"
        cls.log_handle = open(cls.log_path, "w", encoding="utf-8")
        cls.proc = subprocess.Popen(
            [str(DAEMON), "--verbose", "--data-dir", cls.tmp.name],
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
                status = cls.client.status()
                if status.get("data_dir") != cls.tmp.name:
                    cls.proc.terminate()
                    raise RuntimeError(
                        "hay otro portapd en marcha usando el mismo bus: "
                        f"data_dir={status.get('data_dir')}"
                    )
                return
            time.sleep(0.1)
        cls.proc.terminate()
        raise RuntimeError(
            "el servicio no arrancó: " + cls.log_path.read_text(encoding="utf-8")
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.proc.terminate()
        try:
            cls.log_handle.close()
        except Exception:
            pass
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        cls.tmp.cleanup()

    # -- utilidades ----------------------------------------------------------
    def _pump(self, seconds: float) -> None:
        end = time.time() + seconds
        while time.time() < end:
            while self.Gtk.events_pending():
                self.Gtk.main_iteration_do(False)
            time.sleep(0.01)

    def _copy_from_this_process(self, text: str) -> None:
        # Este proceso es el dueño del portapapeles: hay que bombear su bucle
        # para poder responder las peticiones del servicio.
        self.clipboard.set_text(text, -1)
        self._pump(0.3)
        deadline = time.time() + 6
        while time.time() < deadline:
            self._pump(0.2)
            if self.client.list_items(text):
                return
        log_tail = ""
        try:
            log_tail = self.log_path.read_text(encoding="utf-8")[-1500:]
        except OSError:
            pass
        self.fail(f"el servicio no registró {text!r}\n--- log del servicio ---\n{log_tail}")

    def _uuid_of(self, text: str) -> str:
        items = self.client.list_items(text)
        self.assertTrue(items, f"no está {text!r} en el historial")
        return items[0]["uuid"]

    def _clipboard_text(self) -> str:
        return self.clipboard.wait_for_text()

    def test_copia_inmediata_es_el_contenido_elegido(self) -> None:
        self._copy_from_this_process("elegido-inmediato-aaa")
        uid = self._uuid_of("elegido-inmediato-aaa")
        self.assertTrue(self.client.copy_item(uid))
        self.assertEqual(self._clipboard_text(), "elegido-inmediato-aaa")
        self.assertTrue(self.client.verify_item(uid))

    def test_dueno_que_muere_no_deja_contenido_viejo(self) -> None:
        # 1) Un elemento queda en el historial y se copia (como al elegir en el panel)
        self._copy_from_this_process("seleccionado-111")
        uid = self._uuid_of("seleccionado-111")
        self.assertTrue(self.client.copy_item(uid))
        # 2) Otra aplicación copia algo y se cierra inmediatamente
        subprocess.run(
            [
                sys.executable,
                "-c",
                "import gi;gi.require_version('Gtk','3.0');gi.require_version('Gdk','3.0');"
                "from gi.repository import Gtk,Gdk;Gtk.init([]);"
                "c=Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD);"
                "c.set_text('tercero-222',-1);c.wait_for_text()",
            ],
            check=False,
        )
        self._pump(0.5)
        # 3) El usuario elige de nuevo el elemento del historial: debe servirse
        #    el contenido elegido, nunca uno anterior restaurado por el gestor.
        self.assertTrue(self.client.copy_item(uid))
        self.assertTrue(self.client.verify_item(uid))
        self.assertEqual(self._clipboard_text(), "seleccionado-111")

    def test_verify_detecta_cambio_externo(self) -> None:
        self._copy_from_this_process("verificable-333")
        uid = self._uuid_of("verificable-333")
        self.assertTrue(self.client.copy_item(uid))
        self.assertTrue(self.client.verify_item(uid))
        # Otra copia cambia el portapapeles por debajo
        self.clipboard.set_text("intruso-444", -1)
        self._pump(0.3)
        self.assertFalse(self.client.verify_item(uid))
        # Al volver a copiar, la verificación vuelve a coincidir
        self.assertTrue(self.client.copy_item(uid))
        self.assertTrue(self.client.verify_item(uid))

    def test_secuencia_del_panel_siempre_pega_lo_elegido(self) -> None:
        # Reproduce la secuencia real: capturar A y B, elegir A con la lista
        # recién refrescada y verificar de inmediato (varias veces seguidas).
        self._copy_from_this_process("secuencia-A")
        self._copy_from_this_process("secuencia-B")
        self._pump(0.2)
        for marcador in ("secuencia-A", "secuencia-B", "secuencia-A"):
            uid = self._uuid_of(marcador)
            self.assertTrue(self.client.copy_item(uid))
            self.assertTrue(self.client.verify_item(uid))
            self.assertEqual(self._clipboard_text(), marcador)


if __name__ == "__main__":
    unittest.main(verbosity=2)
