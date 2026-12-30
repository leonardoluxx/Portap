"""Documentación: español e inglés completos, enlazados y sin rutas locales."""

from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))
DOCS = ["architecture", "settings", "security-privacy", "install-dev", "packaging"]


class DocsTest(unittest.TestCase):
    def test_documentos_en_ingles_existen(self) -> None:
        self.assertTrue((ROOT / "README.en.md").is_file())
        for name in DOCS:
            path = ROOT / "docs" / "en" / f"{name}.md"
            self.assertTrue(path.is_file(), f"falta {path}")
            text = path.read_text(encoding="utf-8")
            self.assertGreater(len(text), 1500, f"{path} parece incompleto")
            # sin secciones en español típicas del original
            self.assertNotIn("## Ajustes", text)
            self.assertNotIn("## Contenido", text)

    def test_enlaces_cruzados_de_idioma(self) -> None:
        self.assertIn("README.en.md", (ROOT / "README.md").read_text(encoding="utf-8"))
        self.assertIn("README.md", (ROOT / "README.en.md").read_text(encoding="utf-8"))
        for name in DOCS:
            es = (ROOT / "docs" / f"{name}.md").read_text(encoding="utf-8")
            en = (ROOT / "docs" / "en" / f"{name}.md").read_text(encoding="utf-8")
            self.assertIn(f"en/{name}.md", es, f"docs/{name}.md sin enlace a inglés")
            self.assertIn(f"../{name}.md", en, f"docs/en/{name}.md sin enlace a español")
            self.assertRegex(es.splitlines()[0], r"^# ")
            self.assertRegex(en.splitlines()[0], r"^# ")

    def test_documentacion_sin_rutas_personales_ni_versiones_viejas(self) -> None:
        textos = [ROOT / "README.md", ROOT / "README.en.md"]
        textos += [ROOT / "docs" / f"{name}.md" for name in DOCS]
        textos += [ROOT / "docs" / "en" / f"{name}.md" for name in DOCS]
        for path in textos:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("/home/" + "leonardoluxx", text, str(path))
            self.assertNotRegex(text, r"portap_1\.[1-8]\.\d+_all\.deb", str(path))
        # versión actual en los documentos que la citan
        from portap import __version__
        for path in (ROOT / "docs" / "settings.md", ROOT / "docs" / "en" / "settings.md"):
            self.assertIn(__version__, path.read_text(encoding="utf-8"), str(path))

    def test_tablas_markdown_bien_formadas(self) -> None:
        for path in [ROOT / "docs" / f"{n}.md" for n in DOCS]:
            lines = path.read_text(encoding="utf-8").splitlines()
            in_table = False
            cols = 0
            for i, line in enumerate(lines, 1):
                if line.startswith("|"):
                    cells = len([c for c in re.split(r"(?<!\\)\|", line.strip())[1:-1]])
                    if not in_table:
                        in_table, cols = True, cells
                    else:
                        self.assertEqual(cells, cols, f"{path}:{i} columnas {cells} != {cols}")
                else:
                    in_table = False
            # la tabla de Historial no debe quedar partida por una subsección
            text = "\n".join(lines)
            if "## Historial" in text:
                hist = text.split("## Historial", 1)[1].split("## ", 1)[0]
                self.assertNotIn("### ", hist.split("\n\n")[0], "subsección dentro de la tabla")


if __name__ == "__main__":
    unittest.main()
