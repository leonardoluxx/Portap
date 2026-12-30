"""Comprobaciones del empaquetado Debian (estáticas y del .deb si ya existe)."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))

from portap import __version__  # noqa: E402


class StaticPackagingTest(unittest.TestCase):
    def test_control(self) -> None:
        text = (ROOT / "debian" / "control").read_text(encoding="utf-8")
        fields = {}
        for line in text.splitlines():
            if line and not line.startswith(" ") and ":" in line:
                key, _, value = line.partition(":")
                fields[key.strip()] = value.strip()
        self.assertEqual(fields.get("Package"), "portap")
        self.assertEqual(fields.get("Version"), __version__)
        self.assertEqual(fields.get("Architecture"), "all")
        self.assertIn("python3-gi", fields.get("Depends", ""))
        self.assertIn("gir1.2-gtk-3.0", fields.get("Depends", ""))
        self.assertIn("libxtst6", fields.get("Depends", ""))
        self.assertIn("libx11-6", fields.get("Depends", ""))
        self.assertIn("libglib2.0-bin", fields.get("Depends", ""))
        self.assertIn("@", fields.get("Maintainer", ""))
        self.assertIn("Description:", text)

    def test_changelog_coincide_con_version(self) -> None:
        first = (ROOT / "debian" / "changelog").read_text(encoding="utf-8").splitlines()[0]
        self.assertEqual(first.split()[0], "portap")
        self.assertEqual(first.split()[1].strip("()"), __version__)

    def test_copyright(self) -> None:
        text = (ROOT / "debian" / "copyright").read_text(encoding="utf-8")
        self.assertIn("Format:", text)
        self.assertIn("License: MIT", text)

    def test_scripts_de_mantenedor(self) -> None:
        for name in ("postinst", "prerm", "postrm"):
            path = ROOT / "debian" / name
            self.assertTrue(path.exists(), name)
            self.assertTrue(path.stat().st_mode & 0o111, f"{name} debe ser ejecutable")
            result = subprocess.run(
                ["sh", "-n", str(path)], capture_output=True, text=True
            )
            self.assertEqual(result.returncode, 0, f"{name}: {result.stderr}")
        postinst = (ROOT / "debian" / "postinst").read_text(encoding="utf-8")
        self.assertIn("glib-compile-schemas", postinst)
        prerm = (ROOT / "debian" / "prerm").read_text(encoding="utf-8")
        self.assertIn("remove-shortcuts", prerm)
        self.assertIn("portapd", prerm)
        postrm = (ROOT / "debian" / "postrm").read_text(encoding="utf-8")
        self.assertIn("purge", postrm)
        self.assertIn("purge-user-data", postrm)

    def test_install_apunta_a_ficheros_existentes(self) -> None:
        lines = (ROOT / "debian" / "install").read_text(encoding="utf-8").splitlines()
        entries = [l.split() for l in lines if l.strip() and not l.startswith("#")]
        self.assertGreaterEqual(len(entries), 8)
        for src, dest in entries:
            self.assertTrue((ROOT / src).exists(), f"debian/install: falta {src}")
            self.assertFalse(dest.startswith("/"), dest)
        dests = [dest for _src, dest in entries]
        for required in (
            "usr/bin/portap",
            "usr/bin/portapd",
            "usr/bin/portapctl",
            "usr/bin/portap-settings",
            "usr/lib/portap/portap",
            "usr/share/glib-2.0/schemas/org.portap.clipboard.gschema.xml",
            "usr/share/applications/portap.desktop",
            "etc/xdg/autostart/portap-daemon.desktop",
            "usr/share/icons/hicolor/scalable/apps/portap.svg",
        ):
            self.assertIn(required, dests)

    def test_sin_rutas_personales_ni_restos(self) -> None:
        for path in list((ROOT / "debian").glob("*")) + [
            ROOT / "data" / "portap.desktop",
            ROOT / "data" / "portap-settings.desktop",
            ROOT / "data" / "portap-daemon.desktop",
            ROOT / "data" / "org.portap.clipboard.gschema.xml",
        ]:
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            # se permite /home/* (glob de postinst), pero no rutas de un usuario concreto
            self.assertIsNone(
                re.search(r"/home/(?!\*)[A-Za-z0-9_.-]+", text), str(path)
            )
            if path.name != "postinst":  # postinst detecta la instalación dev v0.x
                self.assertNotIn("clipmint", text.lower(), str(path))

    def test_script_de_construccion(self) -> None:
        path = ROOT / "scripts" / "build-deb.sh"
        self.assertTrue(path.exists())
        result = subprocess.run(["bash", "-n", str(path)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        content = path.read_text(encoding="utf-8")
        self.assertIn("dpkg-deb", content)
        self.assertIn("--root-owner-group", content)


@unittest.skipUnless(shutil.which("dpkg-deb"), "requiere dpkg-deb")
class BuiltPackageTest(unittest.TestCase):
    """Si dist/portap_<versión>_all.deb existe, se inspecciona."""

    def setUp(self) -> None:
        self.deb = ROOT / "dist" / f"portap_{__version__}_all.deb"
        if not self.deb.exists():
            self.skipTest("el .deb no está construido todavía (ejecuta scripts/build-deb.sh)")

    def test_info(self) -> None:
        result = subprocess.run(
            ["dpkg-deb", "--info", str(self.deb)], capture_output=True, text=True, check=True
        )
        out = result.stdout
        self.assertIn("Package: portap", out)
        self.assertIn(f"Version: {__version__}", out)
        self.assertIn("Architecture: all", out)
        self.assertIn("postinst", out)
        self.assertIn("prerm", out)
        self.assertIn("postrm", out)

    def test_contenido(self) -> None:
        result = subprocess.run(
            ["dpkg-deb", "--contents", str(self.deb)],
            capture_output=True,
            text=True,
            check=True,
        )
        out = result.stdout
        expected = [
            "./usr/bin/portap",
            "./usr/bin/portapd",
            "./usr/bin/portapctl",
            "./usr/bin/portap-settings",
            "./usr/lib/portap/portap/__init__.py",
            "./usr/lib/portap/portap/daemon.py",
            "./usr/lib/portap/portap/panel.py",
            "./usr/lib/portap/portap/settings_window.py",
            "./usr/lib/portap/portap/style.css",
            "./usr/share/glib-2.0/schemas/org.portap.clipboard.gschema.xml",
            "./usr/share/applications/portap.desktop",
            "./usr/share/applications/portap-settings.desktop",
            "./usr/share/icons/hicolor/scalable/apps/portap.svg",
            "./etc/xdg/autostart/portap-daemon.desktop",
            "./usr/share/doc/portap/copyright",
            "./usr/share/doc/portap/README.md",
            "./usr/share/doc/portap/changelog.Debian.gz",
        ]
        for entry in expected:
            self.assertIn(entry, out, f"falta {entry} en el paquete")
        self.assertNotIn("__pycache__", out)
        self.assertNotIn(".pyc", out)
        self.assertNotIn("/home/", out)

    def test_scripts_en_el_paquete(self) -> None:
        result = subprocess.run(
            ["dpkg-deb", "--ctrl-tarfile", str(self.deb)],
            capture_output=True,
            check=True,
        )
        listing = subprocess.run(
            ["tar", "-tf", "-"], input=result.stdout, capture_output=True, check=True
        ).stdout.decode()
        for script in ("postinst", "prerm", "postrm", "md5sums", "control"):
            self.assertIn(script, listing)
        # contenido de los scripts de mantenimiento
        def ctrl_file(name: str) -> str:
            extracted = subprocess.run(
                ["dpkg-deb", "--ctrl-tarfile", str(self.deb)],
                capture_output=True,
                check=True,
            ).stdout
            return subprocess.run(
                ["tar", "-xOf", "-", f"./{name}"],
                input=extracted,
                capture_output=True,
                check=True,
            ).stdout.decode()

        postinst = ctrl_file("postinst")
        self.assertIn("glib-compile-schemas", postinst)
        self.assertIn("update-desktop-database", postinst)
        prerm = ctrl_file("prerm")
        self.assertIn("remove-shortcuts", prerm)
        self.assertIn("portapd", prerm)
        postrm = ctrl_file("postrm")
        self.assertIn("purge-user-data", postrm)
        control = ctrl_file("control")
        self.assertIn("Package: portap", control)


if __name__ == "__main__":
    unittest.main()
