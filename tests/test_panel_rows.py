"""Regresión: borrar un elemento no debe vaciar la lista del panel.

Al reconstruir las filas después de un borrado, los widgets nuevos quedaban
ocultos (GTK no los muestra si no se llama a show_all() después del show_all()
inicial de la ventana): se borraba uno y no se veía ninguno, aunque el contador
del pie siguiera diciendo cuántos quedaban. Se prueba con un cliente falso para
no depender de que el servicio esté arrancado.
"""

from __future__ import annotations

import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))


def _item(uid: str, text: str, pinned: bool = False) -> dict:
    return {
        "uuid": uid,
        "kind": "text",
        "bytes": len(text),
        "width": 0,
        "height": 0,
        "mime": "text/plain",
        "created_at": time.time(),
        "updated_at": time.time(),
        "pinned": pinned,
        "uses": 0,
        "preview": text,
        "truncated": False,
        "lines": 1,
        "thumb": "",
    }


class FakeClient:
    def __init__(self, items):
        self.items = list(items)
        self.copied = None
        self._deleted: list = []

    def list_items(self, query="", limit=300):
        return list(self.items)

    def status(self):
        return {
            "count": len(self.items),
            "pinned_count": sum(1 for i in self.items if i["pinned"]),
            "private_mode": False,
        }

    def delete(self, uid):
        before = len(self.items)
        removed = [i for i in self.items if i["uuid"] == uid]
        self.items = [i for i in self.items if i["uuid"] != uid]
        if removed:
            self._deleted.append(removed[0])
        return len(self.items) == before - 1

    def undo_delete(self):
        if not self._deleted:
            return False
        self.items.insert(0, self._deleted.pop())
        return True

    def get_item(self, uid):
        for item in self.items:
            if item["uuid"] == uid:
                return {
                    "uuid": uid,
                    "kind": item.get("kind", "text"),
                    "content": item.get("content") or item.get("preview", ""),
                    "preview": item.get("preview", ""),
                    "image_path": item.get("image_path", ""),
                }
        return None

    def copy_item(self, uid):
        self.copied = uid
        return True

    def verify_item(self, uid):
        return True

    def set_pinned(self, uid, pinned):
        for item in self.items:
            if item["uuid"] == uid:
                item["pinned"] = bool(pinned)
        return True

    def update_text(self, uid, text):
        self.updated = (uid, text)
        if getattr(self, "update_result", None) is not None:
            return self.update_result
        for item in self.items:
            if item["uuid"] == uid:
                item["preview"] = text
                item["content"] = text
                item["bytes"] = len(text.encode("utf-8"))
                return {"ok": True, "reason": "ok"}
        return {"ok": False, "reason": "no-existe"}

    def set_tags(self, uid, tags):
        for item in self.items:
            if item["uuid"] == uid:
                item["tags"] = [t.strip() for t in str(tags).split(",") if t.strip()]
        return True

    def export(self, scope="all"):
        items = (
            [i for i in self.items if i.get("pinned")]
            if scope == "pinned"
            else list(self.items)
        )
        return {
            "format": "portap",
            "version": 1,
            "exported_at": time.time(),
            "scope": scope,
            "items": [
                {
                    "uuid": i["uuid"],
                    "kind": i.get("kind", "text"),
                    "content": i.get("preview", ""),
                    "pinned": bool(i.get("pinned")),
                    "tags": list(i.get("tags") or []),
                }
                for i in items
            ],
        }

    def stats(self):
        tags = sorted({t for i in self.items for t in (i.get("tags") or [])})
        return {
            "count": len(self.items),
            "pinned": sum(1 for i in self.items if i.get("pinned")),
            "tags": [{"tag": t, "count": 1} for t in tags],
            "text": {"count": len(self.items), "bytes": 0},
            "image": {"count": 0, "bytes": 0},
            "db_size_bytes": 0,
        }

    def clear_all(self, include_pinned=False):
        if include_pinned:
            self.items = []
        else:
            self.items = [i for i in self.items if i["pinned"]]
        return True

    def ping(self):
        return True


@unittest.skipIf(os.environ.get("DISPLAY") is None, "requiere $DISPLAY")
class PanelDeleteRowsTest(unittest.TestCase):
    def setUp(self) -> None:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gtk

        Gtk.init_check(sys.argv[:1])
        self.Gtk = Gtk

    def _pump(self, seconds: float) -> None:
        end = time.time() + seconds
        while time.time() < end:
            while self.Gtk.events_pending():
                self.Gtk.main_iteration_do(False)
            time.sleep(0.02)

    def test_borrar_uno_mantiene_visibles_los_demas(self) -> None:
        from portap import dialogs
        from portap.panel import PanelWindow

        window = PanelWindow()
        window.client = FakeClient(
            [_item("aaa", "primero"), _item("bbb", "segundo"), _item("ccc", "tercero")]
        )
        window.show_panel()
        self._pump(0.4)
        self.assertEqual(len(window._rows), 3)
        for row in window._rows:
            self.assertTrue(row.get_visible())

        with mock.patch.object(dialogs, "requires_confirmation", return_value=False):
            window._delete_row("bbb", window._rows[1])
        self._pump(0.4)
        self.assertEqual(len(window._rows), 2)
        self.assertEqual([r.portap_uuid for r in window._rows], ["aaa", "ccc"])
        for row in window._rows:
            self.assertTrue(row.get_visible(), "las filas que quedan deben verse")
            self.assertGreater(row.get_allocation().height, 5)
        self.assertEqual(len(window.listbox.get_children()), 2)
        self.assertIn("2", window.footer_count.get_text())

        # Un refresh completo (lo que provoca la señal Changed del servicio)
        # también debe dejar las filas visibles.
        window.refresh()
        self._pump(0.3)
        self.assertEqual(len(window._rows), 2)
        for row in window._rows:
            self.assertTrue(row.get_visible())
        window.destroy()

    def test_borrar_cancelado_no_borra(self) -> None:
        from portap import dialogs
        from portap.panel import PanelWindow

        window = PanelWindow()
        window.client = FakeClient([_item("aaa", "uno"), _item("bbb", "dos")])
        window.show_panel()
        self._pump(0.3)
        with mock.patch.object(dialogs, "requires_confirmation", return_value=True), \
             mock.patch.object(dialogs, "confirm", return_value=(False, False)) as confirm:
            window._delete_row("bbb", window._rows[1])
        self.assertTrue(confirm.called)
        self.assertEqual(len(window.client.items), 2)
        self.assertEqual(len(window._rows), 2)
        window.destroy()

    def test_no_volver_a_preguntar_desactiva_el_ajuste(self) -> None:
        from portap import dialogs
        from portap.panel import PanelWindow

        window = PanelWindow()
        window.client = FakeClient([_item("aaa", "uno"), _item("bbb", "dos")])
        window.show_panel()
        self._pump(0.3)
        with mock.patch.object(dialogs, "requires_confirmation", return_value=True), \
             mock.patch.object(dialogs, "confirm", return_value=(True, True)), \
             mock.patch.object(window.config, "set") as set_mock:
            window._delete_row("bbb", window._rows[1])
        set_mock.assert_any_call("confirm-delete", False)
        self.assertEqual(len(window.client.items), 1)
        window.destroy()

    def test_vaciar_pide_confirmacion(self) -> None:
        from portap import dialogs
        from portap.panel import PanelWindow

        window = PanelWindow()
        window.client = FakeClient(
            [_item("aaa", "uno"), _item("bbb", "dos"), _item("ccc", "fijado", pinned=True)]
        )
        window.show_panel()
        self._pump(0.3)
        with mock.patch.object(dialogs, "requires_confirmation", return_value=True), \
             mock.patch.object(dialogs, "confirm", return_value=(False, False)) as confirm:
            window._on_clear_clicked(None)
        self.assertTrue(confirm.called)
        self.assertEqual(len(window.client.items), 3)
        with mock.patch.object(dialogs, "requires_confirmation", return_value=True), \
             mock.patch.object(dialogs, "confirm", return_value=(True, False)):
            window._on_clear_clicked(None)
        # los fijados se conservan
        self.assertEqual([i["uuid"] for i in window.client.items], ["ccc"])
        window.destroy()

    def test_barra_deshacer_restaura(self) -> None:
        from portap import dialogs
        from portap.panel import PanelWindow

        window = PanelWindow()
        window.client = FakeClient([_item("aaa", "uno"), _item("bbb", "dos")])
        window.show_panel()
        self._pump(0.3)
        with mock.patch.object(dialogs, "requires_confirmation", return_value=False):
            window._delete_row("bbb", window._rows[1])
        self._pump(0.3)
        self.assertEqual(len(window._rows), 1)
        self.assertTrue(window.undo_bar.get_visible())
        window.undo_last()
        self._pump(0.3)
        self.assertEqual(len(window._rows), 2)
        self.assertFalse(window.undo_bar.get_visible())
        for row in window._rows:
            self.assertTrue(row.get_visible())
        window.destroy()

    def test_copiar_sin_pegar(self) -> None:
        from portap.panel import PanelWindow

        window = PanelWindow()
        window.client = FakeClient([_item("aaa", "uno"), _item("bbb", "dos")])
        window.show_panel()
        self._pump(0.3)
        window._copy_selected(auto_paste=False)
        self.assertEqual(window.client.copied, "aaa")
        window.destroy()

    def test_estado_vacio_visible(self) -> None:
        from portap.panel import PanelWindow

        window = PanelWindow()
        window.client = FakeClient([])
        window.show_panel()
        self._pump(0.3)
        self.assertTrue(window.empty_box.get_visible())
        self.assertIn("No hay nada", window.empty_label.get_text())

        # Al pasar a tener elementos, el estado vacío se oculta y las filas se ven
        window.client = FakeClient([_item("aaa", "uno")])
        window.refresh()
        self._pump(0.3)
        self.assertFalse(window.empty_box.get_visible())
        self.assertEqual(len(window._rows), 1)
        self.assertTrue(window._rows[0].get_visible())
        window.destroy()

    def test_chips_de_busqueda_y_quitar(self) -> None:
        from portap.panel import PanelWindow

        window = PanelWindow()
        window.client = FakeClient([_item("aaa", "uno")])
        window.show_panel()
        self._pump(0.3)
        window.search.set_text("is:image in:firefox")
        window._update_chips()
        self._pump(0.2)
        self.assertTrue(window.chips_bar.get_visible())
        self.assertEqual(len(window.chips_bar.get_children()), 2)
        window._remove_query_token("is:image")
        self._pump(0.2)
        self.assertEqual(window.search.get_text().strip(), "in:firefox")
        window.search.set_text("")
        window._update_chips()
        self.assertFalse(window.chips_bar.get_visible())
        window.destroy()

    def test_busqueda_sin_resultados(self) -> None:
        from portap.panel import PanelWindow

        window = PanelWindow()
        window.client = FakeClient([])
        window.show_panel()
        self._pump(0.3)
        window.search.set_text("zzz")
        window.refresh()
        self._pump(0.3)
        self.assertTrue(window.empty_box.get_visible())
        self.assertIn("No hay resultados", window.empty_label.get_text())
        window.search.set_text("")
        window.refresh()
        self._pump(0.3)
        self.assertIn("No hay nada", window.empty_label.get_text())
        window.destroy()

    def test_filtros_rapidos_toggle(self) -> None:
        from portap.panel import PanelWindow

        window = PanelWindow()
        window.client = FakeClient([_item("aaa", "uno")])
        window.show_panel()
        self._pump(0.3)
        window._toggle_filter_token("is:text")
        self.assertEqual(window.search.get_text().strip(), "is:text")
        # texto e imágenes son excluyentes entre sí
        window._toggle_filter_token("is:image")
        self.assertEqual(window.search.get_text().strip(), "is:image")
        window._toggle_filter_token("is:pinned")
        self.assertEqual(window.search.get_text().strip(), "is:image is:pinned")
        window._toggle_filter_token("is:image")
        self.assertEqual(window.search.get_text().strip(), "is:pinned")
        window._toggle_filter_token("is:pinned")
        self.assertEqual(window.search.get_text().strip(), "")
        window.destroy()

    def test_navegacion_no_falla(self) -> None:
        from portap.panel import PanelWindow

        items = [_item(f"id{i}", f"texto {i}") for i in range(12)]
        window = PanelWindow()
        window.client = FakeClient(items)
        window.show_panel()
        self._pump(0.3)
        window._select_index(11)
        self._pump(0.2)
        self.assertEqual(getattr(window.listbox.get_selected_row(), "portap_uuid", None), "id11")
        window._move_selection(-5)
        self._pump(0.2)
        self.assertEqual(getattr(window.listbox.get_selected_row(), "portap_uuid", None), "id6")
        window.destroy()

    def test_filtro_por_aplicacion_con_un_clic(self) -> None:
        from gi.repository import Gtk
        from portap.panel import PanelWindow

        item = _item("aaa", "hola desde firefox")
        item["source"] = "firefox"
        window = PanelWindow()
        window.client = FakeClient([item])
        window.show_panel()
        self._pump(0.4)

        def find_source_button(widget):
            if isinstance(widget, Gtk.Button) and widget.get_label() == "firefox":
                return widget
            if isinstance(widget, Gtk.Container):
                for child in widget.get_children():
                    found = find_source_button(child)
                    if found is not None:
                        return found
            return None

        button = find_source_button(window._rows[0])
        self.assertIsNotNone(button, "la app de origen debe ser un botón")
        button.emit("clicked")
        self.assertEqual(window.search.get_text().strip(), "in:firefox")
        button2 = find_source_button(window._rows[0])
        button2.emit("clicked")
        self.assertEqual(window.search.get_text().strip(), "")
        window.destroy()

    def test_crear_filas_sin_avisos_gtk(self) -> None:
        from gi.repository import GLib
        from portap.panel import PanelWindow

        avisos: list[str] = []
        handler = GLib.log_set_handler(
            "Gtk", GLib.LogLevelFlags.LEVEL_CRITICAL | GLib.LogLevelFlags.LEVEL_WARNING,
            lambda _d, level, msg, data: avisos.append(msg), None,
        )
        try:
            client = FakeClient([_item("u1", "texto 1"), _item("u2", "texto 2")])
            win = PanelWindow()
            win.client = client
            for item in client.items:
                win._make_row(item)
        finally:
            GLib.log_remove_handler("Gtk", handler)
        self.assertEqual(avisos, [])

    def test_drag_datos(self) -> None:
        from portap.panel import PanelWindow

        class FakeTarget:
            def __init__(self, name):
                self._name = name

            def name(self):
                return self._name

        class FakeSelection:
            def __init__(self, target):
                self._target = FakeTarget(target)
                self.sets = []

            def get_target(self):
                return self._target

            def set(self, target, fmt, data):
                self.sets.append((self._target.name(), fmt, data))

            def set_text(self, text, length=-1):
                self.sets.append((self._target.name(), 8, text.encode("utf-8")))
                return True

        window = PanelWindow()
        item = _item("aaa", "https://github.com/leonardoluxx/Portap")
        item["link"] = True
        window.client = FakeClient([item])
        window.show_panel()
        self._pump(0.3)

        sel = FakeSelection("text/plain")
        window._on_row_drag_data(None, None, sel, 0, 0, item)
        self.assertEqual(sel.sets[0][2], b"https://github.com/leonardoluxx/Portap")

        uri = FakeSelection("text/uri-list")
        window._on_row_drag_data(None, None, uri, 2, 0, item)
        self.assertEqual(uri.sets[0][2], b"https://github.com/leonardoluxx/Portap\r\n")
        window.destroy()

    def test_pie_dos_partes(self) -> None:
        from portap.panel import PanelWindow

        window = PanelWindow()
        window.client = FakeClient([_item("aaa", "uno")])
        window.show_panel()
        self._pump(0.3)
        window._set_footer(7)
        self.assertIn("7", window.footer_count.get_text())
        self.assertTrue(window.footer_hints.get_text())  # atajos a la izquierda
        self.assertNotIn("7", window.footer_hints.get_text())
        window.destroy()


if __name__ == "__main__":
    unittest.main()
