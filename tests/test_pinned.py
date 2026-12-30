"""Los fijados sobreviven a limpiar todo y a la purga (requisito estricto)."""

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


class PinnedSurvivalTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.storage = Storage(Path(self._tmp.name))
        self.pinned, _ = self.storage.add_text("fijada para siempre")
        self.storage.set_pinned(self.pinned["uuid"], True)
        for i in range(4):
            self.storage.add_text(f"temporal {i}")
            time.sleep(0.001)

    def tearDown(self) -> None:
        self.storage.close()
        self._tmp.cleanup()

    def test_sobrevive_limpiar_todo(self) -> None:
        removed = self.storage.clear(include_pinned=False, protect_pinned=True)
        self.assertEqual(removed, 4)
        self.assertEqual(self.storage.count(), 1)
        self.assertIsNotNone(self.storage.get(self.pinned["uuid"]))
        self.assertTrue(self.storage.get(self.pinned["uuid"])["pinned"])

    def test_sobrevive_limpiar_con_flag_explicito_si_esta_protegido(self) -> None:
        # include_pinned=True borra también los fijados (acción explícita)
        removed = self.storage.clear(include_pinned=True, protect_pinned=True)
        self.assertEqual(removed, 5)
        self.assertEqual(self.storage.count(), 0)

    def test_ajuste_desactivado_borra_tambien_los_fijados(self) -> None:
        removed = self.storage.clear(include_pinned=False, protect_pinned=False)
        self.assertEqual(removed, 5)
        self.assertEqual(self.storage.count(), 0)

    def test_sobrevive_purga_por_antiguedad(self) -> None:
        # Envejecer todas las entradas 60 días en la BD
        self.storage._db.execute(
            "UPDATE items SET updated_at = ?", (time.time() - 60 * 86400,)
        )
        self.storage._db.commit()
        removed = self.storage.prune(max_items=0, max_age_days=30, protect_pinned=True)
        self.assertEqual(removed, 4)
        self.assertIsNotNone(self.storage.get(self.pinned["uuid"]))

    def test_sobrevive_purga_por_numero(self) -> None:
        removed = self.storage.prune(max_items=1, max_age_days=0, protect_pinned=True)
        self.assertEqual(removed, 3)
        uuids = [i["uuid"] for i in self.storage.list_items()]
        self.assertIn(self.pinned["uuid"], uuids)
        self.assertEqual(len(uuids), 2)  # fijada + 1 reciente

    def test_fijado_siempre_arriba(self) -> None:
        ordered = self.storage.list_items()
        self.assertEqual(ordered[0]["uuid"], self.pinned["uuid"])
        self.assertEqual(self.storage.list_items(only_pinned=True)[0]["uuid"], self.pinned["uuid"])


if __name__ == "__main__":
    unittest.main()
