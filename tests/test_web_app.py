"""Pasang dashboard sebagai aplikasi: manifest + ikon (17 Des 2026)."""

import struct

from app.web import layout
from tests.test_web import web  # noqa: F401  (fixture klien)


def test_manifest_dan_ikon_bisa_diambil_tanpa_login(web):
    r = web.get("/dashboard/app/manifest.webmanifest")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/manifest+json")
    data = r.json()
    assert data["name"] == "Asisten" and data["start_url"] == "/dashboard" and data["display"] == "standalone"
    for icon in data["icons"]:
        png = web.get(icon["src"])
        assert png.status_code == 200 and png.headers["content-type"] == "image/png"
        width, height = struct.unpack(">II", png.content[16:24])
        assert f"{width}x{height}" == icon["sizes"]
    assert web.get("/dashboard/app/apple-touch-icon.png").status_code == 200
    assert web.get("/dashboard/app/rahasia.txt").status_code == 404


def test_halaman_menautkan_manifest_dan_csp_mengizinkannya(web):
    r = web.get("/dashboard/login")
    assert '<link rel="manifest" href="/dashboard/app/manifest.webmanifest">' in r.text
    assert "manifest-src 'self'" in r.headers["content-security-policy"]
    assert layout.APP_NAME == "Asisten"
