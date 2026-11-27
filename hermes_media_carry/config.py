"""Plugin settings for Media Carry. Defaults match plugin.yaml config_schema."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Iterable

PLUGIN_ID = "media-carry"

DEFAULT_READER_PREFIXES: tuple[str, ...] = (
    "skill",
    "read_",
    "search",
    "session_",
    "memory",
    "web_",
    "browser",
    "fact",
    "todo",
)
DEFAULT_MAX_AGE_SECONDS = 6 * 3600
DEFAULT_MAX_KEYS = 200


def _as_prefixes(value: Any) -> tuple[str, ...]:
    if value is None:
        return DEFAULT_READER_PREFIXES
    if isinstance(value, str):
        parts = [p.strip() for p in value.split(",") if p.strip()]
        return tuple(parts) if parts else DEFAULT_READER_PREFIXES
    if isinstance(value, Iterable):
        parts = [str(p).strip() for p in value if str(p).strip()]
        return tuple(parts) if parts else DEFAULT_READER_PREFIXES
    return DEFAULT_READER_PREFIXES


def _as_int(value: Any, default: int, *, minimum: int = 1) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, n)


@dataclass(frozen=True)
class Settings:
    reader_prefixes: tuple[str, ...] = DEFAULT_READER_PREFIXES
    max_age_seconds: int = DEFAULT_MAX_AGE_SECONDS
    max_keys: int = DEFAULT_MAX_KEYS

    def is_reader_tool(self, tool_name: Any) -> bool:
        name = str(tool_name or "")
        return any(name.startswith(p) for p in self.reader_prefixes)


def load_settings(getter: Callable[[str], Any] | None = None, overrides: dict | None = None) -> Settings:
    data: dict[str, Any] = {}
    if getter is not None:
        for key in ("reader_prefixes", "max_age_seconds", "max_keys"):
            val = getter(key)
            if val is not None:
                data[key] = val
    if overrides:
        data.update(overrides)
    return Settings(
        reader_prefixes=_as_prefixes(data.get("reader_prefixes")),
        max_age_seconds=_as_int(data.get("max_age_seconds"), DEFAULT_MAX_AGE_SECONDS, minimum=1),
        max_keys=_as_int(data.get("max_keys"), DEFAULT_MAX_KEYS, minimum=1),
    )


def settings_from_hermes() -> Settings:
    """Read plugins.entries.media-carry.settings for the active profile."""
    try:
        from hermes_cli.config import load_config_readonly

        cfg = load_config_readonly() or {}
        entries = ((cfg.get("plugins") or {}).get("entries") or {})
        settings = (entries.get(PLUGIN_ID) or {}).get("settings") or {}
        if not isinstance(settings, dict):
            settings = {}
        return load_settings(overrides=settings)
    except Exception:
        return load_settings()
