"""Arrastrar y soltar de filas del panel: prueba real con XTEST.

Regresión del bug 1.8.1: el manejador «drag-data-get» no aceptaba el argumento
`time` de la señal de GTK, así que GTK lanzaba TypeError al pedir los datos y el
arrastre no funcionaba ni con texto ni con imágenes. Esta prueba hace un
arrastre real desde el panel hasta una ventana destino.
"""

from __future__ import annotations

import ctypes
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))

if os.environ.get("DISPLAY"):
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import Gdk, GdkPixbuf, GLib, Gtk
else:  # pragma: no cover
    Gtk = Gdk = GdkPixbuf = GLib = None

SKIP = os.environ.get("DISPLAY") is None


def _pump(seconds: float = 0.05) -> None:
    end = time.time() + seconds
    while time.time() < end:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.01)


class FakeDndClient:
    """Cliente falso con un texto (recortado) y una imagen reales."""

    def __init__(self, image_path: Path, full_text: str) -> None:
        self.image_path = str(image_path)
        self.full_text = full_text
        self.link_url = "https://example.com/enlace?x=1"
        self.items = [
            {
                "uuid": "lnk1",
                "kind": "text",
                "bytes": len(self.link_url),
                "width": 0,
                "height": 0,
                "mime": "text/plain",
                "created_at": time.time() + 1,
                "updated_at": time.time() + 1,
                "pinned": False,
                "uses": 0,
                "source": "test",
                "tags": [],
                "link": True,
                "preview": self.link_url,
                "truncated": False,
                "lines": 1,
                "thumb": "",
            },
            {
                "uuid": "img1",
                "kind": "image",
                "bytes": 123,
                "width": 40,
                "height": 30,
                "mime": "image/png",
                "created_at": time.time(),
                "updated_at": time.time(),
                "pinned": False,
                "uses": 0,
                "source": "test",
                "tags": [],
                "link": False,
                "preview": "",
                "truncated": False,
                "thumb": str(image_path),
            },
            {
                "uuid": "txt1",
                "kind": "text",
                "bytes": len(full_text),
                "width": 0,
                "height": 0,
                "mime": "text/plain",
                "created_at": time.time(),
                "updated_at": time.time(),
                "pinned": False,
                "uses": 0,
                "source": "test",
                "tags": [],
                "link": False,
                "preview": full_text[:20],
                "truncated": True,
                "lines": full_text.count("\n") + 1,
                "thumb": "",
            },
        ]

    def list_items(self, query="", limit=300):
        return list(self.items)

    def status(self):
        return {"count": len(self.items), "pinned_count": 0, "private_mode": False}

    def get_item(self, uid):
        for item in self.items:
            if item["uuid"] == uid:
                data = dict(item)
                if item["kind"] == "image":
                    data["has_image"] = True
                elif item["uuid"] == "lnk1":
                    data["content"] = self.link_url
                else:
                    data["content"] = self.full_text
                return data
        return None

    def get_image(self, uid):
        if uid == "img1":
            return Path(self.image_path).read_bytes()
        return None

    def get_thumb(self, uid):
        if uid == "img1":
            return Path(self.image_path).read_bytes()
        return None


@unittest.skipIf(SKIP, "requiere $DISPLAY")
class DragDropRealTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        Gtk.init_check(sys.argv[:1])
        from portap import x11

        cls.x11 = x11.instance()
        if not cls.x11.xtest:
            raise unittest.SkipTest("XTEST no disponible")
        from tests.screenlock import screen_locked

        if screen_locked():
            raise unittest.SkipTest(
                "pantalla bloqueada: no se puede probar el arrastre real con XTEST"
            )

    def setUp(self) -> None:
        # Ocultar ventanas con título que hayan quedado abiertas de pruebas
        # anteriores (no tocar ventanas internas sin título de GTK, como la
        # ventana IPC de arrastrar y soltar).
        for toplevel in Gtk.Window.list_toplevels():
            if not toplevel.get_title():
                continue
            try:
                toplevel.hide()
            except Exception:
                pass
        _pump(0.1)
        self.tmp = tempfile.TemporaryDirectory()
        png = Path(self.tmp.name) / "imagen.png"
        pix = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, 40, 30)
        pix.fill(0x3366CCFF)
        pix.savev(str(png), "png", [], [])
        self.full_text = "texto completo de prueba con ñ y símbolos & < >"
        from portap.panel import PanelWindow

        self.window = PanelWindow()
        self.window.client = FakeDndClient(png, self.full_text)

        # Ventana destino: Entry para texto y DrawingArea para imagen
        self.dest = Gtk.Window(title="Destino DnD")
        self.dest.set_default_size(420, 260)
        self.dest.move(900, 120)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_border_width(10)
        self.dest.add(box)
        self.received: list[tuple[str, object]] = []

        self.entry = Gtk.Entry()
        self.entry.drag_dest_set(Gtk.DestDefaults.ALL, [], Gdk.DragAction.COPY)
        self.entry.drag_dest_add_text_targets()
        self.entry.connect("drag-data-received", self._on_entry_data)
        box.pack_start(self.entry, False, False, 0)

        self.area = Gtk.DrawingArea()
        self.area.set_size_request(380, 160)
        self.area.drag_dest_set(Gtk.DestDefaults.ALL, [], Gdk.DragAction.COPY)
        self.area.drag_dest_add_image_targets()
        self.area.drag_dest_add_text_targets()
        self.area.connect("drag-data-received", self._on_area_data)
        box.pack_start(self.area, True, True, 0)

        self.uri_label = Gtk.Label(label="")
        self.uri_label.set_size_request(380, 24)
        self.uri_box = Gtk.EventBox()
        self.uri_box.add(self.uri_label)
        self.uri_box.drag_dest_set(
            Gtk.DestDefaults.ALL,
            [Gtk.TargetEntry.new("text/uri-list", 0, 0)],
            Gdk.DragAction.COPY,
        )
        self.uri_box.connect("drag-data-received", self._on_uri_data)
        box.pack_start(self.uri_box, False, False, 0)
        self.dest.show_all()
        _pump(0.2)

    def tearDown(self) -> None:
        for widget in (self.window, self.dest):
            try:
                widget.destroy()
            except Exception:
                pass
        _pump(0.1)
        self.tmp.cleanup()

    def _on_entry_data(self, _w, ctx, _x, _y, data, _info, t) -> None:
        try:
            self.received.append(("text", data.get_text()))
        except Exception:
            self.received.append(("text", ""))
        ctx.finish(True, False, t)

    def _on_uri_data(self, _w, ctx, _x, _y, data, _info, t) -> None:
        raw = bytes(data.get_data())
        self.received.append(("uri", raw.decode("utf-8", "replace")))
        ctx.finish(True, False, t)

    def _on_area_data(self, _w, ctx, _x, _y, data, _info, t) -> None:
        buf = data.get_pixbuf()
        if buf is not None:
            self.received.append(("image", (buf.get_width(), buf.get_height())))
        else:
            self.received.append(("text", data.get_text()))
        ctx.finish(True, False, t)

    # -- utilidades de puntero ----------------------------------------------
    def _origin(self, gdk_window) -> tuple[int, int]:
        ok, x, y = gdk_window.get_origin()
        self.assertTrue(ok)
        return int(x), int(y)

    def _drag(self, start: tuple[int, int], end: tuple[int, int]) -> None:
        T = self.x11._xtst
        X = self.x11._x11
        dpy = ctypes.c_void_p(self.x11.dpy)

        def move(px, py):
            T.XTestFakeMotionEvent(dpy, -1, int(px), int(py), 0)
            X.XSync(dpy, False)

        def button(down):
            T.XTestFakeButtonEvent(dpy, 1, 1 if down else 0, 0)
            X.XSync(dpy, False)

        x1, y1 = start
        x2, y2 = end
        move(x1, y1)
        _pump(0.2)
        button(True)
        _pump(0.15)
        for step in range(1, 21):
            move(x1 + (x2 - x1) * step / 20, y1 + (y2 - y1) * step / 20)
            _pump(0.02)
        _pump(0.35)
        button(False)
        _pump(0.6)

    def _row_center(self, uid: str) -> tuple[int, int]:
        row = next(r for r in self.window._rows if r.portap_uuid == uid)
        allocation = row.get_allocation()
        rx, ry = row.translate_coordinates(self.window, 0, 0)
        ox, oy = self._origin(self.window.get_window())
        # Lejos de los botones de fijar/borrar, sobre el texto de la fila
        return int(ox + rx + min(150, allocation.width // 2)), int(
            oy + ry + allocation.height // 2
        )

    def _widget_center(self, widget) -> tuple[int, int]:
        ox, oy = self._origin(widget.get_window())
        allocation = widget.get_allocation()
        return int(ox + allocation.width // 2), int(oy + allocation.height // 2)

    # -- pruebas -------------------------------------------------------------
    def _show_panel_left(self) -> None:
        self.window.show_panel()
        self.window.move(10, 100)
        _pump(0.5)

    def test_arrastrar_texto_a_otra_ventana(self) -> None:
        self._show_panel_left()
        self.assertTrue(self.window.get_visible())
        start = self._row_center("txt1")
        end = self._widget_center(self.entry)
        self._drag(start, end)
        textos = [value for kind, value in self.received if kind == "text"]
        self.assertTrue(textos, "el destino no recibió el texto arrastrado")
        # Se entrega el texto íntegro, no el recorte de la vista previa
        self.assertEqual(textos[0], self.full_text)

    def test_arrastrar_imagen_a_otra_ventana(self) -> None:
        self._show_panel_left()
        start = self._row_center("img1")
        end = self._widget_center(self.area)
        self._drag(start, end)
        imagenes = [value for kind, value in self.received if kind == "image"]
        self.assertTrue(imagenes, "el destino no recibió la imagen arrastrada")
        self.assertEqual(imagenes[0], (40, 30))

    def test_arrastrar_enlace_como_uri_list(self) -> None:
        self._show_panel_left()
        start = self._row_center("lnk1")
        end = self._widget_center(self.uri_box)
        self._drag(start, end)
        uris = [value for kind, value in self.received if kind == "uri"]
        self.assertTrue(uris, "el destino no recibió text/uri-list")
        self.assertEqual(uris[0], "https://example.com/enlace?x=1\r\n")

    def test_firma_drag_data_get_coincide_con_gtk(self) -> None:
        """La señal drag-data-get de GtkWidget pasa (context, selection_data,
        info, time) además del widget: el manejador debe aceptarlos todos."""
        import inspect

        from gi.repository import GObject
        from portap.panel import PanelWindow

        params = inspect.signature(PanelWindow._on_row_drag_data).parameters
        # self + widget + context + selection_data + info + time + item
        self.assertEqual(len(params), 7)
        # La señal existe en GtkWidget (si no, el arrastre no funcionaría)
        self.assertGreater(GObject.signal_lookup("drag-data-get", Gtk.Widget), 0)
        self.assertGreater(GObject.signal_lookup("drag-begin", Gtk.Widget), 0)
        self.assertGreater(GObject.signal_lookup("drag-end", Gtk.Widget), 0)


if __name__ == "__main__":
    unittest.main()
