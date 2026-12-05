"""Gaming profile commands (priority #1).

Every function takes the runtime and an optional ``dry_run`` and returns a
dict.  The functions touch OBS through :class:`OBSAdapter` only — they
never speak the WebSocket directly, which keeps them easy to test against
the mock.
"""

from __future__ import annotations

from .common import run_audio_action, run_switch_to_logical
from ..profiles import GAMING  # package-level import picks up YAML overrides


def start_gaming_stream(rt, *, dry_run: bool = False) -> dict:
    """Switch to Starting Soon and *request* a go-live (human confirms)."""
    scene = run_switch_to_logical(rt.adapter, GAMING, "starting_soon", dry_run=dry_run)
    pending = rt.request_stream("start", note="Gaming profile: start stream")
    return {"ok": True, "profile": "gaming", "scene_switch": scene,
            "awaiting_confirmation": pending}


def go_live(rt, *, dry_run: bool = False) -> dict:
    return run_switch_to_logical(rt.adapter, GAMING, "live", dry_run=dry_run)


def go_brb(rt, *, dry_run: bool = False) -> dict:
    return run_switch_to_logical(rt.adapter, GAMING, "brb", dry_run=dry_run)


def go_intermission(rt, *, dry_run: bool = False) -> dict:
    return run_switch_to_logical(rt.adapter, GAMING, "intermission", dry_run=dry_run)


def save_replay(rt, *, dry_run: bool = False) -> dict:
    return {"profile": "gaming", **rt.adapter.save_replay(dry_run=dry_run)}


def mute_mic(rt, *, dry_run: bool = False) -> dict:
    return run_audio_action(rt.adapter, GAMING, "microphone", "mute", dry_run=dry_run)


def unmute_mic(rt, *, dry_run: bool = False) -> dict:
    return run_audio_action(rt.adapter, GAMING, "microphone", "unmute", dry_run=dry_run)


def mute_desktop(rt, *, dry_run: bool = False) -> dict:
    return run_audio_action(rt.adapter, GAMING, "desktop_audio", "mute", dry_run=dry_run)


def unmute_desktop(rt, *, dry_run: bool = False) -> dict:
    return run_audio_action(rt.adapter, GAMING, "desktop_audio", "unmute", dry_run=dry_run)


def end_stream(rt, *, dry_run: bool = False) -> dict:
    scene = run_switch_to_logical(rt.adapter, GAMING, "ending", dry_run=dry_run)
    pending = rt.request_stream("stop", note="Gaming profile: stop stream")
    return {"ok": True, "profile": "gaming", "scene_switch": scene,
            "awaiting_confirmation": pending}
