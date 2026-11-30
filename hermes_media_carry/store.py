"""Shared carry stats on disk: ``<hermes home>/plugin-data/media-carry/events.json``.

The hooks fire in the gateway / TUI process; the dashboard API runs in the
separate web process. In-memory counters are invisible across that boundary,
so every hook that records an event also folds it into this small file, and
the dashboard reads it. Writes are a read-modify-write under an ``flock`` so
several Hermes processes on one profile can share the file, followed by an
atomic ``os.replace``.

Only counts, action names, reasons, basenames and timestamps are stored —
never full paths or session ids. Every failure is swallowed: stats are a
convenience and must never break a tool call or a reply.
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Iterator

from .config import PLUGIN_ID, hermes_home

logger = logging.getLogger("plugins.media_carry")

STATE_FILE = "events.json"
HISTORY_CAP = 50
STAT_KEYS: tuple[str, ...] = (
    "carried",
    "already_present",
    "reader_skipped",
    "stale_skipped",
    "missing_skipped",
    "root_skipped",
)


def empty_state() -> dict[str, Any]:
    return {"version": 1, "stats": {k: 0 for k in STAT_KEYS}, "history": [], "updated": None}


def data_dir(create: bool = True) -> Path:
    """The active profile's ``plugin-data/media-carry`` folder, resolved on every call.

    Inside Hermes this goes through ``plugins.plugin_storage`` (which refuses to
    recreate a deleted named profile); outside it, a plain ``mkdir``.
    """
    path = hermes_home() / "plugin-data" / PLUGIN_ID
    if not create:
        return path
    try:
        from plugins.plugin_storage import plugin_data_dir

        return plugin_data_dir(PLUGIN_ID)
    except ImportError:
        path.mkdir(parents=True, exist_ok=True)
        return path


def _normalise(raw: Any) -> dict[str, Any]:
    state = empty_state()
    if not isinstance(raw, dict):
        return state
    stats = raw.get("stats")
    if isinstance(stats, dict):
        for key in STAT_KEYS:
            try:
                state["stats"][key] = max(0, int(stats.get(key, 0)))
            except (TypeError, ValueError):
                pass
    history = raw.get("history")
    if isinstance(history, list):
        state["history"] = [ev for ev in history if isinstance(ev, dict)][-HISTORY_CAP:]
    if isinstance(raw.get("updated"), (int, float)):
        state["updated"] = raw["updated"]
    return state


def _read(path: Path) -> dict[str, Any]:
    try:
        return _normalise(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return empty_state()


def load() -> dict[str, Any]:
    """Read the shared state for the active profile. Never creates anything."""
    try:
        folder = data_dir(create=False)
    except Exception:  # deleted profile, odd home: show zeros, don't fail the page
        return empty_state()
    return _read(folder / STATE_FILE)


@contextmanager
def _locked(folder: Path) -> Iterator[None]:
    try:
        import fcntl
    except ImportError:  # pragma: no cover - linux/macos only per plugin.yaml
        yield
        return
    with open(folder / (STATE_FILE + ".lock"), "a+") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def append(events: Iterable[dict[str, Any]]) -> None:
    """Fold *events* into the shared file. Best effort: logs and returns on any error."""
    events = list(events)
    if not events:
        return
    try:
        folder = data_dir(create=True)
        path = folder / STATE_FILE
        with _locked(folder):
            state = _read(path)
            for ev in events:
                action = ev.get("action")
                if action in state["stats"]:
                    state["stats"][action] += 1
                state["history"].append(ev)
            del state["history"][:-HISTORY_CAP]
            state["updated"] = max(float(ev.get("ts") or 0) for ev in events) or None
            fd, tmp = tempfile.mkstemp(prefix=".events-", suffix=".json", dir=folder)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    json.dump(state, fh, separators=(",", ":"))
                os.replace(tmp, path)
            except BaseException:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
    except Exception as exc:  # never break the hook
        logger.debug("media-carry: could not persist stats: %s", exc)
