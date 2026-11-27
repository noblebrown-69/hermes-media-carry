"""Hook implementations: record MEDIA paths from tools, append a forgotten line.

post_tool_call records MEDIA paths from tool results per (session, turn).
transform_llm_output appends any recorded path the final reply does not already
contain, as its own last line. Never invents paths: only files a tool reported
this turn that exist on disk and are fresh.
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time
from typing import Any

from .config import Settings, settings_from_hermes

logger = logging.getLogger("plugins.media_carry")

# Absolute POSIX paths only (linux/macos). Extensions the Desktop / phone UI render.
_MEDIA_RE = re.compile(r"MEDIA:(/[^\s\"'\\`<>]+?\.(?:png|jpe?g|webp|gif|mp4|webm|mov))", re.IGNORECASE)

_LOCK = threading.Lock()
_SEEN: dict[tuple[str, str], list[str]] = {}
_HISTORY: list[dict[str, Any]] = []
_STATS: dict[str, int] = {
    "carried": 0,
    "already_present": 0,
    "reader_skipped": 0,
    "stale_skipped": 0,
    "missing_skipped": 0,
}
_HISTORY_CAP = 50


def reset_state() -> None:
    """Clear in-memory pending paths, history and counters. Used by tests."""
    with _LOCK:
        _SEEN.clear()
        _HISTORY.clear()
        for key in list(_STATS):
            _STATS[key] = 0


def recent_events(limit: int = 20) -> list[dict[str, Any]]:
    with _LOCK:
        return list(_HISTORY[-limit:])


def stats() -> dict[str, int]:
    with _LOCK:
        return dict(_STATS)


def pending_count() -> int:
    with _LOCK:
        return len(_SEEN)


def _record(action: str, path: str, *, reason: str = "", session_id: Any = None) -> None:
    event = {
        "action": action,
        "basename": os.path.basename(path) if path else "",
        "reason": reason,
        "session": str(session_id or ""),
        "ts": time.time(),
    }
    _HISTORY.append(event)
    del _HISTORY[:-_HISTORY_CAP]
    if action in _STATS:
        _STATS[action] += 1
    elif action.endswith("_skipped") and action in _STATS:
        _STATS[action] += 1


def _key(session_id: Any, turn_id: Any) -> tuple[str, str]:
    return (str(session_id or ""), str(turn_id or ""))


def media_paths(text: Any) -> list[str]:
    if not isinstance(text, str):
        text = str(text or "")
    out: list[str] = []
    for p in _MEDIA_RE.findall(text):
        if p not in out:
            out.append(p)
    return out


def _fresh(path: str, max_age_seconds: int, now: float | None = None) -> str | None:
    """Return None if the file is usable, else a skip reason."""
    try:
        if not os.path.isfile(path):
            return "missing"
        age = (now if now is not None else time.time()) - os.path.getmtime(path)
        if age >= max_age_seconds:
            return "stale"
        return None
    except OSError:
        return "missing"


def on_post_tool_call(
    result: Any = None,
    session_id: Any = None,
    turn_id: Any = None,
    tool_name: Any = None,
    settings: Settings | None = None,
    now: float | None = None,
    **_: Any,
) -> None:
    cfg = settings if settings is not None else settings_from_hermes()
    if cfg.is_reader_tool(tool_name):
        # Still count quoted example paths so the dashboard can show the skip.
        quoted = media_paths(result)
        if quoted:
            with _LOCK:
                for p in quoted:
                    _record("reader_skipped", p, reason="reader tool", session_id=session_id)
        return
    paths = media_paths(result)
    if not paths:
        return
    kept: list[str] = []
    with _LOCK:
        for p in paths:
            reason = _fresh(p, cfg.max_age_seconds, now=now)
            if reason == "missing":
                _record("missing_skipped", p, reason="file missing", session_id=session_id)
                continue
            if reason == "stale":
                _record("stale_skipped", p, reason="stale file", session_id=session_id)
                continue
            kept.append(p)
        if not kept:
            return
        lst = _SEEN.setdefault(_key(session_id, turn_id), [])
        for p in kept:
            if p not in lst:
                lst.append(p)
        while len(_SEEN) > cfg.max_keys:
            _SEEN.pop(next(iter(_SEEN)))


def carry(response_text: str, paths: list[str]) -> str | None:
    missing = [p for p in paths if p not in response_text]
    if not missing:
        return None
    # Only the newest image: a turn that rendered twice still delivers the latest one.
    return response_text.rstrip() + "\n\nMEDIA:" + missing[-1]


def on_transform_llm_output(
    response_text: str = "",
    session_id: Any = None,
    turn_id: Any = None,
    settings: Settings | None = None,  # noqa: ARG001 — accepted for a stable hook surface
    **_: Any,
):
    if not isinstance(response_text, str) or not response_text:
        return None
    with _LOCK:
        paths = _SEEN.pop(_key(session_id, turn_id), None)
        if paths is None and turn_id:  # tool hook fired without a turn id
            paths = _SEEN.pop(_key(session_id, ""), None)
        if not paths:
            return None
        out = carry(response_text, paths)
        if out:
            _record("carried", paths[-1], reason="appended missing MEDIA line", session_id=session_id)
            logger.info("media-carry: session=%s appended missing MEDIA line (%s)", session_id, paths[-1])
        else:
            _record("already_present", paths[-1], reason="already in reply", session_id=session_id)
        return out


# Re-export for tests that want to build Settings without going through Hermes.
__all__ = [
    "carry",
    "media_paths",
    "on_post_tool_call",
    "on_transform_llm_output",
    "pending_count",
    "recent_events",
    "reset_state",
    "stats",
    "load_settings",
]
