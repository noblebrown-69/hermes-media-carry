"""Shared test helpers for Media Carry.

Importing this first puts the plugin on sys.path and points HERMES_HOME at a
throwaway folder, so the hooks' plugin-data stats never touch a real profile.
"""
from __future__ import annotations

import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

HERMES_HOME = Path(tempfile.mkdtemp(prefix="media-carry-home-"))
os.environ["HERMES_HOME"] = str(HERMES_HOME)
atexit.register(shutil.rmtree, HERMES_HOME, ignore_errors=True)

EVENTS_FILE = HERMES_HOME / "plugin-data" / "media-carry" / "events.json"


def clear_events() -> None:
    EVENTS_FILE.unlink(missing_ok=True)
