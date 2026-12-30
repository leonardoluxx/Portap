"""Regresiones de la auditoría de bugs (1.7.2)."""

from __future__ import annotations

import contextlib
import io
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))

SKIP_X = os.environ.get("DISPLAY") is None


def _gtk():
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GdkPixbuf, GLib, Gtk

    Gtk.init_check(sys.argv[:1])
    return Gtk, Gdk, GLib, GdkPixbuf


class HighlightMarkupTest(unittest.TestCase):
    def test_no_rompe_entidades_de_pango(self) -> None:
        from portap.panel import highlight_markup

        # Buscar «amp» o «a» no debe colarse dentro de «&amp;»
        self.assertEqual(highlight_markup("a & b < c", "amp"), "a &amp; b &lt; c")
        self.assertEqual(highlight_markup("a & b", "a"), "<b>a</b> &amp; b")
        self.assertEqual(highlight_markup("x < y", "lt"), "x &lt; y")
        # resaltado normal, mayúsculas/minúsculas y escapes
        self.assertEqual(
            highlight_markup("hola HOLA & adiós", "hola &"),
            "<b>hola</b> <b>HOLA</b> <b>&amp;</b> adiós",
        )

    def test_markup_valido_para_pango(self) -> None:
        from portap.panel import highlight_markup

        Gtk, _, GLib, _ = _gtk()
        avisos: list[str] = []
        handler = GLib.log_set_handler(
            "Pango",
            GLib.LogLevelFlags.LEVEL_CRITICAL | GLib.LogLevelFlags.LEVEL_WARNING,
            lambda _d, _lvl, msg, _data: avisos.append(msg),
            None,
        )
        try:
            label = Gtk.Label()
            for text in ("a & b < c", "x > y & z", "sin nada", "<b>ya escapado</b>"):
                for query in ("a", "amp", "lt", "hola", "&", "b"):
                    label.set_markup(highlight_markup(text, query))
            label.destroy()
        finally:
            GLib.log_remove_handler("Pango", handler)
        self.assertEqual(avisos, [])


class ConfigGetTest(unittest.TestCase):
    def test_default_para_clave_desconocida(self) -> None:
        from portap.config import Config

        config = Config()
        self.assertIsNone(config.get("clave-inexistente", None))
        self.assertEqual(config.get("clave-inexistente", "x"), "x")
        with self.assertRaises(KeyError):
            config.get("clave-inexistente")


class CliExitCodeTest(unittest.TestCase):
    def _run(self, argv, **fake_methods):
        from portap import cli

        fake = mock.MagicMock()
        for name, value in fake_methods.items():
            getattr(fake, name).return_value = value
        out = io.StringIO()
        with mock.patch.object(cli, "DaemonClient", return_value=fake):
            with contextlib.redirect_stdout(out):
                code = cli.main(argv)
        return code, out.getvalue()

    def test_fallos_devuelven_1(self) -> None:
        cases = [
            (["copy", "u"], {"copy_item": False}),
            (["pin", "u"], {"set_pinned": False}),
            (["unpin", "u"], {"set_pinned": False}),
            (["tag", "u", "x"], {"set_tags": False}),
            (["delete", "u"], {"delete": False}),
            (["clear"], {"clear_all": False}),
            (["private", "on"], {"set_private": False}),
        ]
        for argv, methods in cases:
            with self.subTest(argv=argv):
                code, output = self._run(argv, **methods)
                self.assertEqual(code, 1, output)
                self.assertIn("falló", output)

    def test_exitos_devuelven_0(self) -> None:
        code, output = self._run(["copy", "u"], copy_item=True)
        self.assertEqual(code, 0)
        self.assertIn("copiado", output)
        code, output = self._run(["undo"], undo_delete=True)
        self.assertEqual(code, 0)
        self.assertIn("deshecho", output)
        code, output = self._run(["undo"], undo_delete=False)
        self.assertEqual(code, 1)
        self.assertIn("nada que deshacer", output)

    def test_profile_edit_acepta_name(self) -> None:
        from portap.cli import build_parser

        args = build_parser().parse_args(["profile-edit", "perfil", "--name", "nuevo"])
        self.assertEqual(args.new_name, "nuevo")
        args = build_parser().parse_args(
            ["profile-edit", "perfil", "--name-new", "otro"]
        )
        self.assertEqual(args.new_name, "otro")


class CliFilesTest(unittest.TestCase):
    def _run_capture(self, argv, **methods):
        from portap import cli

        fake = mock.MagicMock()
        for name, value in methods.items():
            if isinstance(value, Exception):
                getattr(fake, name).side_effect = value
            else:
                getattr(fake, name).return_value = value
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(cli, "DaemonClient", return_value=fake):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = cli.main(argv)
        return code, out.getvalue() + err.getvalue()

    def test_export_con_ruta_invalida(self) -> None:
        code, output = self._run_capture(
            ["export", "/no/existe/portap.json"],
            export={"format": "portap", "items": []},
        )
        self.assertEqual(code, 1)
        self.assertIn("no se pudo escribir", output)

    def test_import_fichero_inexistente_o_json_invalido(self) -> None:
        code, output = self._run_capture(["import", "/no/existe/x.json"])
        self.assertEqual(code, 1)
        self.assertIn("no se pudo leer", output)
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
            handle.write("{ esto no es json")
            broken = handle.name
        try:
            code, output = self._run_capture(["import", broken])
            self.assertEqual(code, 1)
            self.assertIn("no se pudo leer", output)
        finally:
            os.unlink(broken)

    def test_import_rechazado_por_el_servicio(self) -> None:
        from portap.client import DaemonError

        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
            handle.write('{"foo": 1}')
            path = handle.name
        try:
            code, output = self._run_capture(
                ["import", path], import_data=DaemonError("fichero sin lista 'items'")
            )
            self.assertEqual(code, 1)
            self.assertIn("fichero sin lista", output)
            code, output = self._run_capture(
                ["import", path], import_data={"added": 1, "updated": 0, "skipped": 0}
            )
            self.assertEqual(code, 0)
            self.assertIn("added", output)
        finally:
            os.unlink(path)

    def test_daemon_error_es_subclase_de_unavailable(self) -> None:
        from portap.client import DaemonError, DaemonUnavailable

        self.assertTrue(issubclass(DaemonError, DaemonUnavailable))


class StorageUpdateTextTest(unittest.TestCase):
    def test_editar_texto_conserva_metadatos(self) -> None:
        from portap import storage as storage_module

        with tempfile.TemporaryDirectory() as tmp:
            storage = storage_module.Storage(Path(tmp))
            item, _ = storage.add_text("original", source="firefox", tags="trabajo")
            uid = item["uuid"]
            storage.touch(uid)
            storage.set_pinned(uid, True)
            before = storage.get(uid)
            time.sleep(0.02)
            ok, reason = storage.update_text(uid, "texto editado")
            self.assertTrue(ok)
            self.assertEqual(reason, "ok")
            after = storage.get(uid)
            self.assertEqual(after["content"], "texto editado")
            self.assertEqual(after["bytes"], len("texto editado".encode("utf-8")))
            self.assertEqual(after["hash"], storage._hash("text", b"texto editado"))
            self.assertEqual(after["mime"], "text/plain")
            self.assertGreater(after["updated_at"], before["updated_at"])
            # se conservan uuid, creación, fijado, etiquetas, usos y origen
            self.assertEqual(after["uuid"], uid)
            self.assertEqual(after["created_at"], before["created_at"])
            self.assertEqual(after["pinned"], 1)
            self.assertEqual(after["tags"], "trabajo")
            self.assertEqual(after["uses"], before["uses"])
            self.assertEqual(after["source"], "firefox")
            # la búsqueda encuentra el texto nuevo y no el viejo
            self.assertEqual(len(storage.list_items("editado")), 1)
            self.assertEqual(len(storage.list_items("original")), 0)
            storage.close()

    def test_editar_texto_validaciones(self) -> None:
        from portap import storage as storage_module

        with tempfile.TemporaryDirectory() as tmp:
            storage = storage_module.Storage(Path(tmp))
            first, _ = storage.add_text("uno")
            second, _ = storage.add_text("dos")
            image, _ = storage.add_image(b"\x89PNG\r\n\x1a\nfalso", 4, 4)
            self.assertEqual(storage.update_text(first["uuid"], "uno"), (True, "ok"))
            self.assertEqual(storage.update_text("nope", "x"), (False, "no-existe"))
            self.assertEqual(storage.update_text(image["uuid"], "x"), (False, "no-texto"))
            self.assertEqual(storage.update_text(first["uuid"], "   "), (False, "vacio"))
            self.assertEqual(
                storage.update_text(first["uuid"], "dos"), (False, "duplicado")
            )
            self.assertEqual(storage.get(first["uuid"])["content"], "uno")
            # el duplicado no altera la otra entrada
            self.assertEqual(storage.get(second["uuid"])["content"], "dos")
            storage.close()


class ShortcutAccelTest(unittest.TestCase):
    def test_normaliza_modificadores(self) -> None:
        from portap.keybindings import accel_to_human, binding_to_accel

        self.assertEqual(binding_to_accel("Ctrl+V"), "<Control>v")
        self.assertEqual(binding_to_accel("Ctrl+Shift+V"), "<Control><Shift>v")
        self.assertEqual(binding_to_accel("Super+V"), "<Super>v")
        self.assertEqual(binding_to_accel("Alt+F2"), "<Alt>F2")
        self.assertEqual(binding_to_accel("<Super>v"), "<Super>v")
        self.assertEqual(accel_to_human("<Control>v"), "Ctrl+V")
        self.assertEqual(accel_to_human("<Super>v"), "Super+V")


class StorageRestoreImageTest(unittest.TestCase):
    def test_restaurar_imagen_con_hash_existente_no_deja_huerfanos(self) -> None:
        from portap import storage as storage_module

        png = b"\x89PNG\r\n\x1a\n" + b"contenido-falso"
        with tempfile.TemporaryDirectory() as tmp:
            storage = storage_module.Storage(Path(tmp))
            first, _ = storage.add_image(png, 10, 10)
            uid1 = first["uuid"]
            snapshot = storage.get(uid1)
            storage.delete(uid1)
            # El mismo contenido se vuelve a añadir con otra uuid
            second, _ = storage.add_image(png, 10, 10)
            self.assertNotEqual(second["uuid"], uid1)
            # Restaurar la entrada borrada choca con el hash UNIQUE
            self.assertTrue(storage.restore(snapshot, png))
            # No deben quedar ficheros de la uuid restaurada sin fila en la BD
            self.assertFalse((storage.images_dir / f"{uid1}.enc").exists())
            self.assertEqual(
                len(list(storage.images_dir.glob("*.enc"))),
                storage.count(),
            )
            # El contenido existente sigue intacto
            self.assertTrue((storage.images_dir / f"{second['uuid']}.enc").exists())
            self.assertEqual(storage.read_image_bytes(second["uuid"]), png)
            storage.close()


@unittest.skipIf(SKIP_X, "requiere $DISPLAY")
class X11PidTest(unittest.TestCase):
    def test_pid_de_ventana(self) -> None:
        from portap import x11

        Gtk, _, GLib, _ = _gtk()
        window = Gtk.Window()
        window.set_default_size(80, 60)
        window.show_all()
        deadline = time.time() + 1.5
        while time.time() < deadline:
            while Gtk.events_pending():
                Gtk.main_iteration_do(False)
            time.sleep(0.02)
        gdk_window = window.get_window()
        info = x11.window_info(int(gdk_window.get_xid()))
        self.assertEqual(info.pid, os.getpid())
        window.destroy()


@unittest.skipIf(SKIP_X, "requiere $DISPLAY")
class SettingsDestroyTest(unittest.TestCase):
    def test_destruir_ventana_no_deja_avisos_gtk(self) -> None:
        from portap.config import Config
        from portap.settings_window import SettingsWindow

        Gtk, _, GLib, _ = _gtk()
        avisos: list[str] = []
        handler = GLib.log_set_handler(
            "Gtk",
            GLib.LogLevelFlags.LEVEL_CRITICAL | GLib.LogLevelFlags.LEVEL_WARNING,
            lambda _d, _lvl, msg, _data: avisos.append(msg),
            None,
        )
        try:
            window = SettingsWindow()
            window.show_all()
            window.destroy()
            config = Config()
            old = config.get("corner-radius")
            try:
                config.set("corner-radius", 14)
                for _ in range(40):
                    while Gtk.events_pending():
                        Gtk.main_iteration_do(False)
            finally:
                config.set("corner-radius", old)
        finally:
            GLib.log_remove_handler("Gtk", handler)
        self.assertEqual(avisos, [])


@unittest.skipIf(SKIP_X, "requiere $DISPLAY")
class PanelBugfixesTest(unittest.TestCase):
    def _panel(self):
        from portap.panel import PanelWindow
        from tests.test_panel_rows import FakeClient, _item

        window = PanelWindow()
        window.client = FakeClient([_item("a", "uno"), _item("b", "dos")])
        return window

    def test_busqueda_recordada(self) -> None:
        from portap import i18n
        from portap.config import Config

        Gtk, _, GLib, _ = _gtk()
        config = Config()
        old = bool(config.get("remember-search"))
        try:
            config.set("remember-search", True)
            window = self._panel()
            window.show_panel()
            for _ in range(20):
                while Gtk.events_pending():
                    Gtk.main_iteration_do(False)
            window.search.set_text("uno")
            for _ in range(20):
                while Gtk.events_pending():
                    Gtk.main_iteration_do(False)
            time.sleep(0.15)
            while Gtk.events_pending():
                Gtk.main_iteration_do(False)
            self.assertEqual(window._last_query, "uno")
            window.hide_panel(animate=False)
            window.show_panel()
            self.assertEqual(window.search.get_text(), "uno")
            window.destroy()
        finally:
            config.set("remember-search", old)
            i18n.set_language(config.language())

    def test_hide_undo_no_pierde_el_refresco_agrupado(self) -> None:
        _, _, GLib, _ = _gtk()
        window = self._panel()
        window.schedule_refresh(500)
        source = window._refresh_source
        self.assertNotEqual(source, 0)
        window._hide_undo()
        self.assertEqual(window._refresh_source, source)
        GLib.source_remove(source)
        window._refresh_source = 0
        window.destroy()

    def test_mensaje_vaciado_segun_fijados_protegidos(self) -> None:
        from portap.config import Config

        config = Config()
        old = bool(config.get("pinned-survive-clear"))
        window = self._panel()
        status = {"count": 5, "pinned_count": 2}
        try:
            config.set("pinned-survive-clear", True)
            message = window._clear_confirmation_message(status)
            self.assertIn("3 elementos", message)
            self.assertIn("se conservan", message)
            config.set("pinned-survive-clear", False)
            message = window._clear_confirmation_message(status)
            self.assertIn("5 elementos", message)
            self.assertIn("también", message)
            self.assertNotIn("se conservan", message)
        finally:
            config.set("pinned-survive-clear", old)
            window.destroy()

    def test_menu_editar_texto_solo_en_textos(self) -> None:
        from portap.panel import PanelWindow
        from tests.test_panel_rows import FakeClient, _item

        window = PanelWindow()
        texto = _item("a", "hola")
        imagen = _item("b", "imagen")
        imagen.update({"kind": "image", "preview": "", "width": 10, "height": 10})
        window.client = FakeClient([texto, imagen])
        window.refresh()
        row_texto = window._make_row(texto)
        row_imagen = window._make_row(imagen)

        def labels(menu):
            return [
                child.get_label()
                for child in menu.get_children()
                if hasattr(child, "get_label")
            ]

        menu_texto = window._build_row_menu(texto, row_texto)
        self.assertIn("Editar texto…", labels(menu_texto))
        menu_imagen = window._build_row_menu(imagen, row_imagen)
        self.assertNotIn("Editar texto…", labels(menu_imagen))
        self.assertIn("Etiquetas…", labels(menu_imagen))
        menu_texto.destroy()
        menu_imagen.destroy()
        window.destroy()

    def test_aplicar_edicion_de_texto(self) -> None:
        from portap.panel import PanelWindow
        from tests.test_panel_rows import FakeClient, _item

        window = PanelWindow()
        client = FakeClient([_item("a", "viejo"), _item("b", "otro")])
        window.client = client
        window.refresh()
        self.assertTrue(window._apply_text_edit("a", "nuevo texto"))
        self.assertEqual(client.updated, ("a", "nuevo texto"))
        self.assertEqual(window._items[0]["preview"], "nuevo texto")
        self.assertTrue(window._apply_text_edit("a", "más"))
        self.assertEqual(window._items[0]["preview"], "más")
        # error del servicio: avisa y no refresca con datos falsos
        client.update_result = {"ok": False, "reason": "duplicado"}
        avisos = []
        window._notify = lambda summary, body: avisos.append((summary, body))
        self.assertFalse(window._apply_text_edit("a", "otro"))
        self.assertEqual(
            avisos[-1],
            ("No se pudo guardar el texto", "Ya existe otro elemento con ese mismo texto."),
        )
        window.destroy()

    def test_menu_abierto_no_oculta_el_panel(self) -> None:
        from portap.panel import PanelWindow
        from tests.test_panel_rows import FakeClient, _item

        Gtk, _, GLib, _ = _gtk()
        window = PanelWindow()
        window.client = FakeClient([_item("a", "hola")])
        window.show_panel()
        for _ in range(20):
            while Gtk.events_pending():
                Gtk.main_iteration_do(False)
        row = window._rows[0]
        item = window._items[0]
        window._popup_row_menu(row, item, None)
        self.assertTrue(window._menu_open)
        # el foco se va al menú: el panel no debe ocultarse
        self.assertFalse(window._on_focus_out(window, None))
        self.assertEqual(window._focus_out_source, 0)
        self.assertFalse(window._hide_if_inactive())
        self.assertTrue(window.get_visible())
        menu = window._row_menu
        self.assertIsNotNone(menu)
        window._on_row_menu_closed(menu)
        self.assertFalse(window._menu_open)
        self.assertIsNone(window._row_menu)
        for _ in range(30):
            while Gtk.events_pending():
                Gtk.main_iteration_do(False)
        window.destroy()

    def test_menu_cerrado_con_clic_fuera_oculta_el_panel(self) -> None:
        from portap.panel import PanelWindow
        from tests.test_panel_rows import FakeClient, _item

        Gtk, _, GLib, _ = _gtk()
        window = PanelWindow()
        window.client = FakeClient([_item("a", "hola")])
        window.show_panel()
        for _ in range(20):
            while Gtk.events_pending():
                Gtk.main_iteration_do(False)
        window.is_active = lambda: True
        window._pointer_inside_panel = lambda: False
        window._check_after_menu()
        self.assertFalse(window.get_visible())
        # con el puntero dentro del panel, sigue abierto
        window.show_panel()
        window.is_active = lambda: True
        window._pointer_inside_panel = lambda: True
        window._check_after_menu()
        self.assertTrue(window.get_visible())
        window.destroy()

    def test_cambio_de_idioma_en_caliente(self) -> None:
        from portap import i18n

        window = self._panel()
        old = i18n.get_language()
        try:
            i18n.set_language("en")
            window._apply_language()
            self.assertEqual(window.search.get_placeholder_text(), "Search history…")
            self.assertEqual(
                window.private_button.get_tooltip_text(),
                "Private mode (pauses recording)",
            )
            self.assertEqual(window.close_button.get_tooltip_text(), "Close (Esc)")
            self.assertEqual(window.undo_button.get_label(), "Undo")
            self.assertEqual(
                window.drag_handle.get_tooltip_text(), "Drag to move the panel"
            )
        finally:
            i18n.set_language(old)
            window._apply_language()
            window.destroy()


if __name__ == "__main__":
    unittest.main()
