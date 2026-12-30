"""Pruebas de la capa de persistencia (sin GTK, sin X11, sin D-Bus)."""

from __future__ import annotations

import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))

from portap.storage import Storage  # noqa: E402


class StorageTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.storage = Storage(self.root)

    def tearDown(self) -> None:
        self.storage.close()
        self._tmp.cleanup()

    def test_add_and_get_text(self) -> None:
        item, reason = self.storage.add_text("hola mundo")
        self.assertEqual(reason, "ok")
        self.assertIsNotNone(item)
        self.assertEqual(item["kind"], "text")
        self.assertEqual(item["bytes"], len(b"hola mundo"))
        fetched = self.storage.get(item["uuid"])
        self.assertEqual(fetched["content"], "hola mundo")
        self.assertEqual(self.storage.count(), 1)

    def test_dedup_mueve_al_principio(self) -> None:
        first, _ = self.storage.add_text("uno")
        time.sleep(0.002)
        second, _ = self.storage.add_text("dos")
        again, reason = self.storage.add_text("uno")
        self.assertEqual(again["uuid"], first["uuid"])
        self.assertEqual(reason, "ok")
        self.assertEqual(self.storage.count(), 2)
        ordered = self.storage.list_items()
        self.assertEqual(ordered[0]["uuid"], first["uuid"])
        self.assertEqual(ordered[1]["uuid"], second["uuid"])

    def test_duplicate_mode_discard(self) -> None:
        first, _ = self.storage.add_text("uno")
        second, _ = self.storage.add_text("dos")
        again, reason = self.storage.add_text("uno", duplicate_mode="discard")
        self.assertEqual(reason, "duplicado-descartado")
        self.assertEqual(again["uuid"], first["uuid"])
        # no se movió arriba: 'dos' sigue siendo el más reciente
        self.assertEqual(self.storage.list_items()[0]["uuid"], second["uuid"])

    def test_duplicate_mode_allow(self) -> None:
        self.storage.add_text("uno")
        self.storage.add_text("uno", duplicate_mode="allow")
        self.assertEqual(self.storage.count(), 2)

    def test_texto_vacio_no_se_guarda(self) -> None:
        item, reason = self.storage.add_text("")
        self.assertIsNone(item)
        self.assertEqual(reason, "texto-vacio")
        self.assertEqual(self.storage.count(), 0)

    def test_busqueda_incremental(self) -> None:
        self.storage.add_text("aguja en el pajar")
        self.storage.add_text("otra cosa distinta")
        self.assertEqual(len(self.storage.list_items("aguja")), 1)
        self.assertEqual(len(self.storage.list_items("AGUJA")), 1)
        self.assertEqual(len(self.storage.list_items("nada")), 0)
        self.storage.add_text("100% seguro")
        self.assertEqual(len(self.storage.list_items("100%")), 1)
        self.assertEqual(len(self.storage.list_items("%")), 1)

    def test_pin_ordena_y_protege(self) -> None:
        old, _ = self.storage.add_text("vieja")
        self.storage.add_text("nueva")
        self.assertTrue(self.storage.set_pinned(old["uuid"], True))
        ordered = self.storage.list_items()
        self.assertEqual(ordered[0]["uuid"], old["uuid"])
        self.assertTrue(self.storage.to_public(ordered[0])["pinned"])
        self.assertEqual(len(self.storage.list_items(only_pinned=True)), 1)

    def test_pin_max(self) -> None:
        a, _ = self.storage.add_text("a")
        b, _ = self.storage.add_text("b")
        self.assertTrue(self.storage.set_pinned(a["uuid"], True, pinned_max=1))
        self.assertFalse(self.storage.set_pinned(b["uuid"], True, pinned_max=1))
        # desfijar siempre se permite
        self.assertTrue(self.storage.set_pinned(a["uuid"], False, pinned_max=1))
        self.assertTrue(self.storage.set_pinned(b["uuid"], True, pinned_max=1))

    def test_uso_ordena_por_usage(self) -> None:
        vieja, _ = self.storage.add_text("vieja")
        time.sleep(0.002)
        usada, _ = self.storage.add_text("usada")
        time.sleep(0.002)
        reciente, _ = self.storage.add_text("reciente")
        self.storage.touch(usada["uuid"])
        self.storage.touch(usada["uuid"])
        time.sleep(0.002)
        self.storage.add_text("recien copiada")
        by_recent = self.storage.list_items(sort="recent")
        by_usage = self.storage.list_items(sort="usage")
        self.assertEqual(by_recent[0]["content"], "recien copiada")
        self.assertEqual(by_usage[0]["uuid"], usada["uuid"])
        self.assertEqual(by_usage[0]["uses"], 2)
        self.assertNotEqual(by_recent[0]["uuid"], vieja["uuid"])
        self.assertNotEqual(reciente["uuid"], usada["uuid"])

    def test_delete_y_clear(self) -> None:
        keep, _ = self.storage.add_text("fijada")
        drop, _ = self.storage.add_text("suelta")
        self.storage.set_pinned(keep["uuid"], True)
        self.assertTrue(self.storage.delete(drop["uuid"]))
        self.assertEqual(self.storage.count(), 1)
        removed = self.storage.clear(include_pinned=False)
        self.assertEqual(removed, 0)
        self.assertEqual(self.storage.count(), 1)
        removed = self.storage.clear(include_pinned=True)
        self.assertEqual(removed, 1)
        self.assertEqual(self.storage.count(), 0)

    def test_image_roundtrip(self) -> None:
        png = b"\x89PNG\r\n\x1a\n-falsa"
        item, _ = self.storage.add_image(png, 10, 20, thumb_png=b"thumb-falsa")
        self.assertEqual(item["kind"], "image")
        self.assertTrue(self.storage.image_path(item["uuid"]).exists())
        public = self.storage.to_public(self.storage.get(item["uuid"]))
        self.assertEqual(public["width"], 10)
        self.assertEqual(public["height"], 20)
        self.assertTrue(public["has_thumb"])
        self.assertEqual(public["thumb"], "")
        self.assertEqual(self.storage.read_image_bytes(item["uuid"]), png)
        self.assertEqual(self.storage.read_thumb_bytes(item["uuid"]), b"thumb-falsa")
        self.storage.delete(item["uuid"])
        self.assertIsNone(self.storage.image_path(item["uuid"]))

    def test_prune_respeta_fijadas(self) -> None:
        pinned, _ = self.storage.add_text("fijada")
        self.storage.set_pinned(pinned["uuid"], True)
        for i in range(5):
            self.storage.add_text(f"entrada {i}")
            time.sleep(0.001)
        self.storage.prune(max_items=2, max_age_days=0)
        remaining = self.storage.list_items()
        uuids = [i["uuid"] for i in remaining]
        self.assertIn(pinned["uuid"], uuids)
        self.assertEqual(len(remaining), 3)  # 1 fijada + 2 recientes

    def test_prune_by_size(self) -> None:
        pinned, _ = self.storage.add_text("fijada")
        self.storage.set_pinned(pinned["uuid"], True)
        for i in range(6):
            self.storage.add_text(f"entrada grande {i} " + "x" * 400)
            time.sleep(0.001)
        size_before = self.storage.db_size_bytes()
        removed = self.storage.prune_by_size(size_before // 2)
        self.assertGreater(removed, 0)
        # la fijada nunca se toca y el tamaño baja o se queda en el mínimo de
        # SQLite (páginas del fichero), por eso no se compara con un valor fijo
        self.assertIn(
            pinned["uuid"], [i["uuid"] for i in self.storage.list_items()]
        )
        self.assertLessEqual(self.storage.db_size_bytes(), size_before)

    def test_export_import_fijados(self) -> None:
        pinned, _ = self.storage.add_text("fijada importante")
        self.storage.set_pinned(pinned["uuid"], True)
        self.storage.add_text("suelta")
        image, _ = self.storage.add_image(b"\x89PNG\r\n\x1a\nimg", 4, 5)
        self.storage.set_pinned(image["uuid"], True)

        payload = self.storage.export_data("pinned")
        self.assertEqual(len(payload["items"]), 2)
        self.assertTrue(all(i["pinned"] for i in payload["items"]))

        # en otra base de datos
        other_dir = Path(self._tmp.name) / "otra"
        other = Storage(other_dir)
        try:
            result = other.import_data(payload)
            self.assertEqual(result["added"], 2)
            self.assertEqual(other.count(), 2)
            self.assertEqual(other.count_pinned(), 2)
            # reimportar no duplica
            result2 = other.import_data(payload)
            self.assertEqual(result2["added"], 0)
            self.assertEqual(result2["updated"], 2)
            self.assertEqual(other.count(), 2)
        finally:
            other.close()

    def test_preview_recortado(self) -> None:
        item, _ = self.storage.add_text("x" * 1000)
        public = self.storage.to_public(item)
        self.assertTrue(public["truncated"])
        self.assertLessEqual(len(public["preview"]), 400)

    def test_permisos(self) -> None:
        self.assertEqual(self.root.stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.storage.db_path.stat().st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()
