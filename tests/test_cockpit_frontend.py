"""LAN-49 frontend host (cockpit per LAN-155): temp-dir fixtures, no SSH, no --all collect."""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from unittest.mock import patch

_ROOT = Path(__file__).resolve().parents[1]
_TESTS = Path(__file__).resolve().parent
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))
if str(_TESTS) not in sys.path:
    sys.path.insert(0, str(_TESTS))

from aion.cockpit.api import BIND_HOST, _content_type_for, dispatch, serve  # noqa: E402
from aion.cockpit.cli import main as rebuild_main  # noqa: E402
from aion.cockpit.serve import main as serve_main  # noqa: E402

from test_cockpit_api import _normal_day  # noqa: E402


def _json_of(response: Any) -> dict:
    payload = json.loads(response.body.decode("utf-8"))
    assert isinstance(payload, dict)
    return payload


def _write_dist(root: Path, *, index_html: str = "<!doctype html><title>ok</title>\n") -> None:
    dist = root / "frontend" / "dist"
    dist.mkdir(parents=True, exist_ok=True)
    (dist / "index.html").write_text(index_html, encoding="utf-8")
    assets = dist / "assets"
    assets.mkdir(exist_ok=True)
    (assets / "app.js").write_text("console.log('local');\n", encoding="utf-8")
    (assets / "app.css").write_text("body{color:#e6e8eb}\n", encoding="utf-8")


class TestFrontendMissingDist(unittest.TestCase):
    def test_api_still_200_without_dist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _normal_day(root)
            self.assertEqual(rebuild_main(["--date", "2026-09-15", "--root", str(root)]), 0)
            response = dispatch(root, "GET", "/api/fleet?date=2026-09-15")
            self.assertEqual(response.status, 200)
            body = _json_of(response)
            self.assertEqual(body["date"], "2026-09-15")
            page = dispatch(root, "GET", "/")
            self.assertNotEqual(page.status, 500)
            missing = _json_of(page)
            self.assertEqual(missing["error"], "frontend_missing")
            self.assertIn("git pull", missing["hint"])
            self.assertIn("npm ci", missing["hint"])
            self.assertIn("npm run build", missing["hint"])
            self.assertNotIn("npm install", missing["hint"])
            self.assertNotIn("npm install", missing["message"])
            self.assertIn("不装 Node", missing["hint"])


class TestFrontendStaticHost(unittest.TestCase):
    def test_get_root_not_500_with_dist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_dist(root, index_html="<!doctype html><title>workbench</title>\n")
            response = dispatch(root, "GET", "/")
            self.assertNotEqual(response.status, 500)
            self.assertEqual(response.status, 200)
            self.assertIn("text/html", response.content_type)
            self.assertIn(b"workbench", response.body)
            spa = dispatch(root, "GET", "/day")
            self.assertEqual(spa.status, 200)
            self.assertIn(b"workbench", spa.body)
            for wall_path in ("/wall", "/wall?scene=fleet&lock=1"):
                wall = dispatch(root, "GET", wall_path)
                self.assertEqual(wall.status, 200)
                self.assertIn("text/html", wall.content_type)
                self.assertIn(b"workbench", wall.body)
            asset = dispatch(root, "GET", "/assets/app.js")
            self.assertEqual(asset.status, 200)
            self.assertIn("javascript", asset.content_type)
            self.assertIn(b"console.log", asset.body)

    def test_static_does_not_host_runtime_trees(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _normal_day(root)
            _write_dist(root)
            cases = (
                "/raw/2026-09-15/dev-ok/display_version.txt",
                "/backups/2026-09-15/dev-ok.cfg",
                "/data/2026-09-15/summary_basic.json",
                "/reports/2026-09-15/analysis.json",
            )
            for path in cases:
                response = dispatch(root, "GET", path)
                self.assertEqual(response.status, 404, msg=path)
                self.assertNotIn(b"SECRET-RAW-BODY", response.body)
                self.assertNotIn(b"SECRET-CFG", response.body)
            unknown_api = dispatch(root, "GET", "/api/does-not-exist")
            self.assertEqual(unknown_api.status, 404)
            self.assertEqual(_json_of(unknown_api)["error"], "not_found")

    def test_static_paths_cannot_leave_dist(self) -> None:
        # LAN-197 (CodeQL py/path-injection on serve_frontend): encoded "..", backslashes and
        # a symlink inside dist must never serve a file from outside frontend/dist.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_dist(root)
            (root / "outside.txt").write_text("SECRET-OUTSIDE-DIST\n", encoding="utf-8")
            (root / "frontend" / "outside.js").write_text("SECRET-OUTSIDE-DIST\n", encoding="utf-8")
            cases = [
                "/../../outside.txt",
                "/%2e%2e/%2e%2e/outside.txt",
                "/..%2f..%2foutside.txt",
                "/assets/..%2f..%2f..%2foutside.txt",
                "/assets/..%5c..%5c..%5coutside.txt",
                "/..%5coutside.js",
            ]
            link = root / "frontend" / "dist" / "assets" / "link.js"
            try:
                link.symlink_to(root / "frontend" / "outside.js")
                cases.append("/assets/link.js")
            except (OSError, NotImplementedError):
                pass
            for path in cases:
                response = dispatch(root, "GET", path)
                self.assertNotIn(b"SECRET-OUTSIDE-DIST", response.body, msg=path)
                self.assertIn(response.status, (200, 404), msg=path)
                if response.status == 200:
                    self.assertIn(b"<title>ok</title>", response.body, msg=path)


class TestFrontendHttpHeaders(unittest.TestCase):
    def test_only_files_named_by_their_content_are_kept(self) -> None:
        # LAN-255: fonts were fetched again on every reload. A name without a digest must never be kept for good.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_dist(root)
            dist = root / "frontend" / "dist"
            for name in ("assets/NotoSansSC-007-5jX7iNMC.woff2", "assets/index-_a-Bc9Zz.js", "assets/plain.woff2", "icon-5jX7iNMC.svg"):
                (dist / name).write_bytes(b"x")
            keep = "private, max-age=31536000, immutable"
            expected = {
                "/assets/NotoSansSC-007-5jX7iNMC.woff2": keep,
                "/assets/index-_a-Bc9Zz.js": keep,
                "/assets/app.js": "no-cache",
                "/assets/plain.woff2": "no-cache",
                "/icon-5jX7iNMC.svg": "no-cache",
                "/": "no-cache",
                "/index.html": "no-cache",
                "/next/risks": "no-cache",
                "/assets/Gone-5jX7iNMC.woff2": None,  # a 404 is not kept either
            }
            for path, value in expected.items():
                self.assertEqual(dict(dispatch(root, "GET", path).extra_headers).get("Cache-Control"), value, msg=path)

    def test_every_file_of_the_dist_has_a_type_of_our_own(self) -> None:
        # The table of the system differs between Python versions and machines.
        dist = _ROOT / "frontend" / "dist"
        with patch("aion.cockpit.api.mimetypes.guess_type", return_value=(None, None)):
            for path in dist.rglob("*"):
                if path.is_file():
                    self.assertNotEqual(_content_type_for(path), "application/octet-stream", msg=path.name)
            self.assertEqual(_content_type_for(Path("arch-wide.webp")), "image/webp")

    def test_host_flag_rejected(self) -> None:
        code = serve_main(["--host", "0.0.0.0"])
        self.assertEqual(code, 2)
        with self.assertRaises(ValueError):
            with tempfile.TemporaryDirectory() as tmp:
                serve(Path(tmp), host="0.0.0.0", port=0)

    def test_csp_and_loopback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _normal_day(root)
            _write_dist(root, index_html="<!doctype html><title>shell</title>\n")
            self.assertEqual(rebuild_main(["--date", "2026-09-15", "--root", str(root)]), 0)
            httpd = serve(root, port=0)
            try:
                host, port = httpd.server_address[:2]
                self.assertEqual(host, BIND_HOST)
                self.assertNotEqual(host, "0.0.0.0")
                thread = threading.Thread(target=httpd.serve_forever, daemon=True)
                thread.start()
                with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/api/fleet?date=2026-09-15",
                    timeout=5,
                ) as api:
                    self.assertEqual(api.status, 200)
                    self.assertEqual(api.headers.get("X-Content-Type-Options"), "nosniff")
                    self.assertEqual(api.headers.get("X-Frame-Options"), "DENY")
                    self.assertEqual(api.headers.get("Referrer-Policy"), "no-referrer")
                    self.assertEqual(
                        api.headers.get("Content-Security-Policy"),
                        "default-src 'self'",
                    )
                with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/",
                    timeout=5,
                ) as page:
                    self.assertEqual(page.status, 200)
                    self.assertIn(b"shell", page.read())
                    self.assertEqual(
                        page.headers.get("Content-Security-Policy"),
                        "default-src 'self'",
                    )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(
                        f"http://127.0.0.1:{port}/raw/2026-09-15/dev-ok/display_version.txt",
                        timeout=5,
                    )
                self.assertEqual(ctx.exception.code, 404)
            finally:
                httpd.shutdown()
                httpd.server_close()


class TestCommittedFrontendDist(unittest.TestCase):
    def test_repo_get_root_is_html_not_missing(self) -> None:
        index = _ROOT / "frontend" / "dist" / "index.html"
        self.assertTrue(index.is_file(), "frontend/dist/index.html must ship in the repo")
        response = dispatch(_ROOT, "GET", "/")
        self.assertEqual(response.status, 200)
        self.assertIn("text/html", response.content_type)
        self.assertIn("夜巡".encode("utf-8"), response.body)
        self.assertNotIn(b"AION", response.body)
        self.assertNotIn(b"AXION", response.body)
        self.assertNotIn(b"frontend_missing", response.body)

    def test_every_shipped_asset_is_named_by_its_content(self) -> None:
        # The browser keeps these for a year, so a file put there by hand under a fixed name would never update.
        dist = _ROOT / "frontend" / "dist"
        self.assertFalse((_ROOT / "frontend" / "public" / "assets").exists())
        for path in sorted((dist / "assets").iterdir()):
            headers = dict(dispatch(_ROOT, "GET", f"/assets/{path.name}").extra_headers)
            self.assertIn("immutable", headers.get("Cache-Control", ""), msg=path.name)

    def test_repo_get_wall_returns_index_html(self) -> None:
        index_bytes = (_ROOT / "frontend" / "dist" / "index.html").read_bytes()
        for path in ("/wall", "/wall?scene=fleet&lock=1"):
            response = dispatch(_ROOT, "GET", path)
            self.assertEqual(response.status, 200, msg=path)
            self.assertIn("text/html", response.content_type, msg=path)
            self.assertEqual(response.body, index_bytes, msg=path)

    def test_repo_backups_route_falls_back_to_index_html(self) -> None:
        # LAN-170: /deck/backups is an SPA route; /export/backup/... is never the SPA.
        index_bytes = (_ROOT / "frontend" / "dist" / "index.html").read_bytes()
        for path in ("/deck/backups", "/deck/backups?month=2026-12&changed=1"):
            response = dispatch(_ROOT, "GET", path)
            self.assertEqual(response.status, 200, msg=path)
            self.assertEqual(response.body, index_bytes, msg=path)
        response = dispatch(_ROOT, "GET", "/export/backup/2026-12-01/no-such-device.cfg")
        self.assertEqual(response.status, 404)
        self.assertIn("application/json", response.content_type)

    def test_dist_ships_backups_module(self) -> None:
        assets = _ROOT / "frontend" / "dist" / "assets"
        text = "".join(p.read_text(encoding="utf-8") for p in sorted(assets.glob("*.js")))
        for needle in ("/deck/backups", "配置备份", "BACKUPS", "api/backups?month=", "export/backup/"):
            self.assertIn(needle, text, msg=needle)

    def test_repo_next_routes_fall_back_to_index_html(self) -> None:
        # LAN-243: the new cockpit is the same index.html; the page picks the app from the path.
        index_bytes = (_ROOT / "frontend" / "dist" / "index.html").read_bytes()
        for path in ("/next", "/next/risks", "/deck/device/dev-01?date=2026-12-23", "/old/deck/risks", "/wall"):
            response = dispatch(_ROOT, "GET", path)
            self.assertEqual(response.status, 200, msg=path)
            self.assertEqual(response.body, index_bytes, msg=path)

    def test_dist_keeps_next_and_deck_styles_apart(self) -> None:
        # LAN-243: index.html loads no style sheet itself, and neither sheet holds the other's rules.
        dist = _ROOT / "frontend" / "dist"
        self.assertNotIn(".css", (dist / "index.html").read_text(encoding="utf-8"))
        sheets = [p.read_text(encoding="utf-8") for p in sorted((dist / "assets").glob("*.css"))]
        new = [text for text in sheets if "--night-gap" in text]
        old = [text for text in sheets if ".rail-brand" in text]
        self.assertEqual((len(new), len(old)), (1, 1))
        self.assertNotIn(".rail-brand", new[0])
        self.assertIn("Host Grotesk", new[0])
        self.assertNotIn("Host Grotesk", old[0])
        self.assertNotIn("http", new[0], "the new cockpit must not fetch anything from outside")

    def test_dist_favicon_is_yexun_mark(self) -> None:
        favicon = _ROOT / "frontend" / "dist" / "favicon.svg"
        self.assertTrue(favicon.is_file(), "frontend/dist/favicon.svg must ship in the repo")
        svg = favicon.read_text(encoding="utf-8")
        self.assertIn("<title>夜巡</title>", svg)
        self.assertIn("#ff6a2b", svg)

    def test_dist_ships_yexun_fonts_without_legacy_fonts(self) -> None:
        assets = _ROOT / "frontend" / "dist" / "assets"
        woff2_names = [p.name for p in assets.glob("*.woff2")]
        for required_prefix in (
            "NotoSerifSC-SemiBold-Subset",
            "NotoSerifSC-Black-Subset",
            "YexunMono-Regular-Subset",
            "YexunMono-Medium-Subset",
            "HedvigLettersSerif-Latin",
            "HostGrotesk-Latin",
            "NotoSansSC-",
        ):
            self.assertTrue(
                any(name.startswith(required_prefix) for name in woff2_names),
                f"missing {required_prefix} woff2 in {woff2_names}",
            )
        for legacy in ("Geist", "AionDisplay", "Oxanium", "YexunSans"):
            self.assertFalse(
                any(legacy in name for name in woff2_names),
                f"legacy font {legacy} must not ship in {woff2_names}",
            )

    def test_dist_contains_no_uppercase_aion_or_axion(self) -> None:
        dist = _ROOT / "frontend" / "dist"
        targets = [dist / "index.html", dist / "favicon.svg"]
        assets = dist / "assets"
        targets.extend(sorted(assets.glob("*.js")))
        targets.extend(sorted(assets.glob("*.css")))
        for path in targets:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("AION", text, msg=f"unexpected uppercase AION in {path.name}")
            self.assertNotIn("AXION", text, msg=f"unexpected uppercase AXION in {path.name}")


if __name__ == "__main__":
    unittest.main()
