"""Hook implementations: record MEDIA paths from tools, append a forgotten line.

post_tool_call records MEDIA paths from tool results per (session, turn).
transform_llm_output appends any recorded path the final reply does not already
contain, as its own last line. Never invents paths: only files a tool reported
this turn that exist on disk and are fresh.

Every event is also folded into the profile's plugin-data file (see store.py)
so the dashboard, which runs in a different process, sees real carries.
"""
from __future__ import annotations

import contextvars
import logging
import os
import re
import threading
import time
from contextlib import contextmanager
from typing import Any, Iterator

from . import store
from .config import Settings, settings_from_hermes

logger = logging.getLogger("plugins.media_carry")

# Absolute POSIX paths only (linux/macos). Extensions the Desktop / phone UI render.
#
# Tool results can be large and attacker-shaped (a fetched page, a file), so the
# scan must stay linear. A greedy run of path characters cannot backtrack and
# ``finditer`` never revisits it, so one pass over the text finds every
# ``MEDIA:/...`` run; each run is then cut at embedded ``MEDIA:`` markers and
# the path ends at the first media extension (the old lazy-match semantics).
# The previous single lazy regex rescanned the rest of a whitespace-free run
# from every ``MEDIA:`` and went quadratic (~25 s on 200 KB).
_RUN_RE = re.compile(r"MEDIA:(/[^\s\"'\\`<>]*)")
_EXT_RE = re.compile(r"\.(?:png|jpe?g|webp|gif|mp4|webm|mov)", re.IGNORECASE)
MAX_PATH_CHARS = 1024
# A result with more markers than this is a listing or a flood, not a render:
# skip it rather than stat() hundreds of paths inside the tool loop.
MAX_MARKERS_PER_RESULT = 50

_LOCK = threading.Lock()
_SEEN: dict[tuple[str, str], list[str]] = {}
_HISTORY: list[dict[str, Any]] = []
_STATS: dict[str, int] = {key: 0 for key in store.STAT_KEYS}
_HISTORY_CAP = store.HISTORY_CAP
# False inside dry_run(): the dashboard simulation must not count as a real carry.
_PERSIST: contextvars.ContextVar[bool] = contextvars.ContextVar("media_carry_persist", default=True)


@contextmanager
def dry_run() -> Iterator[None]:
    """Run hooks without writing to the shared stats file."""
    token = _PERSIST.set(False)
    try:
        yield
    finally:
        _PERSIST.reset(token)


def reset_state() -> None:
    """Clear in-memory pending paths, history and counters. Used by tests."""
    with _LOCK:
        _SEEN.clear()
        _HISTORY.clear()
        for key in list(_STATS):
            _STATS[key] = 0


def recent_events(limit: int = 20) -> list[dict[str, Any]]:
    """This process's recent events (the dashboard reads store.load() instead)."""
    with _LOCK:
        return list(_HISTORY[-limit:])


def stats() -> dict[str, int]:
    """This process's counters (the dashboard reads store.load() instead)."""
    with _LOCK:
        return dict(_STATS)


def pending_count() -> int:
    with _LOCK:
        return len(_SEEN)


def _event(action: str, path: str, reason: str) -> dict[str, Any]:
    """Record one event in memory; caller holds _LOCK. Returns it for persisting."""
    event = {
        "action": action,
        "basename": os.path.basename(path) if path else "",
        "reason": reason,
        "ts": time.time(),
    }
    _HISTORY.append(event)
    del _HISTORY[:-_HISTORY_CAP]
    if action in _STATS:
        _STATS[action] += 1
    return event


def _persist(events: list[dict[str, Any]]) -> None:
    if events and _PERSIST.get():
        store.append(events)


def _key(session_id: Any, turn_id: Any) -> tuple[str, str]:
    return (str(session_id or ""), str(turn_id or ""))


def media_paths(text: Any) -> list[str]:
    """Distinct ``MEDIA:/abs/path.ext`` paths in *text*, in order. Linear time."""
    if not isinstance(text, str):
        text = str(text or "")
    if "MEDIA:/" not in text:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for run in _RUN_RE.finditer(text):
        for piece in run.group(1).split("MEDIA:"):
            if not piece.startswith("/"):
                continue
            # At least one character between "/" and the extension, path capped.
            ext = _EXT_RE.search(piece, 2, MAX_PATH_CHARS + 1)
            if ext is None:
                continue
            path = piece[: ext.end()]
            if path not in seen:
                seen.add(path)
                out.append(path)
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
    text = result if isinstance(result, str) else str(result or "")
    if text.count("MEDIA:") > MAX_MARKERS_PER_RESULT:
        logger.debug("media-carry: skipped a %s result with more than %d MEDIA markers",
                     tool_name, MAX_MARKERS_PER_RESULT)
        return
    paths = media_paths(text)
    if not paths:
        return
    cfg = settings if settings is not None else settings_from_hermes()
    events: list[dict[str, Any]] = []
    with _LOCK:
        if cfg.is_reader_tool(tool_name):
            # Still count quoted example paths so the dashboard can show the skip.
            for p in paths:
                events.append(_event("reader_skipped", p, "reader tool"))
        else:
            kept: list[str] = []
            for p in paths:
                if not cfg.may_carry(tool_name, p):
                    events.append(_event("root_skipped", p, "outside Hermes media folders / media_roots"))
                    continue
                reason = _fresh(p, cfg.max_age_seconds, now=now)
                if reason == "missing":
                    events.append(_event("missing_skipped", p, "file missing"))
                elif reason == "stale":
                    events.append(_event("stale_skipped", p, "stale file"))
                else:
                    kept.append(p)
            if kept:
                lst = _SEEN.setdefault(_key(session_id, turn_id), [])
                for p in kept:
                    if p not in lst:
                        lst.append(p)
                while len(_SEEN) > cfg.max_keys:
                    _SEEN.pop(next(iter(_SEEN)))
    _persist(events)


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
            event = _event("carried", paths[-1], "appended missing MEDIA line")
            logger.info("media-carry: session=%s appended missing MEDIA line (%s)", session_id, paths[-1])
        else:
            event = _event("already_present", paths[-1], "already in reply")
    _persist([event])
    return out


__all__ = [
    "carry",
    "dry_run",
    "media_paths",
    "on_post_tool_call",
    "on_transform_llm_output",
    "pending_count",
    "recent_events",
    "reset_state",
    "stats",
]
