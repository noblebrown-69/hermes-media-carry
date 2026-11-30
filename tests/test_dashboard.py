"""Dashboard backend and static page tests (temporary folders only)."""
from __future__ import annotations

import importlib.util
import json
import re
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from helpers import EVENTS_FILE, ROOT, clear_events

DASH = ROOT / "dashboard"

try:
    import fastapi  # noqa: F401
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    HAVE_FASTAPI = True
except Exception:  # pragma: no cover
    HAVE_FASTAPI = False


def _stub_fastapi():
    fa = types.ModuleType("fastapi")

    class HTTPException(Exception):
        def __init__(self, status_code, detail=None):
            super().__init__(detail)
            self.status_code, self.detail = status_code, detail

    class APIRouter:
        def __init__(self):
            self.routes = {}

        def _reg(self, method, path):
            def deco(fn):
                self.routes[(method, path)] = fn
                return fn
            return deco

        def get(self, path, **kw):
            return self._reg("GET", path)

        def post(self, path, **kw):
            return self._reg("POST", path)

    class FileResponse:
        def __init__(self, path, media_type=None, **kw):
            self.path, self.media_type = Path(path), media_type

    fa.APIRouter, fa.HTTPException = APIRouter, HTTPException
    resp = types.ModuleType("fastapi.responses")
    resp.FileResponse = FileResponse
    fa.responses = resp
    return {"fastapi": fa, "fastapi.responses": resp}


class DashboardCase(unittest.TestCase):
    def setUp(self):
        from hermes_media_carry import hooks
        hooks.reset_state()
        clear_events()
        self.settings = {
            "reader_prefixes": ["skill", "read_", "search", "session_", "memory", "web_", "browser", "fact", "todo"],
            "max_age_seconds": 21600,
            "max_keys": 200,
        }
        hc = types.ModuleType("hermes_cli.config")
        hc.load_config_readonly = lambda: {"plugins": {"entries": {"media-carry": {"settings": self.settings}}}}
        parent = types.ModuleType("hermes_cli")
        parent.config = hc
        mods = {"hermes_cli": parent, "hermes_cli.config": hc}
        if not HAVE_FASTAPI:
            mods.update(_stub_fastapi())
        self._patch = mock.patch.dict(sys.modules, mods)
        self._patch.start()
        # Force a fresh plugin_api import against the stubbed hermes_cli.
        sys.modules.pop("membrane_dash_unused", None)
        for name in list(sys.modules):
            if name.endswith("media_carry_dash_api_under_test"):
                sys.modules.pop(name)
        spec = importlib.util.spec_from_file_location("media_carry_dash_api_under_test", DASH / "plugin_api.py")
        self.api = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.api)

    def tearDown(self):
        self._patch.stop()


class DashboardRoutes(DashboardCase):
    def test_overview_config_and_stats(self):
        o = self.api.overview()
        self.assertTrue(o["ok"])
        self.assertEqual(o["plugin"], "media-carry")
        self.assertEqual(o["version"], "0.1.2")
        self.assertEqual(o["config"]["max_age_seconds"], 21600)
        self.assertEqual(o["config"]["max_keys"], 200)
        self.assertIn("skill", o["config"]["reader_prefixes"])
        self.assertEqual(o["stats"]["carried"], 0)
        self.assertEqual(o["config"]["confined_prefixes"], ["terminal", "mcp_"])
        self.assertEqual(o["config"]["media_roots"], 0)
        self.assertNotIn("pending_turns", o)  # per-process state the web process cannot see
        self.assertEqual(o["history"], [])

    def test_overview_shows_carries_persisted_by_the_hook_process(self):
        # The hooks run in the gateway; simulate that by writing through the store directly
        # (a different module instance than any hooks the dashboard imported).
        import time as _time
        from hermes_media_carry import store
        store.append([
            {"action": "carried", "basename": "render.png", "reason": "appended", "ts": _time.time()},
            {"action": "root_skipped", "basename": "private.png", "reason": "outside", "ts": _time.time()},
        ])
        o = self.api.overview()
        self.assertEqual(o["stats"]["carried"], 1)
        self.assertEqual(o["stats"]["root_skipped"], 1)
        self.assertEqual([h["basename"] for h in o["history"]], ["render.png", "private.png"])
        self.assertIsNotNone(o["last_event_ts"])

    def test_overview_reads_plugin_settings(self):
        self.settings["max_age_seconds"] = 60
        self.settings["max_keys"] = 12
        o = self.api.overview()
        self.assertEqual(o["config"]["max_age_seconds"], 60)
        self.assertEqual(o["config"]["max_keys"], 12)

    def test_overview_is_read_only(self):
        import tempfile
        missing = Path(tempfile.gettempdir()) / "media-carry-overview-should-not-exist-dir"
        # overview must not create any folder; we only assert it doesn't touch a missing path we invent
        # next to a path we never pass in (it has no base_dir). It also must not write files under ROOT.
        before = {p: p.stat().st_mtime for p in (ROOT / "assets").glob("*")}
        o = self.api.overview()
        self.assertTrue(o["ok"])
        self.assertFalse(missing.exists())
        after = {p: p.stat().st_mtime for p in (ROOT / "assets").glob("*")}
        self.assertEqual(before, after)

    def test_simulated_test_carries_and_cleans_up(self):
        r = self.api.run_test()
        self.assertTrue(r["ok"] and r["dry_run"] and r["carried"])
        self.assertFalse(r["tmp_exists_after"])
        self.assertFalse(r["file_left_behind"])
        self.assertTrue(r["reply_tail"].startswith("MEDIA:"))
        self.assertTrue(r["reply_tail"].endswith("forgotten.png"))
        # Dry run: the simulation never counts as a real carry.
        self.assertFalse(EVENTS_FILE.exists())
        self.assertEqual(self.api.overview()["stats"]["carried"], 0)
        # Temporary prefix must not remain in /tmp (best-effort: no leftover named dirs).
        import tempfile, os
        leftovers = [
            p for p in Path(tempfile.gettempdir()).glob("media-carry-test-*")
            if os.path.isdir(p)
        ]
        self.assertEqual(leftovers, [])

    def test_banner_served_from_assets(self):
        resp = self.api.banner()
        path = Path(getattr(resp, "path", ""))
        self.assertEqual(path.resolve(), (ROOT / "assets" / "banner.png").resolve())
        self.assertEqual(getattr(resp, "media_type", None), "image/png")

    def test_banner_missing_is_404(self):
        self.api.BANNER_PATH = Path("/tmp/media-carry-no-such-banner.png")
        with self.assertRaises(Exception) as ctx:
            self.api.banner()
        self.assertEqual(getattr(ctx.exception, "status_code", None), 404)

    def test_health(self):
        h = self.api.health()
        self.assertTrue(h["ok"])
        self.assertEqual(h["plugin"], "media-carry")
        self.assertEqual(h["version"], "0.1.2")
        self.assertEqual(h["label"], "Hermes Media Carry")


@unittest.skipUnless(HAVE_FASTAPI, "FastAPI not installed (the Hermes dashboard venv has it)")
class DashboardHTTP(DashboardCase):
    def setUp(self):
        super().setUp()
        app = FastAPI()
        app.include_router(self.api.router, prefix="/api/plugins/media-carry")
        self.client = TestClient(app)

    def test_http_routes(self):
        self.assertEqual(self.client.get("/api/plugins/media-carry/overview").status_code, 200)
        body = self.client.post("/api/plugins/media-carry/test").json()
        self.assertTrue(body["dry_run"] and body["carried"])
        self.assertFalse(body["tmp_exists_after"])
        b = self.client.get("/api/plugins/media-carry/banner")
        self.assertEqual(b.status_code, 200)
        self.assertEqual(b.headers["content-type"], "image/png")
        self.assertEqual(b.content, (ROOT / "assets" / "banner.png").read_bytes())
        self.assertEqual(self.client.get("/api/plugins/media-carry/health").json()["version"], "0.1.2")

    def test_no_write_routes_exposed(self):
        methods = {(sorted(r.methods)[0], r.path) for r in self.api.router.routes}
        self.assertEqual(methods, {("GET", "/overview"), ("POST", "/test"), ("GET", "/banner"), ("GET", "/health")})


class DashboardStatic(unittest.TestCase):
    def test_manifest_points_at_real_files(self):
        m = json.loads((DASH / "manifest.json").read_text())
        self.assertEqual(m["name"], "media-carry")
        for key in ("entry", "css", "api"):
            self.assertTrue((DASH / m[key]).is_file(), key)
        self.assertEqual(m["version"], re.search(r"(?m)^version:\s*(\S+)", (ROOT / "plugin.yaml").read_text()).group(1))
        self.assertEqual(m["tab"]["path"], "/media-carry")
        self.assertEqual(m["tab"]["position"], "after:skills")

    def test_page_registers_and_stays_inside_the_sdk(self):
        js = (DASH / "dist" / "index.js").read_text()
        self.assertIn('window.__HERMES_PLUGINS__.register("media-carry"', js)
        for bad in ("eval(", "new Function", "import(", "http://", "https://", "document.body", "data-slot",
                    "innerHTML"):
            self.assertNotIn(bad, js, bad)
        used = set(re.findall(r'API \+ "(/[a-z-]+)"', js))
        self.assertEqual(used, {"/overview", "/test", "/banner"})

    def test_css_is_scoped_and_local(self):
        css = (DASH / "dist" / "style.css").read_text()
        self.assertNotIn("@import", css)
        self.assertNotIn("url(", css)
        selectors = re.findall(r"(?m)^([^\s@}/][^{]*)\{", css)
        for sel in selectors:
            for part in sel.split(","):
                part = part.strip()
                if part and not part.startswith(("from", "to", "50%")):
                    self.assertIn("mediacarry", part, part)

    def test_assets_dimensions(self):
        import struct

        def png_size(p):
            b = p.read_bytes()[:24]
            self.assertEqual(b[:8], b"\x89PNG\r\n\x1a\n")
            return struct.unpack(">II", b[16:24])

        self.assertEqual(png_size(ROOT / "assets" / "banner.png"), (1200, 600))
        self.assertEqual(png_size(ROOT / "assets" / "screenshot-dashboard.png"), (1280, 720))


if __name__ == "__main__":
    unittest.main()
