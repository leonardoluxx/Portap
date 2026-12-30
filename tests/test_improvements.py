"""Mejoras de la 1.1: app de origen, operadores de búsqueda, deshacer,
bandeja del sistema, retardo de pegado y acciones nuevas de Ajustes."""

from __future__ import annotations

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

from portap import doctor  # noqa: E402
from portap.config import DEFAULTS, TYPES  # noqa: E402
from portap.settings_spec import CATEGORIES, all_config_keys  # noqa: E402
from portap.storage import (  # noqa: E402
    Storage,
    is_url,
    normalize_tags,
    parse_query,
    split_tags,
)


class QueryOperatorsTest(unittest.TestCase):
    def test_parse_query(self) -> None:
        filters, text = parse_query("hola is:image in:firefox mundo")
        self.assertEqual(filters["kinds"], ["image"])
        self.assertEqual(filters["sources"], ["firefox"])
        self.assertEqual(text, "hola mundo")

    def test_operadores_en_espanol_y_pinned(self) -> None:
        filters, text = parse_query("is:texto is:pinned")
        self.assertEqual(filters["kinds"], ["text"])
        self.assertTrue(filters["pinned"])
        self.assertEqual(text, "")

    def test_operadores_de_fecha(self) -> None:
        now = 1_800_000_000.0
        filters, text = parse_query("after:3d before:2026-01-01", now=now)
        self.assertEqual(text, "")
        self.assertAlmostEqual(filters["after"], now - 3 * 86400, places=1)
        self.assertIsNotNone(filters["before"])
        # is:today fija el inicio del día actual; si hay otro after:, gana el mayor
        today_filters, _ = parse_query("is:today", now=now)
        self.assertLessEqual(today_filters["after"], now)
        combined, _ = parse_query("after:3d is:today", now=now)
        self.assertGreaterEqual(combined["after"], today_filters["after"])

    def test_is_week_y_desde_hasta(self) -> None:
        now = 1_800_000_000.0
        filters, _ = parse_query("is:week", now=now)
        self.assertAlmostEqual(filters["after"], now - 7 * 86400, places=1)
        filters, _ = parse_query("desde:24h hasta:1h", now=now)
        self.assertAlmostEqual(filters["after"], now - 86400, places=1)
        self.assertAlmostEqual(filters["before"], now - 3600, places=1)

    def test_fecha_invalida_es_texto(self) -> None:
        _filters, text = parse_query("after:mañana")
        self.assertEqual(text, "after:mañana")

    def test_operador_desconocido_es_texto(self) -> None:
        filters, text = parse_query("is:raro whatever")
        self.assertEqual(filters["kinds"], [])
        self.assertEqual(text, "is:raro whatever")


class TagsAndLinksTest(unittest.TestCase):
    def test_normalizar_etiquetas(self) -> None:
        self.assertEqual(normalize_tags("Trabajo, ideas , trabajo;  ojo"), "trabajo,ideas,ojo")
        self.assertEqual(normalize_tags(["Uno", "dos", "uno"]), "uno,dos")
        self.assertEqual(normalize_tags("a" * 80)[:3], "aaa")
        self.assertLessEqual(len(normalize_tags("a" * 80)), 40)
        self.assertEqual(normalize_tags(""), "")
        self.assertEqual(len(normalize_tags(",".join(f"t{i}" for i in range(30))).split(",")), 12)
        self.assertEqual(split_tags("uno,dos"), ["uno", "dos"])

    def test_es_url(self) -> None:
        self.assertTrue(is_url("https://github.com/leonardoluxx/Portap"))
        self.assertTrue(is_url("http://ejemplo.com"))
        self.assertFalse(is_url("hola mundo"))
        self.assertFalse(is_url("mira https://ejemplo.com"))
        self.assertFalse(is_url(""))

    def test_operadores_tag_y_link(self) -> None:
        filters, text = parse_query("tag:Trabajo in:firefox is:link")
        self.assertEqual(filters["tags"], ["trabajo"])
        self.assertEqual(filters["sources"], ["firefox"])
        self.assertTrue(filters["link"])
        self.assertEqual(text, "")
        filters, _ = parse_query("etiqueta:ideas")
        self.assertEqual(filters["tags"], ["ideas"])


class StorageImprovementsTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.storage = Storage(Path(self._tmp.name))

    def tearDown(self) -> None:
        self.storage.close()
        self._tmp.cleanup()

    def test_guarda_y_filtra_por_origen(self) -> None:
        item, _ = self.storage.add_text("desde el navegador", source="firefox")
        self.storage.add_text("desde el editor", source="gedit")
        self.assertEqual(self.storage.to_public(item)["source"], "firefox")
        found = self.storage.list_items("in:firefox")
        self.assertEqual([i["content"] for i in found], ["desde el navegador"])
        # el texto libre también busca por origen
        self.assertEqual(len(self.storage.list_items("gedit")), 1)
        self.assertEqual(len(self.storage.list_items("in:nada")), 0)

    def test_filtros_por_tipo_y_fijados(self) -> None:
        texto, _ = self.storage.add_text("texto plano")
        self.storage.add_image(b"\x89PNG\r\n\x1a\nxx", 2, 2)
        self.storage.set_pinned(texto["uuid"], True)
        self.assertEqual(len(self.storage.list_items("is:text")), 1)
        self.assertEqual(len(self.storage.list_items("is:image")), 1)
        self.assertEqual(len(self.storage.list_items("is:pinned")), 1)
        self.assertEqual(len(self.storage.list_items("is:text is:pinned")), 1)
        self.assertEqual(len(self.storage.list_items("is:image is:pinned")), 0)

    def test_deshacer_texto_conserva_fijado_y_fechas(self) -> None:
        item, _ = self.storage.add_text("importante", source="firefox")
        self.storage.set_pinned(item["uuid"], True)
        row = self.storage.get(item["uuid"])
        self.assertTrue(self.storage.delete(item["uuid"]))
        self.assertIsNone(self.storage.get(item["uuid"]))
        self.assertTrue(self.storage.restore(row))
        restored = self.storage.get(item["uuid"])
        self.assertEqual(restored["content"], "importante")
        self.assertEqual(restored["pinned"], 1)
        self.assertEqual(restored["source"], "firefox")
        self.assertAlmostEqual(restored["created_at"], row["created_at"], places=3)

    def test_deshacer_imagen_recupera_ficheros(self) -> None:
        png = b"\x89PNG\r\n\x1a\nimagen"
        item, _ = self.storage.add_image(png, 10, 10, thumb_png=b"thumb")
        row = self.storage.get(item["uuid"])
        png_bytes = self.storage.read_image_bytes(item["uuid"])
        thumb_bytes = self.storage.read_thumb_bytes(item["uuid"])
        self.storage.delete(item["uuid"])
        self.assertIsNone(self.storage.image_path(item["uuid"]))
        self.assertTrue(self.storage.restore(row, png_bytes, thumb_bytes))
        self.assertTrue(self.storage.image_path(item["uuid"]).exists())
        self.assertEqual(self.storage.read_image_bytes(item["uuid"]), png)
        self.assertEqual(self.storage.read_thumb_bytes(item["uuid"]), b"thumb")
        self.assertEqual(len(self.storage.list_items("is:image")), 1)

    def test_deshacer_con_contenido_duplicado_no_falla(self) -> None:
        item, _ = self.storage.add_text("mismo")
        row = self.storage.get(item["uuid"])
        self.storage.delete(item["uuid"])
        self.storage.add_text("mismo")  # se volvió a copiar tras el borrado
        self.assertTrue(self.storage.restore(row))
        self.assertEqual(self.storage.count(), 1)

    def test_filtros_por_fecha(self) -> None:
        now = time.time()
        old, _ = self.storage.add_text("antiguo")
        self.storage._db.execute(
            "UPDATE items SET updated_at = ? WHERE uuid = ?", (now - 10 * 86400, old["uuid"])
        )
        self.storage._db.commit()
        self.storage.add_text("reciente")
        self.assertEqual([i["content"] for i in self.storage.list_items("after:3d")], ["reciente"])
        self.assertEqual([i["content"] for i in self.storage.list_items("before:3d")], ["antiguo"])
        self.assertEqual(len(self.storage.list_items("is:today")), 1)
        self.assertEqual(len(self.storage.list_items("is:week")), 1)
        self.assertEqual(len(self.storage.list_items("after:30d")), 2)

    def test_sin_wal_en_disco_y_secure_delete(self) -> None:
        """La BD corre en memoria cifrada: nunca deja ficheros WAL/SHM planos."""
        mode = self.storage._db.execute("PRAGMA journal_mode").fetchone()[0]
        self.assertEqual(str(mode).lower(), "memory")
        secure_del = self.storage._db.execute("PRAGMA secure_delete").fetchone()[0]
        self.assertEqual(int(secure_del), 1)
        self.assertFalse((self.storage.root / "clipboard.db-wal").exists())
        self.assertFalse((self.storage.root / "clipboard.db-shm").exists())

    def test_etiquetas(self) -> None:
        item, _ = self.storage.add_text("https://github.com/leonardoluxx/Portap")
        self.storage.add_text("otra nota")
        self.assertTrue(self.storage.set_tags(item["uuid"], "Trabajo, repo"))
        public = self.storage.to_public(self.storage.get(item["uuid"]))
        self.assertEqual(public["tags"], ["trabajo", "repo"])
        self.assertTrue(public["link"])
        self.assertEqual(len(self.storage.list_items("tag:trabajo")), 1)
        self.assertEqual(len(self.storage.list_items("tag:rep")), 0)  # no es prefijo
        self.assertEqual(len(self.storage.list_items("is:link")), 1)
        self.assertEqual(
            self.storage.all_tags(), [{"tag": "repo", "count": 1}, {"tag": "trabajo", "count": 1}]
        )
        # se conservan al exportar e importar, y al deshacer
        payload = self.storage.export_data("all")
        tagged = [i for i in payload["items"] if i.get("tags")]
        self.assertEqual(len(tagged), 1)
        self.assertEqual(tagged[0]["tags"], ["trabajo", "repo"])
        row = self.storage.get(item["uuid"])
        self.storage.delete(item["uuid"])
        self.assertTrue(self.storage.restore(row))
        self.assertEqual(self.storage.get(item["uuid"])["tags"], "trabajo,repo")

    def test_stats(self) -> None:
        self.storage.add_text("uno " * 10, source="firefox")
        self.storage.add_text("dos", source="firefox")
        self.storage.add_image(b"\x89PNG\r\n\x1a\nqq", 3, 3)
        stats = self.storage.stats()
        self.assertEqual(stats["count"], 3)
        self.assertEqual(stats["text"]["count"], 2)
        self.assertEqual(stats["image"]["count"], 1)
        self.assertGreater(stats["db_size_bytes"], 0)
        self.assertEqual(stats["top_sources"][0]["source"], "firefox")
        self.assertEqual(stats["top_sources"][0]["count"], 2)
        self.assertIn("tags", stats)
        self.assertLessEqual(stats["oldest"], stats["newest"])


class NewSettingsTest(unittest.TestCase):
    def test_claves_nuevas(self) -> None:
        self.assertIn("show-tray-icon", DEFAULTS)
        self.assertIs(DEFAULTS["show-tray-icon"], True)
        self.assertEqual(TYPES["show-tray-icon"], "b")
        self.assertIn("paste-delay-ms", DEFAULTS)
        self.assertEqual(DEFAULTS["paste-delay-ms"], 110)
        self.assertEqual(TYPES["paste-delay-ms"], "u")
        keys = all_config_keys()
        self.assertIn("show-tray-icon", keys)
        self.assertIn("paste-delay-ms", keys)

    def test_retardo_en_rango_de_la_ui(self) -> None:
        row = None
        for category in CATEGORIES:
            for item in category["rows"]:
                if item.get("key") == "paste-delay-ms":
                    row = item
        self.assertIsNotNone(row)
        self.assertLessEqual(row["min"], DEFAULTS["paste-delay-ms"])
        self.assertGreaterEqual(row["max"], DEFAULTS["paste-delay-ms"])

    def test_claves_de_privacidad_y_sync(self) -> None:
        self.assertIn("pinned-sync-dir", DEFAULTS)
        self.assertEqual(DEFAULTS["pinned-sync-dir"], "")
        self.assertIn("private-auto-off-minutes", DEFAULTS)
        self.assertEqual(DEFAULTS["private-auto-off-minutes"], 0)
        self.assertIn("clear-on-private", DEFAULTS)
        self.assertIs(DEFAULTS["clear-on-private"], False)
        self.assertIn("show-source", DEFAULTS)
        self.assertIs(DEFAULTS["show-source"], True)
        keys = all_config_keys()
        for key in ("pinned-sync-dir", "private-auto-off-minutes", "clear-on-private", "show-source"):
            self.assertIn(key, keys)

    def test_accion_carpeta_de_datos(self) -> None:
        actions = [
            row["id"]
            for category in CATEGORIES
            for row in category["rows"]
            if row["type"] == "action"
        ]
        self.assertIn("open-data-folder", actions)
        self.assertIn("export-settings", actions)
        self.assertIn("import-settings", actions)


class TerminalsSettingTest(unittest.TestCase):
    def test_terminales_por_defecto_y_personalizados(self) -> None:
        from portap.paste_rules import TargetWindow, plan_paste, resolve_modifier

        self.assertIn("paste-terminal-apps", DEFAULTS)
        self.assertEqual(TYPES["paste-terminal-apps"], "as")
        self.assertIn("gnome-terminal", DEFAULTS["paste-terminal-apps"])
        self.assertIn("paste-terminal-apps", all_config_keys())

        self.assertEqual(resolve_modifier("auto", "alacritty"), "ctrl-shift-v")
        # lista personalizada: alacritty ya no es terminal, foot sí
        self.assertEqual(
            resolve_modifier("auto", "alacritty", ["foot"]), "ctrl-v"
        )
        self.assertEqual(resolve_modifier("auto", "foot Foot", ["foot"]), "ctrl-shift-v")

        settings = {"paste-auto": True, "paste-mode": "auto", "exclude-windows": [],
                    "paste-terminal-apps": ["myterm"]}
        plan = plan_paste(settings, TargetWindow(1, "myterm MyTerm", ""), True)
        self.assertEqual(plan.modifier, "ctrl-shift-v")
        plan = plan_paste(settings, TargetWindow(2, "alacritty", ""), True)
        self.assertEqual(plan.modifier, "ctrl-v")


class ExportFilterTest(unittest.TestCase):
    def test_recorte_por_uuid(self) -> None:
        from portap.cli import filter_export_payload

        payload = {
            "format": "portap",
            "version": 1,
            "items": [{"uuid": "a"}, {"uuid": "b"}, {"uuid": "c"}],
        }
        subset = filter_export_payload(payload, ["b", "c"], "query:is:text")
        self.assertEqual(subset["scope"], "query:is:text")
        self.assertEqual([i["uuid"] for i in subset["items"]], ["b", "c"])

    def test_operadores_de_fecha_rapidos(self) -> None:
        from portap.panel import query_chips

        labels = [label for _token, label in query_chips("is:today is:week")]
        self.assertIn("Hoy", labels)
        self.assertIn("Últimos 7 días", labels)


class MaintenanceTest(unittest.TestCase):
    def test_limpieza_de_huerfanos(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            storage = Storage(Path(tmp))
            try:
                item, _ = storage.add_image(b"\x89PNG\r\n\x1a\nreal", 2, 2, thumb_png=b"t")
                orphan = storage.images_dir / "huerfano.png"
                orphan.write_bytes(b"x")
                stray_thumb = storage.thumbs_dir / "huerfano.png"
                stray_thumb.write_bytes(b"y")
                removed = storage.cleanup_orphans()
                self.assertEqual(removed, 2)
                self.assertFalse(orphan.exists())
                self.assertFalse(stray_thumb.exists())
                self.assertTrue((storage.images_dir / f"{item['uuid']}.enc").exists())
                self.assertEqual(storage.cleanup_orphans(), 0)
                storage.vacuum()  # no debe fallar
            finally:
                storage.close()


class SharedFormatTest(unittest.TestCase):
    def test_human_size_unico(self) -> None:
        from portap.format import human_size

        self.assertEqual(human_size(812), "812 B")
        self.assertEqual(human_size(2048), "2.0 KiB")
        self.assertEqual(human_size(5 * 1024 * 1024), "5.0 MiB")
        self.assertEqual(human_size(0), "0 B")
        # no debe haber copias duplicadas en panel/ajustes/cli
        for path in (
            ROOT / "lib" / "portap" / "panel.py",
            ROOT / "lib" / "portap" / "settings_window.py",
            ROOT / "lib" / "portap" / "cli.py",
        ):
            self.assertNotIn("def human_size", path.read_text(encoding="utf-8"), str(path))


class SearchHighlightTest(unittest.TestCase):
    def test_resaltado(self) -> None:
        from portap.panel import highlight_markup, query_chips

        self.assertEqual(highlight_markup("Hola Mundo", "mundo"), "Hola <b>Mundo</b>")
        self.assertEqual(highlight_markup("hola mundo", ""), "hola mundo")
        # los operadores no se resaltan como texto libre
        self.assertEqual(
            highlight_markup("hola mundo", "is:image mundo"), "hola <b>mundo</b>"
        )
        # el markup se escapa
        self.assertEqual(
            highlight_markup("<script> mundo", "mundo"),
            "&lt;script&gt; <b>mundo</b>",
        )
        self.assertEqual(highlight_markup("a & b", "&"), "a <b>&amp;</b> b")

    def test_chips(self) -> None:
        from portap.panel import query_chips

        chips = query_chips("hola is:image in:firefox tag:repo after:7d before:2026-01-01")
        labels = [label for _token, label in chips]
        self.assertIn("Imágenes", labels)
        self.assertIn("De: firefox", labels)
        self.assertIn("#repo", labels)
        self.assertIn("Desde 7d", labels)
        self.assertIn("Hasta 2026-01-01", labels)
        self.assertEqual(len(chips), 5)
        self.assertEqual(query_chips("solo texto"), [])


class SettingsBackupTest(unittest.TestCase):
    def test_exportar_e_importar_ajustes(self) -> None:
        from portap.config import Config

        config = Config()
        config._settings = None  # backend JSON en memoria/temporal
        config._json = dict(DEFAULTS)
        config._json_path = Path(tempfile.mkdtemp()) / "config.json"
        config._json["max-items"] = 321
        config._json["accent-color"] = "#8dd35f"

        payload = config.export_settings()
        self.assertEqual(payload["format"], "portap-settings")
        self.assertEqual(payload["settings"]["max-items"], 321)

        result = config.import_settings(
            {
                "settings": {
                    "max-items": 50,
                    "confirm-delete": False,
                    "exclude-windows": ["keepassxc"],
                    "clave-rara": 1,
                    "panel-x": "no-es-numero",
                }
            }
        )
        self.assertEqual(result["applied"], 3)
        self.assertEqual(sorted(result["skipped"]), ["clave-rara", "panel-x"])
        self.assertEqual(config.get("max-items"), 50)
        self.assertIs(config.get("confirm-delete"), False)
        self.assertEqual(config.get("exclude-windows"), ["keepassxc"])

        # también acepta un volcado plano sin envoltorio
        plain = config.import_settings({"max-items": 7})
        self.assertEqual(plain["applied"], 1)
        self.assertEqual(config.get("max-items"), 7)


class TrayTest(unittest.TestCase):
    def test_disponibilidad_no_falla(self) -> None:
        from portap.tray import TrayIcon

        self.assertIsInstance(TrayIcon.available(), bool)

    @unittest.skipIf(os.environ.get("DISPLAY") is None, "requiere $DISPLAY")
    def test_arrancar_y_parar_sin_servicio(self) -> None:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gtk

        Gtk.init_check(sys.argv[:1])
        from portap.panel import PanelWindow
        from portap.tray import TrayIcon
        from tests.test_panel_rows import FakeClient, _item

        window = PanelWindow()
        window.client = FakeClient([_item("a", "uno")])
        tray = TrayIcon(window, window.client, log=lambda *_: None)
        if not TrayIcon.available():
            self.skipTest("AyatanaAppIndicator3 no disponible")
        started = tray.start()
        self.assertTrue(started)
        self.assertIsNotNone(tray.icon)
        # arrancar dos veces reutiliza el mismo icono (no duplica en la bandeja)
        icono = tray.icon
        self.assertTrue(tray.start())
        self.assertIs(tray.icon, icono)
        tray.sync()
        tray.stop()
        self.assertIsNone(tray.icon)
        self.assertIsNone(tray.indicator)
        self.assertFalse(icono.get_visible(), "el icono debe ocultarse al parar")
        window.destroy()

    def test_menu_de_bandeja_acciones(self) -> None:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gtk

        Gtk.init_check(sys.argv[:1])
        from portap.tray import TrayIcon

        class Client:
            def __init__(self):
                self.private = None

            def status(self):
                return {"private_mode": False}

            def set_private(self, value):
                self.private = value

        client = Client()
        tray = TrayIcon(None, client, log=lambda *_: None)
        menu = tray._ensure_menu()
        self.assertIsNotNone(menu)
        labels = [
            child.get_label()
            for child in menu.get_children()
            if hasattr(child, "get_label")
        ]
        self.assertEqual(
            labels,
            ["Abrir el historial", "Modo privado", "Ajustes"],
        )
        # marcar «Modo privado» cambia el estado en el servicio
        tray._syncing = False
        tray._private_item.set_active(True)
        self.assertIs(client.private, True)
        # el menú se recrea tras cambiar el idioma
        first = tray._menu
        tray.rebuild()
        self.assertIsNot(tray._menu, first)

    def test_parar_oculta_icono_tras_modo_privado(self) -> None:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gtk

        Gtk.init_check(sys.argv[:1])
        from portap.tray import TrayIcon

        class Client:
            def __init__(self):
                self.is_private = False

            def status(self):
                return {"private_mode": self.is_private}

            def set_private(self, value):
                self.is_private = bool(value)

        client = Client()
        tray = TrayIcon(None, client, log=lambda *_: None)
        self.assertTrue(tray.start())
        icono = tray.icon
        client.is_private = True
        tray.sync()
        self.assertEqual(icono.get_tooltip_text(), "Portap — modo privado")
        client.is_private = False
        tray.sync()
        self.assertEqual(icono.get_tooltip_text(), "Portap")
        tray.stop()
        self.assertFalse(icono.get_visible())

    def test_icono_cambia_en_modo_privado(self) -> None:
        from portap.tray import TrayIcon

        class Client:
            private = False

            def status(self):
                return {"private_mode": self.private}

        class Indicator:
            def __init__(self):
                self.icons = []
                self.titles = []

            def set_icon(self, name):
                self.icons.append(name)

            def set_title(self, title):
                self.titles.append(title)

        client = Client()
        tray = TrayIcon(None, client, log=lambda *_: None)
        tray._private_item = mock.MagicMock()
        tray._syncing = False
        tray.indicator = Indicator()
        tray.sync()
        self.assertEqual(tray.indicator.icons[-1], "portap")
        client.private = True
        tray.sync()
        self.assertEqual(tray.indicator.icons[-1], "portap-private")
        self.assertIn("privado", tray.indicator.titles[-1])
        # no repite el cambio si el estado no varía
        count = len(tray.indicator.icons)
        tray.sync()
        self.assertEqual(len(tray.indicator.icons), count)

    def test_sync_refleja_modo_privado(self) -> None:
        from portap.tray import TrayIcon

        class Client:
            def status(self):
                return {"private_mode": True}

        tray = TrayIcon(None, Client(), log=lambda *_: None)
        tray._private_item = mock.MagicMock()
        tray._syncing = False
        tray.sync()
        tray._private_item.set_active.assert_called_once_with(True)


class AutoOffTest(unittest.TestCase):
    def test_apaga_tras_el_tiempo(self) -> None:
        from portap.daemon import Daemon

        class FakeConfig:
            def get(self, key, default=None):
                return {"private-auto-off-minutes": 5}.get(key, default)

        class Fake:
            private_mode = True
            _private_since = time.time() - 10 * 60
            config = FakeConfig()
            called = None

            def _set_private(self, enabled, reason=""):
                self.called = (enabled, reason)

        fake = Fake()
        Daemon._private_auto_off_check(fake)
        self.assertEqual(fake.called, (False, "tiempo agotado"))

        fake2 = Fake()
        fake2._private_since = time.time() - 60
        Daemon._private_auto_off_check(fake2)
        self.assertIsNone(fake2.called)

        fake3 = Fake()
        fake3.private_mode = False
        Daemon._private_auto_off_check(fake3)
        self.assertIsNone(fake3.called)


@unittest.skipIf(os.environ.get("DISPLAY") is None, "requiere $DISPLAY")
class ContextMenuTest(unittest.TestCase):
    def test_menu_contextual(self) -> None:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gtk

        Gtk.init_check(sys.argv[:1])
        from portap.panel import PanelWindow
        from tests.test_panel_rows import FakeClient, _item

        window = PanelWindow()
        window.client = FakeClient([_item("aaa", "uno")])
        window.show_panel()
        time.sleep(0.2)
        row = window._rows[0]
        menu = window._build_row_menu(row.portap_item, row)
        labels = [
            child.get_label()
            for child in menu.get_children()
            if isinstance(child, Gtk.MenuItem)
        ]
        self.assertIn("Copiar sin pegar", labels)
        self.assertIn("Eliminar", labels)
        self.assertIn("Etiquetas…", labels)
        self.assertNotIn("Abrir enlace", labels)  # un texto normal no es enlace

        link_item = _item("bbb", "https://github.com/leonardoluxx/Portap")
        link_item["link"] = True
        window.client = FakeClient([link_item])
        window.refresh()
        time.sleep(0.2)
        row2 = window._rows[0]
        menu2 = window._build_row_menu(row2.portap_item, row2)
        labels2 = [
            child.get_label()
            for child in menu2.get_children()
            if isinstance(child, Gtk.MenuItem)
        ]
        self.assertIn("Abrir enlace", labels2)
        self.assertTrue(any(label in ("Fijar", "Desfijar") for label in labels))
        window.destroy()


class DoctorTest(unittest.TestCase):
    def test_informe_con_servicio_simulado(self) -> None:
        from tests.test_panel_rows import FakeClient, _item

        client = FakeClient([_item("a", "uno")])
        results = doctor.run_checks(config=None, client=client, env={"DISPLAY": ":0"})
        ids = {item["id"] for item in results}
        for expected in ("session", "libx11", "xtest", "daemon", "conflicts", "version"):
            self.assertIn(expected, ids)
        report = doctor.format_report(results)
        self.assertIn("Portap", report)

    def test_aviso_wayland(self) -> None:
        results = doctor.run_checks(
            config=None,
            client=None,
            env={"XDG_SESSION_TYPE": "wayland", "WAYLAND_DISPLAY": "wayland-0"},
        )
        session = [r for r in results if r["id"] == "session"][0]
        self.assertEqual(session["level"], "warn")
        self.assertIn("Wayland", session["detail"])

    def test_registro_invalido_es_fallo(self) -> None:
        results = doctor.run_checks(
            config=None, client=None, env={"XDG_SESSION_TYPE": "x11"}
        )
        session = [r for r in results if r["id"] == "session"][0]
        self.assertEqual(session["level"], "fail")


if __name__ == "__main__":
    unittest.main()
