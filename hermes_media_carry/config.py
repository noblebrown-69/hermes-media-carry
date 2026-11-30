"""Plugin settings for Media Carry. Defaults match plugin.yaml config_schema."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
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
# Tools whose output is free text the agent does not control (a shell, any MCP server). Their
# MEDIA: paths are carried only from Hermes' own media folders or the configured media_roots, so
# a command that merely prints a private image's path cannot post it into a shared chat.
DEFAULT_CONFINED_PREFIXES: tuple[str, ...] = ("terminal", "mcp_")
# Under <hermes home>: where Hermes' media tools and MCP image blocks write (the gateway's own
# media-delivery safe roots: the cache/ layout plus the legacy *_cache folders).
HERMES_MEDIA_SUBDIRS: tuple[str, ...] = (
    "cache/images",
    "cache/audio",
    "cache/videos",
    "cache/documents",
    "cache/screenshots",
    "cache/generated",
    "image_cache",
    "audio_cache",
    "video_cache",
    "document_cache",
    "browser_screenshots",
)
DEFAULT_MAX_AGE_SECONDS = 6 * 3600
DEFAULT_MAX_KEYS = 200


def _as_list(value: Any, default: tuple[str, ...], *, allow_empty: bool = False) -> tuple[str, ...]:
    """A list setting from YAML (list) or the Desktop form (comma string). None -> default."""
    if value is None:
        return default
    if isinstance(value, str):
        parts = [p.strip() for p in value.split(",") if p.strip()]
    elif isinstance(value, Iterable):
        parts = [str(p).strip() for p in value if str(p).strip()]
    else:
        return default
    if parts or allow_empty:
        return tuple(parts)
    return default


def _as_roots(value: Any) -> tuple[str, ...]:
    """Absolute folders (``~`` expanded); relative entries are dropped."""
    roots = (os.path.expanduser(r) for r in _as_list(value, (), allow_empty=True))
    return tuple(r for r in roots if os.path.isabs(r))


def _as_int(value: Any, default: int, *, minimum: int = 1) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, n)


def hermes_home() -> Path:
    """The active profile's Hermes home, resolved per call so it follows profile switches."""
    try:
        from hermes_constants import get_hermes_home
    except ImportError:
        return Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")
    return Path(get_hermes_home())


def _within(path: str, root: str) -> bool:
    try:
        return os.path.commonpath([path, root]) == root
    except ValueError:  # different drives / mixed absolute-relative
        return False


@dataclass(frozen=True)
class Settings:
    reader_prefixes: tuple[str, ...] = DEFAULT_READER_PREFIXES
    max_age_seconds: int = DEFAULT_MAX_AGE_SECONDS
    max_keys: int = DEFAULT_MAX_KEYS
    confined_prefixes: tuple[str, ...] = DEFAULT_CONFINED_PREFIXES
    media_roots: tuple[str, ...] = ()

    def is_reader_tool(self, tool_name: Any) -> bool:
        name = str(tool_name or "")
        return any(name.startswith(p) for p in self.reader_prefixes)

    def is_confined_tool(self, tool_name: Any) -> bool:
        name = str(tool_name or "")
        return any(name.startswith(p) for p in self.confined_prefixes)

    def carry_roots(self) -> tuple[str, ...]:
        """Folders a confined tool's MEDIA path must resolve into (symlinks resolved)."""
        home = hermes_home()
        roots = [str(home / sub) for sub in HERMES_MEDIA_SUBDIRS] + list(self.media_roots)
        return tuple(os.path.realpath(r) for r in roots)

    def may_carry(self, tool_name: Any, path: str) -> bool:
        """True unless *tool_name* is confined and *path* resolves outside every carry root.

        ``realpath`` resolves symlinks and ``..`` so a link inside a media folder that points
        at a private file elsewhere is refused.
        """
        if not self.is_confined_tool(tool_name):
            return True
        real = os.path.realpath(path)
        return any(_within(real, root) for root in self.carry_roots())


_KEYS = ("reader_prefixes", "max_age_seconds", "max_keys", "confined_prefixes", "media_roots")


def load_settings(getter: Callable[[str], Any] | None = None, overrides: dict | None = None) -> Settings:
    data: dict[str, Any] = {}
    if getter is not None:
        for key in _KEYS:
            val = getter(key)
            if val is not None:
                data[key] = val
    if overrides:
        data.update(overrides)
    return Settings(
        reader_prefixes=_as_list(data.get("reader_prefixes"), DEFAULT_READER_PREFIXES),
        max_age_seconds=_as_int(data.get("max_age_seconds"), DEFAULT_MAX_AGE_SECONDS, minimum=1),
        max_keys=_as_int(data.get("max_keys"), DEFAULT_MAX_KEYS, minimum=1),
        confined_prefixes=_as_list(data.get("confined_prefixes"), DEFAULT_CONFINED_PREFIXES, allow_empty=True),
        media_roots=_as_roots(data.get("media_roots")),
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
