"""Hermes Media Carry — append a forgotten MEDIA: line so the picture is shown."""

from __future__ import annotations

__version__ = "0.1.1"

from .hooks import (  # noqa: F401
    carry,
    dry_run,
    media_paths,
    on_post_tool_call,
    on_transform_llm_output,
    recent_events,
    reset_state,
    stats,
)


def register(ctx) -> None:
    ctx.register_hook("post_tool_call", on_post_tool_call)
    ctx.register_hook("transform_llm_output", on_transform_llm_output)
