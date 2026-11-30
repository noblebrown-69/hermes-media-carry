"""Hermes Media Carry dashboard backend — mounted at /api/plugins/media-carry/.

The hooks fire in the gateway / TUI process, not in this web process, so the
overview reads the stats they persist to the selected profile's
``plugin-data/media-carry/events.json`` (see hermes_media_carry/store.py). It
never writes. The simulated forgotten-MEDIA test runs the real hooks in
dry-run mode inside a TemporaryDirectory, so it never counts as a carry and
never writes into user directories. Also: the banner artwork and a health
probe. FastAPI ships with the dashboard process; this plugin does not declare
it as a dependency. The dashboard host scopes each request to the selected
profile and gates it behind dashboard auth.
"""
from __future__ import annotations

import hashlib
import importlib
import importlib.util
import json
import sys
import tempfile
import time
from pathlib import Path
from types import ModuleType
from typing import Any, Dict

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

router = APIRouter()

_ROOT = Path(__file__).resolve().parents[1]


def _load_library() -> ModuleType:
    """Import this install's ``hermes_media_carry`` package by path, under a private name.

    The dashboard imports this file on its own, outside the plugin package, so a
    relative import is not available. Putting the plugin folder on ``sys.path``
    would let its folders shadow Hermes' own top-level modules for the rest of
    the process, so the package is loaded from its path instead, under a name
    unique to this install (two profiles' installs never share module state).
    """
    pkg_dir = _ROOT / "hermes_media_carry"
    name = "_hermes_media_carry_" + hashlib.sha1(str(pkg_dir).encode()).hexdigest()[:12]
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(
        name, pkg_dir / "__init__.py", submodule_search_locations=[str(pkg_dir)])
    if spec is None or spec.loader is None:  # pragma: no cover - broken install
        raise ImportError(f"cannot load {pkg_dir}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


_lib = _load_library()
__version__ = _lib.__version__
hooks = importlib.import_module(".hooks", _lib.__name__)
store = importlib.import_module(".store", _lib.__name__)
_config = importlib.import_module(".config", _lib.__name__)
PLUGIN_ID = _config.PLUGIN_ID
Settings = _config.Settings
settings_from_hermes = _config.settings_from_hermes

BANNER_PATH = _ROOT / "assets" / "banner.png"


def _settings() -> Settings:
    return settings_from_hermes()


def overview() -> Dict[str, Any]:
    cfg = _settings()
    state = store.load()
    # Basenames only — never echo full paths from a live session into the UI.
    history = [
        {
            "action": ev.get("action"),
            "basename": ev.get("basename"),
            "reason": ev.get("reason"),
            "age_seconds": round(time.time() - float(ev["ts"]), 1) if ev.get("ts") else None,
        }
        for ev in state["history"][-20:]
    ]
    return {
        "ok": True,
        "plugin": PLUGIN_ID,
        "version": __version__,
        "config": {
            "reader_prefixes": list(cfg.reader_prefixes),
            "confined_prefixes": list(cfg.confined_prefixes),
            "media_roots": len(cfg.media_roots),
            "max_age_seconds": cfg.max_age_seconds,
            "max_keys": cfg.max_keys,
        },
        "stats": state["stats"],
        "last_event_ts": state["updated"],
        "history": history,
    }


@router.get("/overview")
def overview_route() -> Dict[str, Any]:
    return overview()


def run_test() -> Dict[str, Any]:
    """Simulate a tool that printed MEDIA:<path> and a reply that forgot it.

    Runs the real hooks under ``hooks.dry_run()`` so nothing reaches the shared
    stats file, inside a TemporaryDirectory that is always cleaned up.
    """
    cfg = _settings()
    sid, tid = "dashboard-test", f"t-{time.time_ns()}"
    with hooks.dry_run(), tempfile.TemporaryDirectory(prefix="media-carry-test-") as tmp:
        image = Path(tmp) / "forgotten.png"
        image.write_bytes(b"\x89PNG\r\n\x1a\n")
        result = json.dumps({"output": f"render done\nMEDIA:{image}\n", "exit_code": 0})
        hooks.on_post_tool_call(
            result=result, session_id=sid, turn_id=tid, tool_name="image_render", settings=cfg
        )
        reply = hooks.on_transform_llm_output(
            response_text="Here is the analysis of the image.",
            session_id=sid,
            turn_id=tid,
            settings=cfg,
        )
    carried = isinstance(reply, str) and reply.endswith("\n\nMEDIA:" + str(image))
    return {
        "ok": carried,
        "dry_run": True,
        "carried": carried,
        "tmp_exists_after": Path(tmp).exists(),
        "file_left_behind": image.exists(),
        "reply_tail": reply.splitlines()[-1] if carried else "",
    }


@router.post("/test")
def test_route() -> Dict[str, Any]:
    return run_test()


@router.get("/banner")
def banner():
    """Plugin artwork at assets/banner.png, served unchanged."""
    if not BANNER_PATH.is_file():
        raise HTTPException(status_code=404, detail="assets/banner.png is not in the plugin")
    return FileResponse(BANNER_PATH, media_type="image/png", content_disposition_type="inline")


@router.get("/health")
def health() -> Dict[str, Any]:
    return {"ok": True, "plugin": PLUGIN_ID, "label": "Hermes Media Carry", "version": __version__}
