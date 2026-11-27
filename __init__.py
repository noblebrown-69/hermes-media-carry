"""Plugin entry: Hermes loads this package and calls register(ctx)."""
from __future__ import annotations

import sys
from pathlib import Path

_PLUGIN_DIR = Path(__file__).resolve().parent

if __package__:
    from .hermes_media_carry import __version__, register
else:  # pragma: no cover - loaded as a bare module
    if str(_PLUGIN_DIR) not in sys.path:
        sys.path.insert(0, str(_PLUGIN_DIR))
    from hermes_media_carry import __version__, register  # type: ignore  # noqa: F401
