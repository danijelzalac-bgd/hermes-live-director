"""Hermes Live Director — curated OBS Studio control with Gaming, Podcast
and Sport profiles.

The entry point Hermes calls is :func:`register`, which wires the OBS
runtime into the host context: tools, the /live slash command, and the
in-tree skill.  Nothing in this module talks to OBS at import time — the
connection is lazy.
"""

from __future__ import annotations

import logging
from pathlib import Path

from . import slash, tools
from .runtime import Runtime

logger = logging.getLogger(__name__)
TOOLSET = "live_director"


def _register_command(ctx, name, handler, description):
    for kwargs in ({"description": description}, {"help": description}):
        try:
            return ctx.register_command(name, handler, **kwargs)
        except TypeError:
            continue
    return ctx.register_command(name, handler)


def register(ctx):
    rt = Runtime(ctx)
    registered = {}
    for name, schema, handler in tools.build(rt):
        ctx.register_tool(name=name, toolset=TOOLSET, schema=schema, handler=handler)
        registered[name] = handler

    _register_command(
        ctx, "live",
        lambda raw="": slash.handle(rt, registered, raw),
        "Hermes Live Director — status, profile switch, go-live confirmation, audit log",
    )

    skills_dir = Path(__file__).parent / "skills"
    if hasattr(ctx, "register_skill") and skills_dir.is_dir():
        for child in sorted(skills_dir.iterdir()):
            skill_md = child / "SKILL.md"
            if child.is_dir() and skill_md.exists():
                ctx.register_skill(child.name, skill_md)

    logger.debug("hermes-live-director registered %d tools", len(registered))
    return rt
