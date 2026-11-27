"""Hermes Media Carry dashboard backend — mounted at /api/plugins/media-carry/.

Read-only by design: an overview of in-memory carry stats, a simulated
forgotten-MEDIA test that uses a TemporaryDirectory (cleaned up, never
writes into user directories), the banner artwork and a health probe.
FastAPI ships with the dashboard process; this plugin does not declare it
as a dependency. The dashboard host scopes each request to the selected
profile and gates it behind dashboard auth.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

router = APIRouter()

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from hermes_media_carry import __version__, hooks  # noqa: E402
from hermes_media_carry.config import PLUGIN_ID, Settings, load_settings, settings_from_hermes  # noqa: E402

BANNER_PATH = _ROOT / "assets" / "banner.png"


def _settings() -> Settings:
    try:
        from hermes_cli.config import load_config_readonly
        cfg = load_config_readonly() or {}
    except Exception:
        return settings_from_hermes()
    entries = ((cfg.get("plugins") or {}).get("entries") or {})
    raw = (entries.get(PLUGIN_ID) or {}).get("settings") or {}
    if not isinstance(raw, dict):
        raw = {}
    return load_settings(overrides=raw)


def overview() -> Dict[str, Any]:
    cfg = _settings()
    events = hooks.recent_events()
    # Basenames only — never echo full paths from the live session into the UI.
    history = [
        {
            "action": ev.get("action"),
            "basename": ev.get("basename"),
            "reason": ev.get("reason"),
            "age_seconds": round(time.time() - float(ev["ts"]), 1) if ev.get("ts") else None,
        }
        for ev in events
    ]
    return {
        "ok": True,
        "plugin": PLUGIN_ID,
        "version": __version__,
        "config": {
            "reader_prefixes": list(cfg.reader_prefixes),
            "max_age_seconds": cfg.max_age_seconds,
            "max_keys": cfg.max_keys,
        },
        "pending_turns": hooks.pending_count(),
        "stats": hooks.stats(),
        "history": history,
    }


@router.get("/overview")
def overview_route() -> Dict[str, Any]:
    return overview()


def run_test() -> Dict[str, Any]:
    """Simulate a tool that printed MEDIA:<path> and a reply that forgot it.

    Uses a TemporaryDirectory that is always cleaned up. Nothing is written
    under the user's home, plugin folder or a configured media directory.
    """
    cfg = _settings()
    before_stats = hooks.stats()
    sid, tid = "dashboard-test", f"t-{time.time_ns()}"
    with tempfile.TemporaryDirectory(prefix="media-carry-test-") as tmp:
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
        still_in_tmp = image.is_file()
    return {
        "ok": carried,
        "dry_run": True,
        "carried": carried,
        "tmp_exists_after": Path(tmp).exists() if tmp else False,
        "file_left_behind": still_in_tmp and Path(tmp).exists(),
        "reply_tail": (reply or "").splitlines()[-1] if reply else "",
        "stats_delta": {
            key: hooks.stats()[key] - before_stats.get(key, 0) for key in hooks.stats()
        },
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
