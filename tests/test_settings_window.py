"""Regresión: construir la ventana de Ajustes no debe modificar GSettings.

Un Gtk.SpinButton puede emitir `value-changed` durante su construcción; si la
ventana no está «actualizando», se guardaban los valores mínimos del rango
(p. ej. bg-opacity = 0, font-scale = 80). Este test lo vigila.
"""

from __future__ import annotations

import os
import sys
import time
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))

KEYS = (
    "bg-opacity",
    "font-scale",
    "max-items",
    "panel-width",
    "corner-radius",
    "shadow-intensity",
)


@unittest.skipIf(os.environ.get("DISPLAY") is None, "requiere $DISPLAY")
class SettingsWindowTest(unittest.TestCase):
    def test_construir_no_modifica_ajustes(self) -> None:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gtk

        Gtk.init_check(sys.argv[:1])
        from portap.config import Config
        from portap.settings_window import SettingsWindow

        config = Config()
        if config.backend != "gsettings":
            self.skipTest("sin esquema GSettings instalado")
        before = {key: config.get(key) for key in KEYS}
        window = SettingsWindow()
        after = {key: config.get(key) for key in KEYS}
        window.destroy()
        self.assertEqual(before, after)

    def test_fila_de_perfiles_presente(self) -> None:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gtk

        Gtk.init_check(sys.argv[:1])
        from portap.settings_window import SettingsWindow

        window = SettingsWindow(focus_category="privacy")
        self.assertTrue(hasattr(window, "_profiles_combo"))
        self.assertTrue(hasattr(window, "_profiles_list"))
        window._refresh_profiles_ui()  # no debe fallar
        window.show_all()
        self.assertGreaterEqual(window._profiles_combo.get_model().iter_n_children(None), 1)
        window.destroy()

    def test_resumen_de_perfil_singular_y_plural(self) -> None:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gtk

        Gtk.init_check(sys.argv[:1])
        from portap import settings_window as sw

        window = sw.SettingsWindow(focus_category="privacy")
        perfil = {
            "id": "p1", "name": "Trabajo", "exclude-windows": ["keepassxc"],
            "exclude-patterns": ["secreto-1"], "private-mode": True,
        }
        row = window._make_profile_row(perfil, perfil)
        textos = []
        def recoger(widget):
            if isinstance(widget, Gtk.Label):
                textos.append(widget.get_text())
            elif isinstance(widget, Gtk.Container):
                for hijo in widget.get_children():
                    recoger(hijo)
        recoger(row)
        resumen = " ".join(textos)
        self.assertIn("1 ventana", resumen)
        self.assertIn("1 patrón", resumen)
        self.assertNotIn("1 ventanas", resumen)
        self.assertNotIn("1 patrones", resumen)
        self.assertIn("(activo)", resumen)
        window.destroy()

    def test_buscador_de_ajustes(self) -> None:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gtk

        Gtk.init_check(sys.argv[:1])
        from portap.settings_window import SettingsWindow

        window = SettingsWindow(focus_category="general")
        entries = [entry for group in window._search_index.values() for entry in group]
        self.assertGreater(len(entries), 40)

        window._apply_settings_search("duplicados")
        visible = [widget for widget, _text in entries if widget.get_visible()]
        self.assertGreaterEqual(len(visible), 1)
        self.assertLess(len(visible), len(entries))
        # la página visible es la que tiene coincidencias
        self.assertGreater(window._search_matches.get("history", 0), 0)

        window._apply_settings_search("")
        self.assertTrue(all(widget.get_visible() for widget, _text in entries))
        window.destroy()

    def test_categoria_inicial_y_sidebar_sin_hover(self) -> None:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gtk

        Gtk.init_check(sys.argv[:1])
        from portap.settings_window import SettingsWindow

        window = SettingsWindow(focus_category="history")
        window.show_all()
        end = time.time() + 0.4
        while time.time() < end:
            while Gtk.events_pending():
                Gtk.main_iteration_do(False)
            time.sleep(0.02)
        self.assertEqual(window.stack.get_visible_child_name(), "history")
        self.assertEqual(window.sidebar.get_selection_mode(), Gtk.SelectionMode.SINGLE)
        window.destroy()

    def test_visor_del_historial_presente(self) -> None:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gtk

        Gtk.init_check(sys.argv[:1])
        from portap.settings_window import SettingsWindow

        window = SettingsWindow(focus_category="history")
        # El visor existe y se refresca (con o sin servicio en marcha)
        self.assertTrue(hasattr(window, "_history_list"))
        self.assertTrue(hasattr(window, "_history_info"))
        window._refresh_history()
        text = window._history_info.get_text()
        self.assertTrue(text)
        window.destroy()

    def test_visor_lista_los_elementos(self) -> None:
        """Regresión: el visor debe añadir filas de verdad (Gtk.ListBox.add)."""
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gtk

        Gtk.init_check(sys.argv[:1])
        from portap.settings_window import SettingsWindow
        from tests.test_panel_rows import FakeClient, _item

        window = SettingsWindow(focus_category="history")
        window.client = FakeClient([_item("aaa", "uno"), _item("bbb", "dos")])
        window.show_all()
        window._refresh_history()
        rows = window._history_list.get_children()
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertTrue(row.get_visible())
        self.assertIn("2", window._history_info.get_text())
        window.destroy()

    def test_acciones_en_bloque_del_visor(self) -> None:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gtk

        Gtk.init_check(sys.argv[:1])
        from portap import dialogs
        from portap.settings_window import SettingsWindow
        from tests.test_panel_rows import FakeClient, _item

        window = SettingsWindow(focus_category="history")
        window.client = FakeClient(
            [_item("aaa", "uno"), _item("bbb", "dos"), _item("ccc", "tres")]
        )
        window.show_all()
        window._refresh_history()
        self.assertEqual(len(window._history_checks), 3)
        # sin selección los botones están desactivados
        self.assertFalse(window._history_buttons["delete"].get_sensitive())

        window._on_history_bulk_action(None, "select-all")
        self.assertTrue(window._history_buttons["delete"].get_sensitive())

        with mock.patch.object(dialogs, "requires_confirmation", return_value=False):
            window._on_history_bulk_action(None, "delete")
        self.assertEqual(len(window.client.items), 0)

        window.client = FakeClient([_item("ddd", "cuatro")])
        window._refresh_history()
        window._history_checks[0][1].set_active(True)
        window._update_history_toolbar()
        with mock.patch.object(window, "_ask_tags", return_value="mis, tags"):
            window._on_history_bulk_action(None, "tag")
        self.assertEqual(window.client.items[0]["tags"], ["mis", "tags"])

        window._history_checks[0][1].set_active(True)
        window._on_history_bulk_action(None, "pin")
        self.assertTrue(window.client.items[0]["pinned"])
        window.destroy()

    def test_exportar_seleccion_y_resumen(self) -> None:
        import gi
        import json
        import tempfile
        from pathlib import Path

        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gtk

        Gtk.init_check(sys.argv[:1])
        from portap.settings_window import SettingsWindow
        from tests.test_panel_rows import FakeClient, _item

        one = _item("aaa", "uno")
        one["pinned"] = True
        one["tags"] = ["trabajo"]
        two = _item("bbb", "dos")
        window = SettingsWindow(focus_category="history")
        window.client = FakeClient([one, two])
        window.show_all()
        window._refresh_history()
        summary = window._history_info.get_text()
        self.assertIn("2 elementos", summary)
        self.assertIn("1 fijado", summary)
        self.assertIn("1 etiqueta", summary)

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "sel.json"
            count = window._export_selection_to(target, ["aaa"])
            self.assertEqual(count, 1)
            payload = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(payload["scope"], "selection")
            self.assertEqual([i["uuid"] for i in payload["items"]], ["aaa"])
        window.destroy()


if __name__ == "__main__":
    unittest.main()
