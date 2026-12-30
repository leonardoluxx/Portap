"""Pruebas unitarias del comprobador opcional de actualizaciones."""

from __future__ import annotations

import io
import json
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "lib") not in sys.path:
    sys.path.insert(0, str(ROOT / "lib"))

from portap import updater  # noqa: E402


class _FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class UpdaterTest(unittest.TestCase):
    def test_comparacion_de_versiones(self) -> None:
        self.assertTrue(updater.is_newer("1.0.1", "1.0.0"))
        self.assertTrue(updater.is_newer("v1.2.0", "1.1.9"))
        self.assertTrue(updater.is_newer("2.0", "1.9.9"))
        self.assertFalse(updater.is_newer("1.0.0", "1.0.0"))
        self.assertFalse(updater.is_newer("0.9.9", "1.0.0"))

    def test_bloquea_urls_no_confiables(self) -> None:
        res = updater.check_for_updates(api_url="http://evil.example/latest")
        self.assertEqual(res.status, "error")
        self.assertFalse(updater._is_trusted_url("https://evil.example/portap_1.0.1_all.deb"))
        self.assertFalse(updater._is_trusted_url("file:///etc/passwd"))
        self.assertTrue(
            updater._is_trusted_url("https://github.com/leonardoluxx/Portap/releases/tag/v1.0.1")
        )

    def test_actualizacion_disponible_con_deb(self) -> None:
        payload = {
            "tag_name": "v1.1.0",
            "html_url": "https://github.com/leonardoluxx/Portap/releases/tag/v1.1.0",
            "body": "Mejoras de rendimiento.",
            "assets": [
                {
                    "name": "portap_1.1.0_all.deb",
                    "browser_download_url": "https://github.com/leonardoluxx/Portap/releases/download/v1.1.0/portap_1.1.0_all.deb",
                    "digest": "sha256:" + "a" * 64,
                }
            ],
        }
        with mock.patch(
            "urllib.request.urlopen",
            return_value=_FakeResp(json.dumps(payload).encode("utf-8")),
        ):
            res = updater.check_for_updates(current_version="1.0.0")
        self.assertEqual(res.status, "update-available")
        self.assertEqual(res.latest_version, "1.1.0")
        self.assertEqual(res.deb_name, "portap_1.1.0_all.deb")
        self.assertEqual(res.deb_sha256, "a" * 64)

    def test_al_dia(self) -> None:
        payload = {"tag_name": "v1.0.0", "assets": []}
        with mock.patch(
            "urllib.request.urlopen",
            return_value=_FakeResp(json.dumps(payload).encode("utf-8")),
        ):
            res = updater.check_for_updates(current_version="1.0.0")
        self.assertEqual(res.status, "up-to-date")

    def test_repo_privado_o_sin_releases_404(self) -> None:
        err = urllib.error.HTTPError(updater.LATEST_API_URL, 404, "Not Found", {}, None)
        with mock.patch("urllib.request.urlopen", side_effect=err):
            res = updater.check_for_updates(current_version="1.0.0")
        self.assertEqual(res.status, "no-release")

    def test_sin_red(self) -> None:
        with mock.patch(
            "urllib.request.urlopen", side_effect=urllib.error.URLError("offline")
        ):
            res = updater.check_for_updates(current_version="1.0.0")
        self.assertEqual(res.status, "error")


if __name__ == "__main__":
    unittest.main()
